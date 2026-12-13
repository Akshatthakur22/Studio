import AVFoundation
import CoreMedia
import Foundation
import Speech

private struct Segment: Encodable {
    let id: Int
    let start: Double
    let end: Double
    let duration: Double
    let text: String
}

private struct Options {
    let input: URL
    let output: URL

    init(arguments: [String]) throws {
        var values: [String: String] = [:]
        var index = 1
        while index < arguments.count {
            let key = arguments[index]
            guard key == "--input" || key == "--output", index + 1 < arguments.count else {
                throw NSError(
                    domain: "AppleSTT",
                    code: 2,
                    userInfo: [NSLocalizedDescriptionKey: "Usage: apple-stt --input FILE --output FILE"]
                )
            }
            values[key] = arguments[index + 1]
            index += 2
        }
        guard let input = values["--input"], let output = values["--output"] else {
            throw NSError(
                domain: "AppleSTT",
                code: 2,
                userInfo: [NSLocalizedDescriptionKey: "Both --input and --output are required"]
            )
        }
        self.input = URL(fileURLWithPath: input)
        self.output = URL(fileURLWithPath: output)
    }
}

@main
private struct AppleSTT {
    static func main() async throws {
        let options = try Options(arguments: CommandLine.arguments)
        guard FileManager.default.fileExists(atPath: options.input.path) else {
            throw NSError(
                domain: "AppleSTT",
                code: 3,
                userInfo: [NSLocalizedDescriptionKey: "Input audio file not found: \(options.input.path)"]
            )
        }

        guard let locale = await SpeechTranscriber.supportedLocale(
            equivalentTo: Locale(identifier: "en-US")
        ) else {
            throw NSError(
                domain: "AppleSTT",
                code: 4,
                userInfo: [NSLocalizedDescriptionKey: "macOS SpeechTranscriber does not support en-US"]
            )
        }
        let transcriber = SpeechTranscriber(
            locale: locale,
            transcriptionOptions: [],
            reportingOptions: [],
            attributeOptions: [.audioTimeRange]
        )
        if let request = try await AssetInventory.assetInstallationRequest(
            supporting: [transcriber]
        ) {
            try await request.downloadAndInstall()
        }

        let analyzer = SpeechAnalyzer(modules: [transcriber])
        let audioFile = try AVAudioFile(forReading: options.input)
        try await analyzer.start(inputAudioFile: audioFile, finishAfterFile: true)

        var segments: [Segment] = []
        for try await result in transcriber.results where result.isFinal {
            let start = CMTimeGetSeconds(result.range.start)
            let end = CMTimeGetSeconds(result.range.end)
            let text = String(result.text.characters).trimmingCharacters(in: .whitespacesAndNewlines)
            guard start.isFinite, end.isFinite, start >= 0, end > start, !text.isEmpty else {
                continue
            }
            segments.append(
                Segment(
                    id: segments.count + 1,
                    start: start,
                    end: end,
                    duration: end - start,
                    text: text
                )
            )
        }

        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        let data = try encoder.encode(segments)
        try FileManager.default.createDirectory(
            at: options.output.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        try data.write(to: options.output, options: .atomic)
    }
}
