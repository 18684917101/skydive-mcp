// One read-only observation, explicitly scoped at both ends of capture.
// No event posting, activation, permission requests or unfiltered display shots.
import AppKit
import ApplicationServices
import ScreenCaptureKit
import Vision

typealias JSON = [String: Any]

struct Region: Decodable {
  let x, y, width, height: Double

  var valid: Bool {
    x >= 0 && y >= 0 && width > 0 && height > 0 && x + width <= 1 && y + height <= 1
  }

  func inRect(_ scope: CGRect) -> CGRect {
    CGRect(
      x: scope.minX + x * scope.width, y: scope.minY + y * scope.height,
      width: width * scope.width, height: height * scope.height)
  }
}

struct Target: Decodable {
  let bundleId: String
  let domains: [String]?
  let windowId: CGWindowID?
  let titleContains: String?
  let region: Region?
  let displayId: CGDirectDisplayID?

  var browser: Bool {
    let bundle = bundleId.lowercased()
    return [
      "chrome", "chromium", "firefox", "safari", "brave", "browser", "vivaldi", "com.opera.",
      "microsoft.edg", "msedge", "kagi.kagimacos", "orion", "duckduckgo", "waterfox",
      "librewolf", "arc.app", "openai.atlas", "perplexity.comet",
    ]
    .contains { bundle.contains($0) }
  }

  func validate() throws {
    guard !bundleId.isEmpty, region?.valid != false else { throw ObservationError.invalidOptions }
    if browser && (domains ?? []).isEmpty { throw ObservationError.domainRequired }
    for domain in domains ?? [] {
      guard domain.range(of: #"^[A-Za-z0-9.-]+$"#, options: .regularExpression) != nil else {
        throw ObservationError.invalidOptions
      }
    }
  }
}

struct Request: Decodable {
  let targets: [Target]
  let image: Bool
  let ocr: Bool
  let frontmost: Bool
  let preflight: Bool?

  func check() throws {
    guard !targets.isEmpty, frontmost || targets.count == 1,
      Set(targets.map(\.bundleId)).count == targets.count
    else { throw ObservationError.invalidOptions }
    for target in targets {
      try target.validate()
      if target.region != nil && !image && !ocr { throw ObservationError.invalidOptions }
    }
    guard AXIsProcessTrusted() else { throw ObservationError.accessibilityRequired }
    if image || ocr {
      guard CGPreflightScreenCaptureAccess() else { throw ObservationError.screenRecordingDenied }
    }
    guard let session = CGSessionCopyCurrentDictionary() as? JSON,
      session["CGSSessionScreenIsLocked"] as? Bool != true,
      session["kCGSSessionOnConsoleKey"] as? Bool == true
    else { throw ObservationError.locked }
  }
}

struct WindowRect {
  let id: CGWindowID
  let frame: CGRect

  init?(_ record: JSON, owner: pid_t) {
    guard record[kCGWindowOwnerPID as String] as? pid_t == owner,
      record[kCGWindowLayer as String] as? Int == 0,
      let number = record[kCGWindowNumber as String] as? CGWindowID,
      let bounds = record[kCGWindowBounds as String] as? [String: CGFloat],
      let x = bounds["X"], let y = bounds["Y"],
      let width = bounds["Width"], let height = bounds["Height"],
      width >= 80, height >= 80
    else { return nil }
    id = number
    frame = CGRect(x: x, y: y, width: width, height: height)
  }

  func matches(_ box: CGRect) -> Bool {
    abs(box.minX - frame.minX) < 1 && abs(box.minY - frame.minY) < 1
      && abs(box.width - frame.width) < 1 && abs(box.height - frame.height) < 1
  }
}

@MainActor struct Scope {
  let target: Target
  let app: NSRunningApplication
  let window: AXUIElement
  let geometry: WindowRect
  let page: Page

