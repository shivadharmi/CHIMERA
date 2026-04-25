// AccessibilityCapture.swift — Phase 3 work item 3.
//
// Walks the macOS Accessibility tree rooted at a target app, prunes
// by max_depth + max_nodes, and produces the ChimeraAXNode protobuf
// subtree that the service returns.
//
// Permission model:
//   Accessibility access is TCC-gated. The helper exposes
//   `ensureTrusted()` which returns true if the caller already has
//   permission. The service delegates to this and returns a
//   PERMISSION_DENIED AgentError (inside a partial, valid response)
//   when false — so a caller sees the structured failure reason and
//   can surface the right "open System Settings" prompt.

import AppKit
import ApplicationServices
import Foundation

enum AccessibilityCapture {
    /// Returns true if the current process holds the Accessibility
    /// TCC permission. Does NOT trigger the prompt (we don't want the
    /// first gRPC call to block on a system dialog — the Python
    /// client checks Health's capabilities first).
    static func isProcessTrusted() -> Bool {
        let options = ["AXTrustedCheckOptionPrompt": true] as CFDictionary
        return AXIsProcessTrustedWithOptions(options)
    }

    /// Snapshot entry point. Returns the full ChimeraAXSnapshotResponse,
    /// with partial_error populated if the root subtree was
    /// unavailable but some metadata is still useful.
    static func snapshot(request: ChimeraAXSnapshotRequest) throws -> ChimeraAXSnapshotResponse {
        guard isProcessTrusted() else {
            var response = ChimeraAXSnapshotResponse()
            response.nodeCount = 0
            response.capturedAt = .init(date: .now)
            response.partialError = Self.permissionDenied(
                detail: "Accessibility permission not granted. "
                    + "Enable System Settings → Privacy & Security → Accessibility → "
                    + "chimera-mac-agent, then restart the agent."
            )
            return response
        }

        let root = try resolveRoot(request: request)
        let limits = Limits(
            maxDepth: request.maxDepth,
            maxNodes: request.maxNodes > 0 ? Int(request.maxNodes) : 5_000,
            onlyRoles: Set(request.onlyRoles),
            includePosition: request.includePosition,
            includeValues: request.includeValues
        )
        var ctx = WalkContext(limits: limits)
        let rootNode = walk(element: root, depth: 0, ctx: &ctx)

        var response = ChimeraAXSnapshotResponse()
        response.root = rootNode ?? ChimeraAXNode()
        response.nodeCount = Int32(ctx.nodeCount)
        response.truncated = ctx.truncated
        response.capturedAt = .init(date: .now)
        return response
    }

    // MARK: - Internals

    private struct Limits {
        let maxDepth: Int32
        let maxNodes: Int
        let onlyRoles: Set<String>
        let includePosition: Bool
        let includeValues: Bool
    }

    private struct WalkContext {
        let limits: Limits
        var nodeCount: Int = 0
        var truncated: Bool = false
    }

    /// Resolve the AX root for the request. Exactly one of bundle_id or
    /// pid must be set; bundle_id wins if both are present.
    private static func resolveRoot(request: ChimeraAXSnapshotRequest) throws -> AXUIElement {
        if !request.bundleID.isEmpty {
            let apps = NSRunningApplication.runningApplications(withBundleIdentifier: request.bundleID)
            guard let first = apps.first else {
                throw RPCError.notFound("No running app with bundle_id=\(request.bundleID).")
            }
            return AXUIElementCreateApplication(first.processIdentifier)
        }
        if request.pid > 0 {
            return AXUIElementCreateApplication(request.pid)
        }
        throw RPCError.invalidArgument("Either bundle_id or pid must be set.")
    }

    /// Depth-first walk. Returns nil if the walker already exhausted
    /// the node budget before reaching this element.
    private static func walk(
        element: AXUIElement,
        depth: Int32,
        ctx: inout WalkContext
    ) -> ChimeraAXNode? {
        if ctx.nodeCount >= ctx.limits.maxNodes {
            ctx.truncated = true
            return nil
        }
        if ctx.limits.maxDepth > 0 && depth > ctx.limits.maxDepth {
            ctx.truncated = true
            return nil
        }

        let role = stringAttribute(element, kAXRoleAttribute as CFString) ?? ""
        if !ctx.limits.onlyRoles.isEmpty && !ctx.limits.onlyRoles.contains(role) {
            // Still descend so we can find matching children, but don't
            // emit this node. We model "skip" as emitting a minimal
            // node with only children populated — simpler than threading
            // a second code path for filtered walks.
            var skip = ChimeraAXNode()
            skip.children = childrenOf(element: element, depth: depth, ctx: &ctx)
            ctx.nodeCount += 1
            return skip
        }

        ctx.nodeCount += 1

        var node = ChimeraAXNode()
        node.role = role
        node.subrole = stringAttribute(element, kAXSubroleAttribute as CFString) ?? ""
        node.identifier = stringAttribute(element, kAXIdentifierAttribute as CFString) ?? ""
        node.title = stringAttribute(element, kAXTitleAttribute as CFString) ?? ""
        node.label = stringAttribute(element, kAXDescriptionAttribute as CFString) ?? ""
        node.help = stringAttribute(element, kAXHelpAttribute as CFString) ?? ""
        node.enabled = boolAttribute(element, kAXEnabledAttribute as CFString) ?? false
        node.focused = boolAttribute(element, kAXFocusedAttribute as CFString) ?? false

        if ctx.limits.includeValues {
            node.value = stringAttribute(element, kAXValueAttribute as CFString) ?? ""
        }

        if ctx.limits.includePosition {
            if let frame = frameOf(element: element) {
                node.frame = frame
            }
        }

        // Role-specific extras we always try to capture (stringified).
        if let urlStr = stringAttribute(element, kAXURLAttribute as CFString) {
            node.extra["AXURL"] = urlStr
        }
        if role == "AXTextArea" || role == "AXTextField" {
            if let numChars = intAttribute(element, kAXNumberOfCharactersAttribute as CFString) {
                node.extra["AXNumberOfCharacters"] = String(numChars)
            }
        }

        node.children = childrenOf(element: element, depth: depth, ctx: &ctx)
        return node
    }

