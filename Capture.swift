// Read-only, single-window helper. No mouse/keyboard events or filesystem output.
// stdin: F = finish, EOF = abandon. stdout: ready line then a single JSON result.
import AppKit
import ScreenCaptureKit
import Darwin

let bundleID = "com.apple.ScreenContinuity"
let bundlePath = "/System/Applications/iPhone Mirroring.app"

struct Failure: Error {
  let code: String
  init(_ code: String) { self.code = code }
}

func emit(_ object: [String: Any]) throws {
  var data = try JSONSerialization.data(withJSONObject: object)
  data.append(10)
  try FileHandle.standardOutput.write(contentsOf: data)
}

@MainActor struct Target {
  let app: NSRunningApplication
  let id: CGWindowID
  let size: CGSize
  let filter: SCContentFilter
  let config: SCStreamConfiguration

  static func open() async throws -> Target {
    let apps = NSRunningApplication.runningApplications(withBundleIdentifier: bundleID)
      .filter { !$0.isTerminated && $0.bundleURL?.path == bundlePath }
    guard apps.count == 1 else { throw Failure(apps.isEmpty ? "window_missing" : "ambiguous_window") }
    guard CGPreflightScreenCaptureAccess() else { throw Failure("screen_recording_denied") }
    let app = apps[0]
    let share = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
    let choices = share.windows.filter {
      $0.owningApplication?.processID == app.processIdentifier &&
      $0.windowLayer == 0 && $0.isOnScreen && $0.frame.width >= 180 && $0.frame.height >= 180
    }
    guard choices.count == 1, let w = choices.first else {
      throw Failure(choices.isEmpty ? "window_missing" : "ambiguous_window")
    }
    let filter = SCContentFilter(desktopIndependentWindow: w)
    let config = SCStreamConfiguration()
    config.showsCursor = false
    config.ignoreShadowsSingleWindow = true
    config.shouldBeOpaque = true
    let scale = min(CGFloat(filter.pointPixelScale), 1280 / max(w.frame.width, w.frame.height))
    config.width = Int((w.frame.width * scale).rounded())
    config.height = Int((w.frame.height * scale).rounded())
    return Target(app: app, id: w.windowID, size: w.frame.size, filter: filter, config: config)
  }

  func check() throws {
    guard !app.isTerminated,
      let session = CGSessionCopyCurrentDictionary() as? [String: Any],
      session["CGSSessionScreenIsLocked"] as? Bool != true,
      session["kCGSSessionOnConsoleKey"] as? Bool == true,
      let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements],
                                             kCGNullWindowID) as? [[String: Any]]
    else { throw Failure("window_unavailable") }
    let matches = list.filter { entry in
      guard entry[kCGWindowOwnerPID as String] as? pid_t == app.processIdentifier,
        entry[kCGWindowLayer as String] as? Int == 0,
        let bounds = entry[kCGWindowBounds as String] as? [String: CGFloat],
        let width = bounds["Width"], let height = bounds["Height"] else { return false }
      return width >= 180 && height >= 180
    }
    guard matches.count == 1, let entry = matches.first,
          entry[kCGWindowNumber as String] as? CGWindowID == id,
          let bounds = entry[kCGWindowBounds as String] as? [String: CGFloat],
          bounds["Width"] == size.width, bounds["Height"] == size.height
    else { throw Failure("window_changed") }
  }

  func snap() async throws -> CGImage {
    try check()
    let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
    try check()
    return image
  }
}

struct Frame {
  let pixels: [UInt8]
  var png: Data
  var ms: Int
  var repeats = 1
}

// Compare low resolution luma, ignoring the status bar and small changes like a caret.
// Repetition is evidence of a stable view, never proof of an application action.
struct Buffer {
  static let width = 96, height = 192
  var frames: [Frame] = []
  var samples = 0
  var distinct = 0
  var bytes = 0