  static func select(_ request: Request) throws -> Scope {
    try request.check()
    let target: Target
    let app: NSRunningApplication
    if request.frontmost {
      guard let active = NSWorkspace.shared.frontmostApplication,
        let match = request.targets.first(where: { $0.bundleId == active.bundleIdentifier })
      else { throw ObservationError.frontmostNotAllowed }
      target = match
      app = active
    } else {
      target = request.targets[0]
      let running = NSRunningApplication.runningApplications(withBundleIdentifier: target.bundleId)
        .filter { !$0.isTerminated }
      guard running.count == 1, let instance = running.first else {
        throw running.isEmpty ? ObservationError.windowMissing : ObservationError.ambiguousWindow
      }
      app = instance
    }
    guard app.bundleIdentifier == target.bundleId, !app.isTerminated, !app.isHidden else {
      throw ObservationError.windowMissing
    }
    if target.bundleId == "com.apple.ScreenContinuity"
      && app.bundleURL?.path != "/System/Applications/iPhone Mirroring.app"
    {
      throw ObservationError.windowUnavailable
    }
    // Fail closed for unrecognized browsers that register as web URL handlers.
    if (target.domains ?? []).isEmpty, let url = app.bundleURL,
      let types = Bundle(url: url)?.object(forInfoDictionaryKey: "CFBundleURLTypes") as? [JSON],
      types.contains(where: {
        ($0["CFBundleURLSchemes"] as? [String] ?? []).contains {
          ["http", "https"].contains($0.lowercased())
        }
      })
    {
      throw ObservationError.domainRequired
    }
    let root = AXUIElementCreateApplication(app.processIdentifier)
    AXUIElementSetMessagingTimeout(root, 0.4)
    guard let windows: [AXUIElement] = attr(root, "AXWindows"),
      let records = CGWindowListCopyWindowInfo(
        [.optionOnScreenOnly, .excludeDesktopElements],
        kCGNullWindowID) as? [JSON]
    else { throw ObservationError.windowUnavailable }
    let visible = records.compactMap { WindowRect($0, owner: app.processIdentifier) }
    let focused: AXUIElement? = request.frontmost ? attr(root, "AXFocusedWindow") : nil
    var choices: [(AXUIElement, WindowRect, String)] = []
    for window in windows {
      if request.frontmost && focused.map({ CFEqual($0, window) }) != true { continue }
      guard let frame = bounds(window), attr(window, "AXMinimized") != true else { continue }
      let matching = visible.filter { $0.matches(frame) }
      if matching.isEmpty { continue }
      if let id = target.windowId, !matching.contains(where: { $0.id == id }) { continue }
      if let display = target.displayId {
        guard CGDisplayIsActive(display) != 0,
          CGDisplayBounds(display).contains(CGPoint(x: frame.midX, y: frame.midY))
        else { continue }
      }
      let title: String = attr(window, "AXTitle") ?? ""
      if let part = target.titleContains, !title.localizedCaseInsensitiveContains(part) {
        continue
      }
      // Public AX has no guaranteed window number. Never pick between coincident frames.
      guard matching.count == 1, let found = matching.first else {
        throw ObservationError.ambiguousWindow
      }
      choices.append((window, found, title))
    }
    guard choices.count == 1, let (window, shape, title) = choices.first else {
      throw choices.isEmpty ? ObservationError.windowMissing : ObservationError.ambiguousWindow
    }
    let page: Page
    if let domains = target.domains, !domains.isEmpty {
      page = try Page.browser(window, frame: shape.frame, domains: domains)
    } else {
      page = Page(root: window, rect: shape.frame, title: title, url: nil)
    }
    try guardSensitive(page.title)
    return Scope(target: target, app: app, window: window, geometry: shape, page: page)
  }

  func verify(_ request: Request) throws {
    let other = try Scope.select(request)
    // NSRunningApplication's public identity comparison also covers instances
    // started outside LaunchServices, which have no launchDate.
    guard !app.isTerminated, app.isEqual(other.app),
      other.app.processIdentifier == app.processIdentifier,
      other.geometry.id == geometry.id, other.geometry.frame == geometry.frame,
      CFEqual(other.window, window), CFEqual(other.page.root, page.root),
      other.page.rect == page.rect,
      other.page.title == page.title, other.page.url == page.url
    else { throw ObservationError.windowChanged }
  }

