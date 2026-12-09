import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
guard args.count >= 3 else {
    FileHandle.standardError.write("usage: vision_index <library> <out.json> [max]\n".data(using: .utf8)!)
    exit(2)
}
let root = URL(fileURLWithPath: args[1])
let outURL = URL(fileURLWithPath: args[2])
let maxFiles = args.count > 3 ? (Int(args[3]) ?? 100000) : 100000
let since = args.count > 4 ? (Double(args[4]) ?? 0) : 0
let exts: Set<String> = ["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"]

func cgImage(_ url: URL) -> CGImage? {
    guard let img = NSImage(contentsOf: url) else { return nil }
    var rect = CGRect(origin: .zero, size: img.size)
    return img.cgImage(forProposedRect: &rect, context: nil, hints: nil)
}

var files: [URL] = []
if let en = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil) {
    for case let url as URL in en {
        if url.pathComponents.contains("_index") { continue }
        if exts.contains(url.pathExtension.lowercased()) { files.append(url) }
    }
}
files.sort { $0.path < $1.path }
if files.count > maxFiles { files = Array(files.prefix(maxFiles)) }

var results: [[String: Any]] = []
for (idx, url) in files.enumerated() {
    let attrs = try? FileManager.default.attributesOfItem(atPath: url.path)
    let mtime = (attrs?[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0
    if mtime <= since { continue }
    guard let img = cgImage(url) else { continue }
    let handler = VNImageRequestHandler(cgImage: img, options: [:])
    let classify = VNClassifyImageRequest()
    let ocr = VNRecognizeTextRequest()
    ocr.recognitionLevel = .accurate
    ocr.recognitionLanguages = ["zh-Hans", "en-US"]
    ocr.usesLanguageCorrection = true
    do {
        try handler.perform([classify, ocr])
    } catch {
        continue
    }
    var labels: [[String: Any]] = []
    if let obs = classify.results {
        for o in obs.prefix(10) where o.confidence >= 0.05 {
            labels.append(["label": o.identifier, "confidence": Double(o.confidence)])
        }
    }
    var texts: [String] = []
    if let obs = ocr.results {
        for o in obs {
            if let c = o.topCandidates(1).first { texts.append(c.string) }
        }
    }
    let rel = url.path.replacingOccurrences(of: root.path + "/", with: "")
    results.append(["path": url.path, "rel": rel, "labels": labels, "text": texts, "mtime": mtime])
    if (idx + 1) % 25 == 0 {
        FileHandle.standardError.write("vision \(idx + 1)/\(files.count)\n".data(using: .utf8)!)
    }
}

let data = try JSONSerialization.data(withJSONObject: results, options: [.prettyPrinted, .sortedKeys])
try data.write(to: outURL)
print("vision: \(results.count) images -> \(outURL.path)")
