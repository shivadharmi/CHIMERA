// AgentInfo.swift
//
// Static-ish metadata about the running agent process. Populated once
// at process start and surfaced through the Health RPC so the Python
// client can log versions and skip calls for caps an older build
// lacks.

import Foundation

enum AgentInfo {
    static let name = "chimera-mac-agent"

    /// Keep in lock-step with the CHIMERA Python package version.
    static let version = "0.1.0"

    /// Build provenance. Populated by the release build script via the
    /// CHIMERA_BUILD_SHA env var; falls back to "dev" for local builds.
    static var buildSha: String {
        ProcessInfo.processInfo.environment["CHIMERA_BUILD_SHA"] ?? "dev"
    }

    /// Process start timestamp, frozen once and returned in every
    /// HealthResponse so callers can compute uptime.
    static let startedAt: Date = Date()

    /// e.g. "26.3.1" on macOS 26 Sequoia successor.
    static var osVersion: String {
        let v = ProcessInfo.processInfo.operatingSystemVersion
        return "\(v.majorVersion).\(v.minorVersion).\(v.patchVersion)"
    }

    /// Capabilities this build claims to implement. Work items 3–6
    /// flip these on as the underlying endpoints land. Until then the
    /// service returns UNIMPLEMENTED for the unwired ones, which is
    /// the honest answer.
    static let capabilities: [ChimeraCapability] = [
        .ax,            // work item 3
        .screen,        // work item 4
        .applescript,   // work item 5
        .fsevents,      // work item 6
        .mouse,         // computer-use: CGEventPost mouse injection
    ]
}
