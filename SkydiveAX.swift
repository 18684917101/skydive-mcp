import AppKit
import ApplicationServices
import Foundation

// A small, single-command adapter. The only writable UI is the signed Skydive launcher.
typealias JSON = [String: Any]
let bundleID = "com.openai.sky.dive"
let bundlePath = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(
  ".codex/skydive/Skydive.app")
let input =
  (try? JSONSerialization.jsonObject(with: FileHandle.standardInput.readDataToEndOfFile())) as? JSON
  ?? [:]
let command = input["command"] as? String ?? "inspect"

func finish(_ out: JSON) -> Never {
  let result = (try? JSONSerialization.data(withJSONObject: out)) ?? Data("{}".utf8)
  FileHandle.standardOutput.write(result)
  exit(0)
}
func fail(_ code: String) -> Never { finish(["error": code]) }
func tick(_ duration: Double) { RunLoop.current.run(until: Date(timeIntervalSinceNow: duration)) }
func ax<T>(_ e: AXUIElement, _ name: String) -> T? {
  var o: CFTypeRef?
  guard AXUIElementCopyAttributeValue(e, name as CFString, &o) == .success else { return nil }
  return o as? T
}
func string(_ e: AXUIElement, _ key: String) -> String { ax(e, key) ?? "" }
func desc(_ e: AXUIElement) -> String {
  let label = string(e, "AXDescription")
  return label.isEmpty ? string(e, "AXTitle") : label
}
func nodes(_ root: AXUIElement, _ depth: Int = 7) -> [AXUIElement] {
  guard depth > 0 else { return [root] }
  let children: [AXUIElement] = ax(root, "AXChildren") ?? []
  return [root] + children.prefix(50).flatMap { nodes($0, depth - 1) }
}
func signed(_ url: URL) -> Bool {
  var code: SecStaticCode?
  var req: SecRequirement?
  let requirement =
    #"anchor apple generic and identifier "com.openai.sky.dive" and certificate leaf[subject.OU] = "2DC432GLL2""#
  guard SecStaticCodeCreateWithPath(url as CFURL, [], &code) == errSecSuccess,
    SecRequirementCreateWithString(requirement as CFString, [], &req) == errSecSuccess,
    let code, let req
  else { return false }
  return SecStaticCodeCheckValidity(code, [], req) == errSecSuccess
}
func running() -> NSRunningApplication? {
  let apps = NSRunningApplication.runningApplications(withBundleIdentifier: bundleID).filter {
    !$0.isTerminated
  }
  if apps.count > 1 { fail("multiple_instances") }
  return apps.first
}
func identity(_ app: NSRunningApplication) -> String {
  guard let start = app.launchDate,
    app.bundleURL?.resolvingSymlinksInPath() == bundlePath.resolvingSymlinksInPath(),
    !app.isTerminated
  else { fail("unknown_instance") }
  return "\(app.processIdentifier):\(Int64(start.timeIntervalSince1970 * 1000))"
}
func unlocked() -> Bool {
  guard let session = CGSessionCopyCurrentDictionary() as? JSON else { return false }
  return session["CGSSessionScreenIsLocked"] as? Bool != true
    && session["kCGSSessionOnConsoleKey"] as? Bool != false
}
let installed = Bundle(url: bundlePath)?.bundleIdentifier == bundleID
let trusted = AXIsProcessTrusted()
let textMode = UserDefaults(suiteName: bundleID)?.string(forKey: "skydive.launcherInput") == "text"
let basic: JSON = [
  "installed": installed, "trusted": trusted, "unlocked": unlocked(), "text_mode": textMode,
]
func inspectOrFail(_ code: String) -> Never {
  if command == "inspect" { finish(basic.merging(["state": code]) { _, b in b }) }
  fail(code)
}
guard installed else { inspectOrFail("not_installed") }
guard trusted else { inspectOrFail("accessibility_required") }
guard unlocked() else { inspectOrFail("locked") }

if command == "launch" {
  guard textMode else { fail("select_text_mode_first") }
  guard signed(bundlePath) else { fail("invalid_signature") }
  guard running() == nil else { fail("already_running") }
  // macOS may reuse a process in a concurrent launch. Never claim an older one.
  let since = Date()
  NSWorkspace.shared.openApplication(at: bundlePath, configuration: .init()) { app, error in
    guard let app, error == nil, let started = app.launchDate, started >= since else {
      fail("launch_not_confirmed")
    }
    finish(["instance": identity(app)])
  }
  tick(7)
  fail("launch_timeout")
}
guard let app = running() else { inspectOrFail("closed") }
let instance = identity(app)
if command != "inspect" {
  guard input["instance"] as? String == instance else { fail("instance_changed") }
  guard signed(bundlePath) else { fail("invalid_signature") }
}