  static func thumbnail(_ image: CGImage) throws -> [UInt8] {
    var values = [UInt8](repeating: 0, count: width * height)
    try values.withUnsafeMutableBytes { raw in
      guard let ctx = CGContext(data: raw.baseAddress, width: width, height: height,
        bitsPerComponent: 8, bytesPerRow: width, space: CGColorSpaceCreateDeviceGray(),
        bitmapInfo: CGImageAlphaInfo.none.rawValue) else { throw Failure("thumbnail_failed") }
      ctx.interpolationQuality = .medium
      ctx.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
    }
    guard let low = values.min(), let high = values.max(), high - low > 8 else {
      throw Failure("blank_image")
    }
    return values
  }

  static func same(_ a: [UInt8], _ b: [UInt8]) -> Bool {
    var changed = 0
    for i in (width * 15)..<a.count where abs(Int(a[i]) - Int(b[i])) > 16 {
      changed += 1
      if changed > 20 { return false }
    }
    return true
  }

  mutating func add(_ image: CGImage, ms: Int, final: Bool) throws {
    let pixels = try Self.thumbnail(image)
    let duplicate = frames.last.map { Self.same($0.pixels, pixels) } ?? false
    samples += 1
    if duplicate && !final {
      frames[frames.count - 1].repeats += 1
      return
    }
    guard let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]),
          data.count <= 4 * 1024 * 1024 else { throw Failure("encoding_failed") }
    var frame = Frame(pixels: pixels, png: data, ms: ms)
    if duplicate {
      let previous = frames.removeLast()
      frame.repeats += previous.repeats
      bytes -= previous.png.count
    } else {
      distinct += 1
    }
    frames.append(frame)
    bytes += data.count
    while frames.count > 60 || bytes > 24 * 1024 * 1024 {
      bytes -= frames.removeFirst().png.count
    }
  }

  func selected(limit: Int) -> [Frame] {
    guard let last = frames.last else { return [] }
    // Prefer recent stable views before the final state, then fill gaps with transitions.
    let earlier = frames.dropLast().reversed()
    let stable = earlier.filter { $0.repeats >= 2 }
    let brief = earlier.filter { $0.repeats < 2 }
    return Array((stable + brief).prefix(limit - 1)).sorted { $0.ms < $1.ms } + [last]
  }
}

@main struct Capture {
  static func main() async {
    NSApplication.shared.setActivationPolicy(.prohibited)
    do {
      guard CommandLine.arguments.count == 3, let limit = Int(CommandLine.arguments[2]),
            (1...4).contains(limit) else { throw Failure("invalid_capture_options") }
      let keyframes = CommandLine.arguments[1] == "keyframes"
      let start = ProcessInfo.processInfo.systemUptime
      func elapsed() -> Int { Int((ProcessInfo.processInfo.systemUptime - start) * 1000) }
      let target = try await Target.open()
      try target.check()
      var buffer = Buffer()
      if keyframes {
        let first = try await target.snap()
        try buffer.add(first, ms: elapsed(), final: false)
      }
      try emit(["ready": true])
      while true {
        var fd = pollfd(fd: STDIN_FILENO, events: Int16(POLLIN), revents: 0)
        let ready = poll(&fd, 1, keyframes ? 500 : -1)
        if ready < 0 && errno == EINTR { continue }
        if ready < 0 { return }
        if ready > 0 {
          var command: UInt8 = 0
          guard read(STDIN_FILENO, &command, 1) == 1, command == 70 else { return }
          break
        }
        let image = try await target.snap()
        try buffer.add(image, ms: elapsed(), final: false)
      }
      let final = try await target.snap()
      try buffer.add(final, ms: elapsed(), final: true)
      let frames = buffer.selected(limit: limit)
      try emit(["samples": buffer.samples, "distinct": buffer.distinct,
                "frame_ms": frames.map { $0.ms }, "png": frames.map { $0.png.base64EncodedString() }])
    } catch {
      try? emit(["error": (error as? Failure)?.code ?? "screen_capture_failed"])
    }
  }
}
