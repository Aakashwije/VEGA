// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "VegaNotch",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .library(name: "VegaNotchCore", targets: ["VegaNotchCore"]),
        .executable(name: "VegaNotch", targets: ["VegaNotch"])
    ],
    targets: [
        .target(
            name: "VegaNotchCore",
            path: "Sources/VegaNotchCore"
        ),
        .executableTarget(
            name: "VegaNotch",
            dependencies: ["VegaNotchCore"],
            path: "Sources/VegaNotch"
        ),
        .testTarget(
            name: "VegaNotchTests",
            dependencies: ["VegaNotchCore"],
            path: "Tests/VegaNotchTests"
        )
    ]
)
