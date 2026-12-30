// Read only. All text comes from an explicitly scoped window or one web area.
import AppKit
import ApplicationServices

enum ObservationError: String, Error {
  case invalidOptions = "invalid_options"
  case locked = "locked"
  case screenRecordingDenied = "screen_recording_denied"
  case accessibilityRequired = "accessibility_required"
  case windowMissing = "window_missing"
  case ambiguousWindow = "ambiguous_window"
  case windowChanged = "window_changed"
  case windowUnavailable = "window_unavailable"
  case frontmostNotAllowed = "frontmost_not_allowed"
  case domainRequired = "domain_required"
  case domainNotAllowed = "domain_not_allowed"
  case webScopeUnavailable = "web_scope_unavailable"
  case sensitiveContent = "sensitive_content"
  case noReadableContent = "no_readable_content"
  case captureTooLarge = "capture_too_large"
  case screenCaptureFailed = "screen_capture_failed"
  case ocrFailed = "ocr_failed"
  case scopeTooComplex = "scope_too_complex"
}

func attr<T>(_ node: AXUIElement, _ key: String) -> T? {
  var result: CFTypeRef?
  guard AXUIElementCopyAttributeValue(node, key as CFString, &result) == .success else {
    return nil
  }
  return result as? T
}

private func axFields(_ node: AXUIElement, _ names: [String]) throws -> [Any] {
  var result: CFArray?
  guard AXUIElementCopyMultipleAttributeValues(node, names as CFArray, [], &result) == .success,
    let fields = result as? [Any], fields.count == names.count
  else { throw ObservationError.windowChanged }
  return fields
}

private func axFrame(_ position: Any?, _ size: Any?) -> CGRect? {
  guard let position, let size, CFGetTypeID(position as CFTypeRef) == AXValueGetTypeID(),
    CFGetTypeID(size as CFTypeRef) == AXValueGetTypeID()
  else { return nil }
  var origin = CGPoint.zero
  var extent = CGSize.zero
  guard AXValueGetValue(position as! AXValue, .cgPoint, &origin),
    AXValueGetValue(size as! AXValue, .cgSize, &extent), extent.width > 0, extent.height > 0
  else { return nil }
  return CGRect(origin: origin, size: extent)
}

func bounds(_ node: AXUIElement) -> CGRect? {
  axFrame(attr(node, "AXPosition") as AXValue?, attr(node, "AXSize") as AXValue?)
}

// Do not export raw URLs, notably query strings, fragments and user information.
private let urlText = try! NSRegularExpression(
  pattern:
    #"(?i)(?:[a-z][a-z0-9+.-]*://|(?:\b[a-z0-9-]+\.)+[a-z]{2,}(?:/|\?|#)|[?&][a-z0-9_-]+=)\S*"#
)
// A product description such as “无需验证码” is not a challenge. Text
// inside secure controls is always rejected independently of these heuristics.
private let secretText = try! NSRegularExpression(
  pattern: [
    #"(?<!无需)(?<!不用)(?<!不需要)验证码|校验码|动态口令|短信代码|扫码登[录陸]|^(?:密码|账号|会员)登录"#,
    #"登录密码|输入密码|输入口令|登录后继续|登录后查看|请先登[录陸]|^.{0,8}登[录陸][ !！。]*$"#,
    #"人机验证|安全验证|身份验证|二步验证|双重认证|恢复密钥|助记词|私钥|验证码\s*[:：]?\s*\d"#,
    #"\b(?:sign[ -]?in|log[ -]?in|two[- ]factor|one[- ]time (?:pass|code)|verification code)\b"#,
    #"\b(?:password|passcode|captcha|recovery (?:key|code)|private key|secret key)\b"#,
    #"\b(?:api[_ -]?key\s*[:=]|authorization\s*:|bearer\s+[a-z0-9_-]{10,}|sk-[a-z0-9_-]{18,})"#,
  ].joined(separator: "|"), options: [.caseInsensitive, .anchorsMatchLines]
)

func guardSensitive(_ input: String) throws {
  guard secretText.firstMatch(in: input, range: NSRange(input.startIndex..., in: input)) == nil
  else { throw ObservationError.sensitiveContent }
}

func cleanText(_ raw: String, limit: Int) -> String {
  let result = urlText.stringByReplacingMatches(
    in: raw, range: NSRange(raw.startIndex..., in: raw), withTemplate: "[URL]")
  return String(result.split(whereSeparator: \.isWhitespace).joined(separator: " ").prefix(limit))
}

struct Readout {
  var elements: [[String: String]] = []
  var text = ""
  var truncated = false

  mutating func add(role: String, value: String) throws {
    try guardSensitive(value)
    let limited = cleanText(value, limit: 600)
    guard !limited.isEmpty else { return }
    let left = 24_000 - text.count - (text.isEmpty ? 0 : 1)
    if elements.count >= 200 || left <= 0 {
      truncated = true
      return
    }
    let line = String(limited.prefix(left))
    if value.count > 600 || line.count < limited.count { truncated = true }
    elements.append(["role": String(role.prefix(64)), "text": line])
    if !text.isEmpty { text.append("\n") }
    text.append(line)
  }
}

// A web area is scoped by its actual AXURL. Neither the window title nor an
// address-bar string is trusted to identify the origin.
struct Page {
  let root: AXUIElement
  let rect: CGRect
  let title: String
  let url: URL?

