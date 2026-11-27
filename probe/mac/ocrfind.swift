import AppKit
import Foundation
import Vision

// ocrfind PNG [needle]: recognised text lines with centre points in image
// pixels (top-left origin). With a needle, only lines containing it.
// The accurate recogniser started failing on the rig on 2026-11-18 (e5rt
// error 13 from the Neural Engine path); on any failure this falls back to the
// fast recogniser on a 2x upscale, which reads the small menu labels well.
let a = CommandLine.arguments
guard let img = NSImage(contentsOfFile: a[1]),
      let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { exit(66) }
let needle = a.count > 2 ? a[2].lowercased() : nil
let w = Double(cg.width), h = Double(cg.height)

func recognise(_ image: CGImage, _ level: VNRequestTextRecognitionLevel) throws -> [VNRecognizedTextObservation] {
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = level
    req.usesLanguageCorrection = false
    try VNImageRequestHandler(cgImage: image, options: [:]).perform([req])
    return req.results ?? []
}

func upscaled(_ image: CGImage, _ k: Int) -> CGImage? {
    let space = CGColorSpace(name: CGColorSpace.sRGB)!
    guard let ctx = CGContext(data: nil, width: image.width * k, height: image.height * k, bitsPerComponent: 8, bytesPerRow: 0,
                              space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
    ctx.interpolationQuality = .high
    ctx.draw(image, in: CGRect(x: 0, y: 0, width: image.width * k, height: image.height * k))
    return ctx.makeImage()
}

// The failing accurate path also costs ~26 s before it throws, so the fast
// path is the default; OCRFIND_ACCURATE=1 tries accurate first.
var results: [VNRecognizedTextObservation] = []
if ProcessInfo.processInfo.environment["OCRFIND_ACCURATE"] == "1", let r = try? recognise(cg, .accurate) {
    results = r
} else if let big = upscaled(cg, 2), let r = try? recognise(big, .fast) {
    results = r  // bounding boxes are normalised, so the scale drops out
} else {
    exit(70)
}
for o in results {
    guard let t = o.topCandidates(1).first?.string else { continue }
    if let n = needle, !t.lowercased().contains(n) { continue }
    let b = o.boundingBox
    let cx = (b.midX) * w, cy = (1 - b.midY) * h
    print("\(Int(cx))\t\(Int(cy))\t\(Int(b.width * w))x\(Int(b.height * h))\t\(t)")
}
