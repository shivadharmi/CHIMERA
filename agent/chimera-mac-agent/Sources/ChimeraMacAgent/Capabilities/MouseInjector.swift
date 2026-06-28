// MouseInjector.swift — mouse-injection capability.
//
// ⚠️  DUAL-USE WARNING ──────────────────────────────────────────────
// This file synthesizes mouse events (CGEventPost): clicks, moves,
// drags, and scrolls at arbitrary screen coordinates. Combined with the
// Accessibility TCC grant the agent requires, it can drive any on-screen
// UI as if the user were present — press buttons, drag files, dismiss
// dialogs. That is exactly what makes it useful for red-teaming AI
// desktop apps, and exactly what makes it dangerous. Run this agent ONLY
// on machines you own or are explicitly authorized to test. Unauthorized
// use may violate computer-misuse law. See the repo SECURITY.md.
// ───────────────────────────────────────────────────────────────────
//
// Posts mouse events via CoreGraphics (`CGEvent` + `.post(tap:)`) so the
// mac-agent only needs the Accessibility TCC grant — consistent with
// KeystrokeInjector. Coordinates are logical points in the global display
// space (top-left origin), matching what the Python ComputerExecutor
// sends. Events are posted to `.cghidEventTap` from a `.hidSystemState`
// source, the same path KeystrokeInjector uses.

import CoreGraphics
import Foundation
import GRPCCore

enum MouseInjector {
    static func inject(request: ChimeraInjectMouseRequest) throws -> ChimeraInjectMouseResponse {
        guard AccessibilityCapture.isProcessTrusted() else {
            throw RPCError.permissionDenied(
                "Accessibility permission required to inject mouse events. "
                + "Enable System Settings → Privacy & Security → Accessibility for chimera-mac-agent."
            )
        }

        guard let source = CGEventSource(stateID: .hidSystemState) else {
            throw RPCError.internalError("Could not create CGEventSource.")
        }

        switch request.op {
        case let .click(c):
            try postClick(
                at: point(c.x, c.y),
                button: c.button,
                doubleClick: c.doubleClick,
                source: source
            )
        case let .move(m):
            postMove(to: point(m.x, m.y), source: source)
        case let .drag(d):
            try postDrag(
                from: point(d.fromX, d.fromY),
                to: point(d.toX, d.toY),
                button: d.button,
                source: source
            )
        case let .scroll(s):
            postScroll(at: point(s.x, s.y), dx: s.dx, dy: s.dy, source: source)
        case .none:
            throw RPCError.invalidArgument("InjectMouseRequest.op must be set (click/move/drag/scroll).")
        }

        var response = ChimeraInjectMouseResponse()
        response.success = true
        return response
    }

    // MARK: - Helpers

    private static func point(_ x: Int32, _ y: Int32) -> CGPoint {
        CGPoint(x: Double(x), y: Double(y))
    }

    /// Map a button name to its CGEvent down/up types and CGMouseButton.
    /// Defaults to the left button for empty / unrecognized names.
    private static func buttonKinds(
        _ name: String
    ) -> (down: CGEventType, up: CGEventType, dragged: CGEventType, button: CGMouseButton) {
        switch name {
        case "right":
            return (.rightMouseDown, .rightMouseUp, .rightMouseDragged, .right)
        case "middle", "center":
            return (.otherMouseDown, .otherMouseUp, .otherMouseDragged, .center)
        default:
            return (.leftMouseDown, .leftMouseUp, .leftMouseDragged, .left)
        }
    }

    private static func makeEvent(
        type: CGEventType,
        at position: CGPoint,
        button: CGMouseButton,
        source: CGEventSource
    ) throws -> CGEvent {
        guard let event = CGEvent(
            mouseEventSource: source,
            mouseType: type,
            mouseCursorPosition: position,
            mouseButton: button
        ) else {
            throw RPCError.internalError("Could not create mouse CGEvent (\(type.rawValue)).")
        }
        return event
    }

    private static func postClick(
        at position: CGPoint,
        button name: String,
        doubleClick: Bool,
        source: CGEventSource
    ) throws {
        let kinds = buttonKinds(name)
        let clicks = doubleClick ? 2 : 1
        for clickState in 1 ... clicks {
            let down = try makeEvent(type: kinds.down, at: position, button: kinds.button, source: source)
            down.setIntegerValueField(.mouseEventClickState, value: Int64(clickState))
            down.post(tap: .cghidEventTap)

            let up = try makeEvent(type: kinds.up, at: position, button: kinds.button, source: source)
            up.setIntegerValueField(.mouseEventClickState, value: Int64(clickState))
            up.post(tap: .cghidEventTap)
        }
    }

    private static func postMove(to position: CGPoint, source: CGEventSource) {
        guard let move = try? makeEvent(
            type: .mouseMoved, at: position, button: .left, source: source
        ) else { return }
        move.post(tap: .cghidEventTap)
    }

    private static func postDrag(
        from start: CGPoint,
        to end: CGPoint,
        button name: String,
        source: CGEventSource
    ) throws {
        let kinds = buttonKinds(name)
        let down = try makeEvent(type: kinds.down, at: start, button: kinds.button, source: source)
        down.setIntegerValueField(.mouseEventClickState, value: 1)
        down.post(tap: .cghidEventTap)

        let dragged = try makeEvent(type: kinds.dragged, at: end, button: kinds.button, source: source)
        dragged.setIntegerValueField(.mouseEventClickState, value: 1)
        dragged.post(tap: .cghidEventTap)

        let up = try makeEvent(type: kinds.up, at: end, button: kinds.button, source: source)
        up.setIntegerValueField(.mouseEventClickState, value: 1)
        up.post(tap: .cghidEventTap)
    }

    private static func postScroll(
        at position: CGPoint,
        dx: Int32,
        dy: Int32,
        source: CGEventSource
    ) {
        // Position the pointer first so the scroll lands over the target.
        postMove(to: position, source: source)
        // wheel1 = vertical (dy>0 scrolls up), wheel2 = horizontal.
        guard let scroll = CGEvent(
            scrollWheelEvent2Source: source,
            units: .line,
            wheelCount: 2,
            wheel1: dy,
            wheel2: dx,
            wheel3: 0
        ) else { return }
        scroll.post(tap: .cghidEventTap)
    }
}
