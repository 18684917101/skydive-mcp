// A throwaway, offline AppKit window. Has no network, mic, automation or Skydive access.
import AppKit

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let menu = NSMenu()
let first = NSMenuItem()
menu.addItem(first)
first.submenu = NSMenu(title: "Fixture")
let session = NSMenuItem(title: "Session", action: nil, keyEquivalent: "")
menu.addItem(session)
let sessionMenu = NSMenu(title: "Session")
session.submenu = sessionMenu
sessionMenu.autoenablesItems = false
let item = NSMenuItem(title: "Stop Skydive", action: nil, keyEquivalent: "")
item.isEnabled = false
sessionMenu.addItem(item)
app.mainMenu = menu
let panel = NSWindow(
  contentRect: NSRect(x: 100, y: 90, width: 420, height: 160),
  styleMask: [.titled, .closable], backing: .buffered, defer: false)
panel.title = "Local lifecycle fixture"
let label = NSTextField(labelWithString: "本地生命周期测试 · 仅测试窗口启动和退出")
label.frame = NSRect(x: 18, y: 119, width: 390, height: 25)
panel.contentView?.addSubview(label)
let editor = NSTextView(frame: NSRect(x: 10, y: 65, width: 400, height: 42))
editor.setAccessibilityLabel("Instructions")
panel.contentView?.addSubview(editor)
for (i, title) in ["Stop Skydive", "Speak to Skydive"].enumerated() {
  let button = NSButton(title: title, target: nil, action: nil)
  button.frame = NSRect(x: 12 + i * 195, y: 20, width: 170, height: 30)
  button.isEnabled = false
  panel.contentView?.addSubview(button)
}
panel.makeKeyAndOrderFront(nil)
app.activate()
Timer.scheduledTimer(withTimeInterval: 15, repeats: false) { _ in
  NSApplication.shared.terminate(nil)
}
app.run()