struct Panel {
  var state = "unknown"
  var field: AXUIElement?
  var draft: String?
  var stop: AXUIElement?
  var window: AXUIElement?
  var show: AXUIElement?
  var focused = false
  var stopEnabled: Bool?
  var labels: [String] = []
  var menu: [String] = []
  var hasPlaceholder = false
  var slow = false
  // During typing the session menu enables Stop before the app actually starts a task.
  // Only accept that transient condition inside a previously verified editing operation.
  var editing: Bool { state == "idle" || (state == "transition" && stopEnabled == true) }

  init(_ app: NSRunningApplication) {
    let root = AXUIElementCreateApplication(app.processIdentifier)
    AXUIElementSetMessagingTimeout(root, 0.6)
    if let bar: AXUIElement = ax(root, "AXMenuBar") {
      let sections: [AXUIElement] = ax(bar, "AXChildren") ?? []
      for section in sections
      where ["Session", "Window", "Skydive"].contains(string(section, "AXTitle")) {
        for item in nodes(section, 3) where string(item, "AXRole") == "AXMenuItem" {
          let label = desc(item)
          if label.contains("Skydive") || label.contains("Composer") {
            let enabled: Bool? = ax(item, "AXEnabled")
            menu.append(label + (enabled == true ? "+" : "-"))
            if label == "Stop Skydive" { stopEnabled = enabled }
            if label == "Show Composer" && enabled == true { show = item }
          }
        }
      }
    }
    guard let windows: [AXUIElement] = ax(root, "AXWindows") else { return }
    let matches = windows.filter { string($0, "AXTitle") == "Skydive Launcher" }
    if matches.isEmpty && show != nil && stopEnabled == false {
      state = "hidden"
      return
    }
    guard matches.count == 1, let panel = matches.first else { return }
    window = panel
    var working = false
    var paused = false
    var voice = false
    for node in nodes(panel) {
      let role = string(node, "AXRole")
      let name = desc(node)
      if role == "AXTextArea"
        && (name == "Instructions" || string(node, "AXPlaceholderValue") == "Control computer")
      {
        field = node
        draft = ax(node, "AXValue")
        let current: AXUIElement? = ax(root, "AXFocusedUIElement")
        focused = current.map { CFEqual($0, node) } ?? false
        continue
      }
      if role == "AXButton" {
        labels.append(name)
        if name == "Stop Skydive" { stop = node }
      }
      if role == "AXStaticText" && string(node, "AXValue") == "Control computer" {
        hasPlaceholder = true
      }
      if name == "Working" { working = true }
      if [
        "Listening", "Stop listening", "Mute", "Mute microphone", "Stop Voice", "Disconnect voice",
      ].contains(name) {
        voice = true
      }
      let notice = (name + " " + string(node, "AXValue")).lowercased()
      if notice.contains("slow connection") { slow = true }
      if name == "Continue"
        || ["using credits", "limit reached", "out of usage", "usage paused", "buy credits"]
          .contains(where: { notice.contains($0) })
        || (name == "Usage" && notice.contains("paused"))
      {
        paused = true
      }
    }
    if voice {
      state = "voice"
    } else if paused {
      state = "usage_paused"
    } else if working {
      state = "working"
    } else if let s = labels.firstIndex(of: "Stop Skydive"),
      let m = labels.firstIndex(of: "Speak to Skydive"),
      field != nil, draft != nil
    {
      state = m < s ? "working" : (stopEnabled == false ? "idle" : "transition")
    }
  }
  func report() -> JSON {
    var r = basic
    r["state"] = state
    r["instance"] = instance
    r["draft"] = draft?.isEmpty == false
    r["focused"] = focused
    if slow { r["slow_connection"] = true }
    if input["diagnostic"] as? Bool == true {
      r["menu"] = menu
      r["controls"] = labels
      r["placeholder"] = hasPlaceholder
      r["signed"] = signed(bundlePath)
      r["post_access"] = CGPreflightPostEventAccess()
      r["field_focus"] = field.map { (ax($0, "AXFocused") as Bool?) ?? false }
      r["window_focus"] = window.map { (ax($0, "AXFocused") as Bool?) ?? false }
      r["active"] = running()?.isActive
    }
    return r
  }
}
let panel = Panel(app)
func same() -> Bool { !app.isTerminated && unlocked() && running().map(identity) == instance }
func press(_ node: AXUIElement?) {
  guard let node, same(), AXUIElementPerformAction(node, "AXPress" as CFString) == .success else {
    fail("action_failed")
  }
}
func key(_ key: CGKeyCode) {
  guard let source = CGEventSource(stateID: .privateState),
    let down = CGEvent(keyboardEventSource: source, virtualKey: key, keyDown: true),
    let up = CGEvent(keyboardEventSource: source, virtualKey: key, keyDown: false),
    CGPreflightPostEventAccess(), same()
  else { fail("cannot_post") }
  down.flags = []
  up.flags = []
  down.postToPid(app.processIdentifier)
  tick(0.03)
  up.postToPid(app.processIdentifier)
}
switch command {
case "inspect": finish(panel.report())
case "show":
  guard panel.state == "hidden", textMode else { fail("cannot_show") }
  press(panel.show)
  finish(["shown": true])
case "quit":
  guard panel.state == "idle", panel.draft == "", panel.stopEnabled != true, same() else {
    fail("unsafe_quit")
  }
  guard app.terminate() else { fail("quit_refused") }
  for _ in 0..<30 {
    tick(0.07)
    if app.isTerminated || running().map(identity) != instance { finish(["exited": true]) }
  }
  fail("exit_unconfirmed")
case "stop":
  guard ["working", "usage_paused"].contains(panel.state), panel.draft == "" else {
    fail("unsafe_stop")
  }
  press(panel.stop)
  finish(["stop_requested": true])
case "submit":
  guard textMode else { fail("select_text_mode_first") }
  guard let task = input["instruction"] as? String, !task.isEmpty, task.utf16.count <= 8000,
    panel.state == "idle", panel.draft == "", let field = panel.field, let window = panel.window,
    same()
  else { fail("not_idle") }
  if !panel.focused || !app.isActive {
    _ = app.activate(options: [])
    tick(0.12)
    _ = AXUIElementPerformAction(window, "AXRaise" as CFString)
    _ = AXUIElementSetAttributeValue(field, "AXFocused" as CFString, kCFBooleanTrue)
    tick(0.12)
  }
  let ready = Panel(app)
  guard same(), ready.focused, ready.state == "idle", ready.draft == "", let target = ready.field,
    CFEqual(target, field)
  else { fail("focus_unconfirmed") }
  // The non-activating panel can claim focus with no keyboard responder.
  // Verify keyboard routing on submit only, without typing any user content first.
  guard ready.hasPlaceholder else { fail("not_empty") }
  key(49)
  tick(0.13)
  var probe = Panel(app)
  for _ in 0..<5 {
    if probe.draft != "" { break }
    tick(0.07)
    probe = Panel(app)
  }
  guard probe.editing, probe.draft == " ", probe.focused,
    let probeField = probe.field, CFEqual(probeField, field)
  else {
    if probe.draft == " ", probe.editing, let e = probe.field, CFEqual(e, field), same() {
      _ = AXUIElementSetAttributeValue(field, "AXValue" as CFString, "" as CFString)
    }
    fail(probe.draft == "" ? "no_keyboard_focus" : "input_changed")
  }
  key(51)
  tick(0.1)
  let empty = Panel(app)
  guard empty.editing, empty.draft == "", empty.focused, empty.hasPlaceholder,
    let clean = empty.field, CFEqual(clean, field), same()
  else { fail("input_changed") }
  guard AXUIElementSetAttributeValue(field, "AXValue" as CFString, task as CFString) == .success
  else { fail("write_failed") }
  tick(0.25)
  let filled = Panel(app)
  guard filled.editing, filled.focused, filled.draft == task, !filled.hasPlaceholder,
    let current = filled.field, CFEqual(current, field), same()
  else {
    if same(), filled.draft == task, filled.editing {
      _ = AXUIElementSetAttributeValue(field, "AXValue" as CFString, "" as CFString)
    }
    fail("draft_mismatch")
  }
  let expired = (input["expires"] as? Double).map { Date().timeIntervalSince1970 >= $0 } ?? false
  let cancelled =
    (input["cancel_path"] as? String).map { FileManager.default.fileExists(atPath: $0) } ?? false
  if cancelled || expired {
    if same(), string(field, "AXValue") == task {
      _ = AXUIElementSetAttributeValue(field, "AXValue" as CFString, "" as CFString)
    }
    fail(expired ? "expired_before_return" : "cancel_before_return")
  }
  key(36)
  tick(0.15)
  finish(["posted": true])
default: fail("unknown_command")
}