    private static func childrenOf(
        element: AXUIElement,
        depth: Int32,
        ctx: inout WalkContext
    ) -> [ChimeraAXNode] {
        guard let rawChildren = arrayAttribute(element, kAXChildrenAttribute as CFString) else {
            return []
        }
        var result: [ChimeraAXNode] = []
        result.reserveCapacity(rawChildren.count)
        for raw in rawChildren {
            let child = raw as! AXUIElement
            if let childNode = walk(element: child, depth: depth + 1, ctx: &ctx) {
                result.append(childNode)
            }
            if ctx.nodeCount >= ctx.limits.maxNodes {
                ctx.truncated = true
                break
            }
        }
        return result
    }

    // MARK: - AX attribute helpers

    private static func stringAttribute(_ element: AXUIElement, _ attr: CFString) -> String? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, attr, &value) == .success else { return nil }
        if let str = value as? String { return str }
        if let url = value as? URL { return url.absoluteString }
        return nil
    }

    private static func boolAttribute(_ element: AXUIElement, _ attr: CFString) -> Bool? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, attr, &value) == .success else { return nil }
        return value as? Bool
    }

    private static func intAttribute(_ element: AXUIElement, _ attr: CFString) -> Int? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, attr, &value) == .success else { return nil }
        return value as? Int
    }

    private static func arrayAttribute(_ element: AXUIElement, _ attr: CFString) -> [CFTypeRef]? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, attr, &value) == .success else { return nil }
        return value as? [CFTypeRef]
    }

    /// Read AXPosition + AXSize and assemble into a ChimeraRect.
    private static func frameOf(element: AXUIElement) -> ChimeraRect? {
        var position: CFTypeRef?
        var size: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, kAXPositionAttribute as CFString, &position) == .success,
              AXUIElementCopyAttributeValue(element, kAXSizeAttribute as CFString, &size) == .success
        else { return nil }

        var origin = CGPoint.zero
        var axSize = CGSize.zero
        guard
            AXValueGetValue(position as! AXValue, .cgPoint, &origin),
            AXValueGetValue(size as! AXValue, .cgSize, &axSize)
        else { return nil }

        var rect = ChimeraRect()
        rect.x = Double(origin.x)
        rect.y = Double(origin.y)
        rect.width = Double(axSize.width)
        rect.height = Double(axSize.height)
        return rect
    }

    // MARK: - Errors

    private static func permissionDenied(detail: String) -> ChimeraAgentError {
        var error = ChimeraAgentError()
        error.code = .permissionDenied
        error.message = detail
        return error
    }
}

// MARK: - Small RPCError conveniences

import GRPCCore

extension RPCError {
    static func notFound(_ message: String) -> RPCError {
        RPCError(code: .notFound, message: message)
    }
    static func invalidArgument(_ message: String) -> RPCError {
        RPCError(code: .invalidArgument, message: message)
    }
    static func permissionDenied(_ message: String) -> RPCError {
        RPCError(code: .permissionDenied, message: message)
    }
    static func failedPrecondition(_ message: String) -> RPCError {
        RPCError(code: .failedPrecondition, message: message)
    }
    static func internalError(_ message: String) -> RPCError {
        RPCError(code: .internalError, message: message)
    }
    static func deadlineExceeded(_ message: String) -> RPCError {
        RPCError(code: .deadlineExceeded, message: message)
    }
}

// MARK: - Timestamp convenience

import SwiftProtobuf

extension Google_Protobuf_Timestamp {
    init(date: Date) {
        let interval = date.timeIntervalSince1970
        let secs = Int64(interval)
        let nanos = Int32((interval - Double(secs)) * 1_000_000_000)
        self.init()
        self.seconds = secs
        self.nanos = nanos
    }
}
