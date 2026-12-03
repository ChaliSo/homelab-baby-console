// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "BabyCareTimer",
    defaultLocalization: "en",
    platforms: [
        .iOS(.v17),
        .macOS(.v14),
        .watchOS(.v10),
    ],
    products: [
        .library(
            name: "BabyCareTimerApp",
            targets: ["BabyCareTimerApp"]
        ),
    ],
    targets: [
        .target(
            name: "BabyCareTimerApp"
        ),
        .testTarget(
            name: "BabyCareTimerAppTests",
            dependencies: ["BabyCareTimerApp"]
        ),
    ]
)
