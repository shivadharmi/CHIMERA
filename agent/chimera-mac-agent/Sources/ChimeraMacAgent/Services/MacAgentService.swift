// MacAgentService.swift
//
// Concrete handler for the chimera.mac_agent.v1.MacAgent service.
//
// Only Health is implemented in work item 2. Every other RPC throws
// UNIMPLEMENTED until work items 3–6 wire the real backends; that way
// the service registers cleanly at startup and the Python client gets
// a clear, structured "not yet" instead of a 404.

import Foundation
import GRPCCore
import SwiftProtobuf

struct MacAgentService: ChimeraMacAgent.SimpleServiceProtocol {
    // MARK: Health (work item 2)

    func health(
        request _: ChimeraHealthRequest,
        context _: GRPCCore.ServerContext
    ) async throws -> ChimeraHealthResponse {
        var response = ChimeraHealthResponse()
        response.agentName = AgentInfo.name
        response.version = AgentInfo.version
        response.buildSha = AgentInfo.buildSha
        response.osVersion = AgentInfo.osVersion
        response.capabilities = AgentInfo.capabilities

        var startedAt = Google_Protobuf_Timestamp()
        let interval = AgentInfo.startedAt.timeIntervalSince1970
        startedAt.seconds = Int64(interval)
        startedAt.nanos = Int32((interval - Double(Int64(interval))) * 1_000_000_000)
        response.startedAt = startedAt

        return response
    }

    // MARK: Not-yet-implemented endpoints

    func snapshotAccessibilityTree(
        request: ChimeraAXSnapshotRequest,
        context _: GRPCCore.ServerContext
    ) async throws -> ChimeraAXSnapshotResponse {
        return try AccessibilityCapture.snapshot(request: request)
    }

    func captureScreen(
        request: ChimeraCaptureScreenRequest,
        context _: GRPCCore.ServerContext
    ) async throws -> ChimeraCaptureScreenResponse {
        return try await ScreenCapture.capture(request: request)
    }

    func runAppleScript(
        request: ChimeraAppleScriptRequest,
        context _: GRPCCore.ServerContext
    ) async throws -> ChimeraAppleScriptResponse {
        return try await AppleScriptBridge.run(request: request)
    }

    func watchFilesystem(
        request: ChimeraFSWatchRequest,
        response: GRPCCore.RPCWriter<ChimeraFSEvent>,
        context _: GRPCCore.ServerContext
    ) async throws {
        try await FSEventsWatcher.watch(request: request, writer: response)
    }

    func injectKeystrokes(
        request: ChimeraInjectKeystrokesRequest,
        context _: GRPCCore.ServerContext
    ) async throws -> ChimeraInjectKeystrokesResponse {
        return try KeystrokeInjector.inject(request: request)
    }

    func injectMouse(
        request: ChimeraInjectMouseRequest,
        context _: GRPCCore.ServerContext
    ) async throws -> ChimeraInjectMouseResponse {
        return try MouseInjector.inject(request: request)
    }
}
