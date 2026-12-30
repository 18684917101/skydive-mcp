// Skydive draws its replies into a transparent window. Its AX tree has no text.
// Read that window alone. Never fall back to a display, the launcher or other apps.
import AppKit
import ScreenCaptureKit

@MainActor private struct Overlay {
  let app: NSRunningApplication
  let window: SCWindow

  // Bind to the same launch SkydiveAX validates when submitting.
  static func find(_ instance: String) async throws -> Overlay? {
    let url = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(
      ".codex/skydive/Skydive.app")
    let apps = NSRunningApplication.runningApplications(withBundleIdentifier: "com.openai.sky.dive")
    guard apps.count == 1, let app = apps.first, !app.isTerminated,
      app.bundleURL?.resolvingSymlinksInPath() == url.resolvingSymlinksInPath(),
      let start = app.launchDate,
      "\(app.processIdentifier):\(Int64(start.timeIntervalSince1970 * 1000))" == instance
    else { throw ObservationError.windowChanged }
    guard CGPreflightScreenCaptureAccess() else { throw ObservationError.screenRecordingDenied }
    // A fresh instance may create the layer only when its first drawing arrives.
    // Do not mistake a previously hidden window becoming visible for a new layer.
    let share = try await SCShareableContent.excludingDesktopWindows(
      true, onScreenWindowsOnly: false)
    let layers = share.windows.filter { w in
      w.owningApplication?.processID == app.processIdentifier
        && w.windowLayer == 102 && (w.title ?? "").isEmpty
        && share.displays.contains { $0.frame == w.frame }
    }
    guard let window = layers.first else { return nil }
    guard layers.count == 1 else { throw ObservationError.ambiguousWindow }
    guard window.isOnScreen else { throw ObservationError.windowMissing }
    return Overlay(app: app, window: window)
  }

  func check() throws {
    guard let session = CGSessionCopyCurrentDictionary() as? [String: Any],
      session["CGSSessionScreenIsLocked"] as? Bool != true,
      session["kCGSSessionOnConsoleKey"] as? Bool == true
    else { throw ObservationError.locked }
    guard !app.isTerminated, CGPreflightScreenCaptureAccess(),
      let rows = CGWindowListCopyWindowInfo([.optionIncludingWindow], window.windowID)
        as? [[String: Any]],
      let row = rows.first, row[kCGWindowOwnerPID as String] as? pid_t == app.processIdentifier,
      row[kCGWindowIsOnscreen as String] as? Bool == true,
      row[kCGWindowLayer as String] as? Int == 102,
      let box = row[kCGWindowBounds as String] as? [String: CGFloat],
      box["X"] == window.frame.minX, box["Y"] == window.frame.minY,
      box["Width"] == window.frame.width, box["Height"] == window.frame.height
    else { throw ObservationError.windowChanged }
  }

  func sample() async throws -> CGImage {
    try check()
    let config = SCStreamConfiguration()
    config.showsCursor = false
    config.ignoreShadowsSingleWindow = true
    config.shouldBeOpaque = false
    config.width = Int(window.frame.width)
    config.height = Int(window.frame.height)
    guard config.width * config.height <= 16_777_216 else { throw ObservationError.captureTooLarge }
    let image = try await SCScreenshotManager.captureImage(
      contentFilter: SCContentFilter(desktopIndependentWindow: window), configuration: config)
    try check()
    guard image.width == config.width, image.height == config.height else {
      throw ObservationError.screenCaptureFailed
    }
    return image
  }
}

@main struct Caption {
  @MainActor static func main() async {
    NSApplication.shared.setActivationPolicy(.prohibited)
    let output: [String: String]
    do {
      guard CommandLine.arguments.count == 2 else { throw ObservationError.invalidOptions }
      let instance = CommandLine.arguments[1]
      var overlay = try await Overlay.find(instance)
      let initial: CaptionFrame?
      if let overlay { initial = try CaptionFrame(await overlay.sample()) } else { initial = nil }
      var old = initial?.patches ?? []
      var command: UInt8 = 0
      guard read(STDIN_FILENO, &command, 1) == 1, command == 83 else { return }  // S
      let previous = try initial?.recognize(old) ?? ""
      var latest: (CaptionFrame, [CGRect])?
      while true {
        var fd = pollfd(fd: STDIN_FILENO, events: Int16(POLLIN), revents: 0)
        let ready = poll(&fd, 1, 700)
        if ready < 0 && errno == EINTR { continue }
        if ready < 0 { return }
        if ready > 0 {
          guard read(STDIN_FILENO, &command, 1) == 1, command == 70 else { return }  // F
        }
        if overlay == nil { overlay = try await Overlay.find(instance) }
        if let overlay {
          let frame = try CaptionFrame(await overlay.sample())
          let additions = frame.additions(excluding: &old)
          if !additions.isEmpty { latest = (frame, additions) }
        }
        if ready > 0 { break }
      }
      let text = try latest.map { try $0.0.recognize($0.1, excluding: previous) } ?? ""
      try overlay?.check()
      output = ["text": text]
    } catch {
      output = ["error": (error as? ObservationError)?.rawValue ?? "screen_capture_failed"]
    }
    if let data = try? JSONSerialization.data(withJSONObject: output) {
      FileHandle.standardOutput.write(data)
    }
  }
}
