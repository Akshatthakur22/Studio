// swift-tools-version: 6.2
import PackageDescription

let package = Package(
    name: "AppleSTT",
    platforms: [.macOS("26.0")],
    products: [
        .executable(name: "apple-stt", targets: ["AppleSTT"])
    ],
    targets: [
        .executableTarget(name: "AppleSTT")
    ]
)