  var loading: Bool {
    attr(root, "AXLoaded") == false || attr(root, "AXBusy") == true
  }

  static func webURL(_ root: AXUIElement, domains: [String]) throws -> URL {
    let address: URL? = attr(root, "AXURL")
    let string: String? = address == nil ? attr(root, "AXURL") : nil
    guard let url = address ?? string.flatMap(URL.init(string:)),
      ["https", "http"].contains(url.scheme?.lowercased()),
      let host = url.host?.lowercased(), url.user == nil, url.password == nil
    else { throw ObservationError.webScopeUnavailable }
    // Identity providers may use a distinct host. Surface only the blocker
    // and suspend sampling before evaluating the normal origin policy.
    if url.path.range(
      of: #"(?i)(?:^|/)(?:login|signin|sign-in|log-in|password|captcha|auth|oauth2?|authorize|"#
        + #"verify|verification|mfa|otp|two-factor|challenge)(?:[./]|$)"#,
      options: .regularExpression) != nil
    {
      throw ObservationError.sensitiveContent
    }
    guard domains.contains(where: { $0.lowercased() == host }) else {
      throw ObservationError.domainNotAllowed
    }
    return url
  }

  static func browser(_ window: AXUIElement, frame: CGRect, domains: [String]) throws -> Page {
    var areas: [(AXUIElement, CGRect)] = []
    var budget = 1_000
    func visit(_ node: AXUIElement, depth: Int, viewport: CGRect?) throws {
      guard depth <= 32, budget > 0 else { throw ObservationError.scopeTooComplex }
      budget -= 1
      let values = try axFields(node, ["AXRole", "AXHidden", "AXChildren", "AXPosition", "AXSize"])
      guard values[1] as? Bool != true, let role = values[0] as? String else { return }
      let box = axFrame(values[3], values[4])
      if role == "AXWebArea" {
        // WebKit can report the full document here. Restrict both text and
        // pixels to the enclosing scroll viewport, even after scrolling.
        guard let box, viewport != nil || frame.insetBy(dx: -1, dy: -1).contains(box)
        else { throw ObservationError.webScopeUnavailable }
        let visible = (viewport ?? frame).intersection(box)
        if !visible.isEmpty { areas.append((node, visible)) }
        return
      }
      switch role {
      case "AXSheet", "AXDialog", "AXSecureTextField":
        throw ObservationError.sensitiveContent
      case "AXToolbar", "AXMenu", "AXMenuBar", "AXButton", "AXStaticText":
        return
      default:
        var clip = viewport
        if role == "AXScrollArea", let box {
          clip = (viewport ?? frame).intersection(box)
        }
        for child in values[2] as? [AXUIElement] ?? [] {
          try visit(child, depth: depth + 1, viewport: clip)
        }
      }
    }
    try visit(window, depth: 0, viewport: nil)
    guard areas.count == 1, let (root, rect) = areas.first,
      rect.width >= 50, rect.height >= 50
    else { throw ObservationError.webScopeUnavailable }
    let url = try webURL(root, domains: domains)
    let title: String = attr(root, "AXTitle") ?? attr(root, "AXDescription") ?? ""
    return Page(root: root, rect: frame.intersection(rect), title: title, url: url)
  }

  func read(domains: [String]) throws -> Readout {
    var result = Readout()
    var remaining = 1_500
    func visit(_ node: AXUIElement, depth: Int) throws {
      guard remaining > 0, depth <= 48 else { throw ObservationError.scopeTooComplex }
      remaining -= 1
      let fields = try axFields(
        node,
        [
          "AXRole", "AXSubrole", "AXHidden", "AXProtectedContent", "AXPosition", "AXSize",
          "AXChildren", "AXVisibleChildren",
        ])
      guard fields[2] as? Bool != true, let role = fields[0] as? String else { return }
      if role == "AXSecureTextField" || fields[1] as? String == "AXSecureTextField"
        || fields[3] as? Bool == true
      {
        throw ObservationError.sensitiveContent
      }
      if role == "AXWebArea" && depth != 0 {
        // Unknown web containers and embedded documents are not evidence.
        guard !domains.isEmpty else { throw ObservationError.domainRequired }
        _ = try Page.webURL(node, domains: domains)
      }
      if let subrole = fields[1] as? String,
        ["AXCloseButton", "AXZoomButton", "AXMinimizeButton", "AXFullScreenButton"].contains(
          subrole)
      {
        return
      }
      let children = fields[7] as? [AXUIElement] ?? fields[6] as? [AXUIElement] ?? []
      let visible = axFrame(fields[4], fields[5]).map(rect.intersects) ?? (url == nil)
      if visible && depth > 0
        && !["AXScrollBar", "AXSplitter", "AXWindow", "AXWebArea"].contains(role)
      {
        let values = try axFields(
          node, ["AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue"])
        if let placeholder = values[3] as? String { try guardSensitive(placeholder) }
        var parts = [String]()
        for value in values.prefix(3) {
          if let string = value as? String, !string.isEmpty, !parts.contains(string) {
            parts.append(string)
          }
        }
        try result.add(role: role, value: parts.joined(separator: " "))
      }
      for child in children { try visit(child, depth: depth + 1) }
    }
    try visit(root, depth: 0)
    return result
  }
}