  func capture() async throws -> CGImage {
    let share = try await SCShareableContent.excludingDesktopWindows(
      true, onScreenWindowsOnly: true)
    guard let window = share.windows.first(where: { $0.windowID == geometry.id }),
      window.isOnScreen, window.owningApplication?.processID == app.processIdentifier,
      geometry.matches(window.frame), !app.isTerminated
    else { throw ObservationError.windowChanged }
    let filter = SCContentFilter(desktopIndependentWindow: window)
    let configuration = SCStreamConfiguration()
    configuration.showsCursor = false
    configuration.ignoreShadowsSingleWindow = true
    configuration.shouldBeOpaque = true
    let frame = geometry.frame
    let scale = min(CGFloat(filter.pointPixelScale), 1440 / max(frame.width, frame.height))
    configuration.width = Int((frame.width * scale).rounded())
    configuration.height = Int((frame.height * scale).rounded())
    let full = try await SCScreenshotManager.captureImage(
      contentFilter: filter, configuration: configuration)
    guard full.width == configuration.width, full.height == configuration.height else {
      throw ObservationError.screenCaptureFailed
    }
    if page.url == nil && target.region == nil { return full }
    // Single-window CGImage uses top-left origin. Round inward on all edges.
    let rect = target.region?.inRect(page.rect) ?? page.rect
    let sx = CGFloat(full.width) / frame.width
    let sy = CGFloat(full.height) / frame.height
    let left = ceil((rect.minX - frame.minX) * sx)
    let top = ceil((rect.minY - frame.minY) * sy)
    let right = floor((rect.maxX - frame.minX) * sx)
    let bottom = floor((rect.maxY - frame.minY) * sy)
    guard left < right, top < bottom,
      let sub = full.cropping(
        to: CGRect(x: left, y: top, width: right - left, height: bottom - top))
    else { throw ObservationError.screenCaptureFailed }
    return sub
  }
}

func recognize(_ image: CGImage) throws -> Readout {
  let request = VNRecognizeTextRequest()
  request.recognitionLevel = .accurate
  request.recognitionLanguages = ["zh-Hans", "en-US"]
  request.usesLanguageCorrection = false
  do { try VNImageRequestHandler(cgImage: image, options: [:]).perform([request]) } catch {
    throw ObservationError.ocrFailed
  }
  var result = Readout()
  for entry in request.results ?? [] {
    if let line = entry.topCandidates(1).first?.string {
      try result.add(role: "OCR", value: line)
    }
  }
  return result
}

@main struct Observe {
  @MainActor static func once(_ request: Request) async throws -> JSON {
    if request.preflight == true {
      try request.check()
      return ["ready": true]
    }
    let scope: Scope
    do {
      scope = try Scope.select(request)
    } catch ObservationError.webScopeUnavailable {
      // A remote web subtree may appear only after the first AX query. A
      // second selection still requires exact origin and viewport checks.
      try await Task.sleep(nanoseconds: 150_000_000)
      scope = try Scope.select(request)
    }
    let page = scope.page
    var observed = try page.read(domains: scope.target.domains ?? [])
    let cropped = scope.target.region != nil
    if cropped { observed = Readout() }
    var source = "ax"
    let needsOCR =
      request.ocr
      && (observed.text.count < 20 || scope.target.bundleId == "com.apple.ScreenContinuity")
    var output: JSON = [
      "bundle_id": scope.target.bundleId, "window_id": scope.geometry.id,
      "title": cropped ? "" : cleanText(page.title, limit: 512), "loading": page.loading,
    ]
    if let host = page.url?.host?.lowercased() { output["host"] = host }
    if request.image || needsOCR {
      let image = try await scope.capture()
      try scope.verify(request)
      // A password prompt may appear while the URL and window stay unchanged.
      // Check again before allowing any pixels to leave this process.
      _ = try page.read(domains: scope.target.domains ?? [])
      if needsOCR {
        let optical = try recognize(image)
        if !optical.text.isEmpty {
          observed = optical
          source = "ocr"
        }
      }
      if request.image {
        guard
          let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]),
          data.count <= 4_718_592
        else { throw ObservationError.captureTooLarge }
        output["png"] = data.base64EncodedString()
      }
    }
    if observed.text.isEmpty {
      guard request.image else { throw ObservationError.noReadableContent }
      source = "image"
    }
    try scope.verify(request)
    output["text"] = observed.text
    output["elements"] = observed.elements
    output["source"] = source
    output["truncated"] = observed.truncated
    return output
  }

  @MainActor static func main() async {
    NSApplication.shared.setActivationPolicy(.prohibited)
    let output: JSON
    do {
      let decoder = JSONDecoder()
      decoder.keyDecodingStrategy = .convertFromSnakeCase
      guard let input = readLine(), input.utf8.count <= 65536,
        let request = try? decoder.decode(Request.self, from: Data(input.utf8))
      else { throw ObservationError.invalidOptions }
      output = try await once(request)
    } catch {
      output = ["error": (error as? ObservationError)?.rawValue ?? "screen_capture_failed"]
    }
    let data = (try? JSONSerialization.data(withJSONObject: output)) ?? Data("{}".utf8)
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data([10]))
  }
}
