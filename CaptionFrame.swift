import AppKit
import Vision

// Work in points on a white matte so both dark lettering and dark bubbles are visible.
// Group ink into small patches before OCR. Vision can miss short lines on a large canvas.
struct CaptionFrame {
  let image: CGImage
  let patches: [CGRect]

  private static func spans(_ occupied: [Bool], gap: Int) -> [Range<Int>] {
    var ranges: [Range<Int>] = []
    var start = -1
    var last = -1
    for i in occupied.indices where occupied[i] {
      if start >= 0 && i - last > gap {
        ranges.append(start..<(last + 1))
        start = -1
      }
      if start < 0 { start = i }
      last = i
    }
    if start >= 0 { ranges.append(start..<(last + 1)) }
    return ranges
  }

  init(_ raw: CGImage) throws {
    let w = raw.width
    let h = raw.height
    guard
      let ctx = CGContext(
        data: nil, width: w, height: h, bitsPerComponent: 8,
        bytesPerRow: w, space: CGColorSpaceCreateDeviceGray(),
        bitmapInfo: CGImageAlphaInfo.none.rawValue),
      let buffer = ctx.data
    else { throw ObservationError.screenCaptureFailed }
    let bounds = CGRect(x: 0, y: 0, width: w, height: h)
    ctx.setFillColor(gray: 1, alpha: 1)
    ctx.fill(bounds)
    ctx.draw(raw, in: bounds)
    let pixels = buffer.assumingMemoryBound(to: UInt8.self)
    var rows = [Bool](repeating: false, count: h)
    for y in 0..<h {
      for x in 0..<w where pixels[y * w + x] < 230 {
        rows[y] = true
        break
      }
    }
    var rects: [CGRect] = []
    for ys in Self.spans(rows, gap: 5) {
      var columns = [Bool](repeating: false, count: w)
      for y in ys {
        for x in 0..<w where pixels[y * w + x] < 230 { columns[x] = true }
      }
      for xs in Self.spans(columns, gap: 30) {
        rects.append(CGRect(x: xs.lowerBound, y: ys.lowerBound, width: xs.count, height: ys.count))
        if rects.count > 128 { throw ObservationError.scopeTooComplex }
      }
    }
    guard let result = ctx.makeImage() else { throw ObservationError.screenCaptureFailed }
    image = result
    patches = rects
  }

  // Ignore entire overlapping patches, never OCR just the uncovered tail of
  // a message. A cleared region can be reused later in this run.
  func additions(excluding old: inout [CGRect]) -> [CGRect] {
    old.removeAll { prior in !patches.contains(where: prior.intersects) }
    return patches.filter { box in
      box.height >= 8 && box.width >= 5 && !old.contains(where: box.intersects)
    }
  }

  // Removing a drawing can make other captions jump to entirely new positions.
  // Compare their content as well. Keep baseline text inside this process only.
  private static func key(_ text: String) -> String {
    text.lowercased().filter { $0.isLetter || $0.isNumber }
  }

  func recognize(_ additions: [CGRect], excluding previous: String = "") throws -> String {
    let baseline = Self.key(previous)
    var lines: [String] = []
    guard additions.count <= 16 else { throw ObservationError.scopeTooComplex }
    for box in additions {
      guard let crop = image.cropping(to: box) else { continue }
      // Add white padding without including neighboring drawings.
      let scale = min(4, 2400 / max(crop.width, crop.height))
      let width = (crop.width + 16) * scale
      let height = (crop.height + 16) * scale
      guard scale > 0,
        let ctx = CGContext(
          data: nil, width: width, height: height,
          bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceGray(),
          bitmapInfo: CGImageAlphaInfo.none.rawValue)
      else { throw ObservationError.ocrFailed }
      let bounds = CGRect(x: 0, y: 0, width: width, height: height)
      ctx.setFillColor(gray: 1, alpha: 1)
      ctx.fill(bounds)
      let padding = CGFloat(8 * scale)
      ctx.draw(crop, in: bounds.insetBy(dx: padding, dy: padding))
      guard let enlarged = ctx.makeImage() else { throw ObservationError.ocrFailed }
      let request = VNRecognizeTextRequest()
      request.recognitionLevel = .accurate
      request.recognitionLanguages = ["zh-Hans", "en-US"]
      request.usesLanguageCorrection = false
      try VNImageRequestHandler(cgImage: enlarged, options: [:]).perform([request])
      for match in request.results ?? [] {
        if let text = match.topCandidates(1).first?.string {
          try guardSensitive(text)
          let line = cleanText(text, limit: 600)
          let key = Self.key(line)
          if !key.isEmpty && !baseline.contains(key) { lines.append(line) }
        }
      }
    }
    let text = lines.joined(separator: "\n")
    try guardSensitive(text)
    guard text.count <= 4000 else { throw ObservationError.captureTooLarge }
    return text
  }
}
