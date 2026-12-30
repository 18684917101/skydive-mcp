// No display access. Exercise the native mask and OCR on synthetic transparent layers.
import AppKit

func frame(_ draw: (CGContext) -> Void) throws -> CaptionFrame {
  let context = CGContext(
    data: nil, width: 800, height: 240, bitsPerComponent: 8, bytesPerRow: 0,
    space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
  NSGraphicsContext.saveGraphicsState()
  defer { NSGraphicsContext.restoreGraphicsState() }
  NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
  draw(context)
  return try CaptionFrame(context.makeImage()!)
}

func label(_ value: String, _ x: Int, _ y: Int, color: NSColor = .black) {
  (value as NSString).draw(
    at: NSPoint(x: x, y: y),
    withAttributes: [
      .font: NSFont.boldSystemFont(ofSize: 25), .foregroundColor: color,
    ])
}

@main struct CaptionFixture {
  static func main() throws {
    var old = try frame { _ in label("OLD MESSAGE", 25, 150) }.patches
    precondition(!old.isEmpty)
    let moved = try frame { _ in label("OLD MESSAGE EXTENDED", 25, 155) }
    precondition(moved.additions(excluding: &old).isEmpty)
    let both = try frame { context in
      label("OLD MESSAGE", 25, 155)
      context.setFillColor(gray: 0, alpha: 1)
      context.fill(CGRect(x: 420, y: 142, width: 250, height: 52))
      label("SAMPLE 781", 440, 152, color: .white)
    }
    let result = try both.recognize(both.additions(excluding: &old))
    precondition(result.contains("781") && !result.contains("OLD"))
    // Removing a neighboring drawing can move an old label outside its old bounds.
    var prior = both.patches
    let previous = try both.recognize(prior)
    let relocated = try frame { _ in label("OLD MESSAGE", 140, 36) }
    let shifted = relocated.additions(excluding: &prior)
    precondition(!shifted.isEmpty)
    let stale = try relocated.recognize(shifted, excluding: previous)
    precondition(stale.isEmpty)
    let blank = try frame { _ in }
    precondition(blank.additions(excluding: &old).isEmpty && old.isEmpty)
    let fresh = try frame { _ in label("ANSWER 253", 25, 150) }
    let answer = try fresh.recognize(fresh.additions(excluding: &old))
    precondition(answer.contains("253"))
    let secret = try frame { _ in label("Password", 420, 150) }
    do {
      _ = try secret.recognize(secret.additions(excluding: &old))
      preconditionFailure("sensitive caption was not filtered")
    } catch ObservationError.sensitiveContent {}
  }
}
