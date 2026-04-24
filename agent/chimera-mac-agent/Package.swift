// swift-tools-version: 6.0
//
// CHIMERA mac-agent (Phase 3 work item 2).
//
// Skeleton: gRPC server with a Health endpoint. Additional endpoints
// (AX snapshot, screen capture, AppleScript, FSEvents) land in work
// items 3–6 and plug into the same service implementation.

import PackageDescription

let package = Package(
    name: "chimera-mac-agent",
    platforms: [.macOS("15.0")],  // grpc-swift v2 + generated code floor
    products: [
        .executable(name: "chimera-mac-agent", targets: ["ChimeraMacAgent"]),
    ],
    dependencies: [
        .package(url: "https://github.com/grpc/grpc-swift-2.git", from: "2.0.0"),
        .package(url: "https://github.com/grpc/grpc-swift-nio-transport.git", from: "2.0.0"),
        .package(url: "https://github.com/grpc/grpc-swift-protobuf.git", from: "2.0.0"),
    ],
    targets: [
        .executableTarget(
            name: "ChimeraMacAgent",
            dependencies: [
                .product(name: "GRPCCore", package: "grpc-swift-2"),
                .product(name: "GRPCNIOTransportHTTP2", package: "grpc-swift-nio-transport"),
                .product(name: "GRPCProtobuf", package: "grpc-swift-protobuf"),
            ],
            path: "Sources/ChimeraMacAgent"
        ),
        // No .testTarget here on purpose. The CommandLineTools-only
        // toolchain used on unadorned macOS hosts lacks both XCTest and
        // Swift Testing. End-to-end behavior is covered by
        // tests/macos/test_mac_agent_smoke.py which spawns the real
        // binary over HTTP/2 — a stronger check than any in-process
        // Swift unit test. If you want Swift-side XCTest coverage,
        // install Xcode and restore a `.testTarget(...)` entry.
    ]
)
