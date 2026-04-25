// KeystrokeInjector.swift — Phase 3 keystroke-injection capability.
//
// Posts keyboard events via CoreGraphics (`CGEventPost`) so the mac-
// agent only needs the Accessibility TCC grant — no per-target
// Automation prompts, unlike AppleScript `System Events to keystroke`.
//
// Supports, in a single RPC:
//   1. (optional) a one-shot modifier chord to focus a target panel
//      (e.g. Cmd+I to open Cursor's Composer).
//   2. typing a Unicode text string character-by-character.
//   3. (optional) pressing Return to submit, with an optional Command
//      modifier held (Cmd+Return = Cursor Composer submit).
//
// Focus layer: bringing another app (e.g. Cursor) to the front on
// macOS 14+ is harder than it looks. `NSRunningApplication.activate`
// with `.activateAllWindows` is broken (rdar FB11974786 / forum
// thread 724143) since macOS 10.15 and returns `false` on Sonoma/
// Sequoia/Tahoe. `.activateIgnoringOtherApps` is formally deprecated
// in Sonoma. Carbon's `SetFrontProcessWithOptions` still works at
// runtime but is marked unavailable in Swift. So we use three
// public calls layered together:
//   1. `app.activate()` with NO options — the only public call that
//      does not trip the broken `.activateAllWindows` /
//      deprecated `.activateIgnoringOtherApps` flags.
//   2. Accessibility `kAXFrontmostAttribute = true` on the app
//      element — the documented AX path for raising another app
//      from a process that already has the Accessibility TCC grant.
//      Window managers (Rectangle, AeroSpace) use this on Sonoma+.
//   3. Accessibility `kAXRaiseAction` on the app's focused window —
//      belt-and-suspenders so even if app-level activation only
//      half-worked, the specific window lifts.
// We try all three in sequence and then sleep for WindowServer
// to apply focus before posting keystrokes.

import AppKit
import ApplicationServices  // AXUIElement for window raise + frontmost
import CoreGraphics
import Foundation
import GRPCCore

enum KeystrokeInjector {
    static func inject(request: ChimeraInjectKeystrokesRequest) throws -> ChimeraInjectKeystrokesResponse {
        guard AccessibilityCapture.isProcessTrusted() else {
            throw RPCError.permissionDenied(
                "Accessibility permission required to inject keystrokes. "
                + "Enable System Settings → Privacy & Security → Accessibility for chimera-mac-agent."
            )
        }

        guard let source = CGEventSource(stateID: .hidSystemState) else {
            throw RPCError.internalError("Could not create CGEventSource.")
        }

        // ── 0. Optional: foreground a specific app so keystrokes
        // actually land on it. See top-of-file comment for why this
        // is layered — one public call, one Carbon fallback, one AX
        // raise — instead of just calling `activate(options:)`.
        if !request.focusBundleID.isEmpty {
            bringToFront(bundleID: request.focusBundleID)
            // 500ms: WindowServer needs time to make the newly-
            // activated app's key window the frontmost responder.
            // 300ms was empirically too short for Cursor cold-start,
            // which caused the chord keystroke to land on Terminal.
            usleep(500_000)
        }

        // ── 1. Optional open-chord to focus the target panel ──
        if request.openChordKeyCode > 0 {
            let keyCode = CGKeyCode(request.openChordKeyCode)
            let flags = flagsFor(mask: request.openChordModifiers)
            postChord(keyCode: keyCode, flags: flags, source: source)

            let delay = request.postChordDelaySeconds > 0
                ? request.postChordDelaySeconds
                : 1.0
            usleep(UInt32(delay * 1_000_000))
        }

        // ── 2. Deliver the text via NSPasteboard + Cmd+V ──
        //
        // We deliberately do NOT type per-character via
        // `keyboardSetUnicodeString` with `virtualKey: 0`: Electron/
        // Chromium-based apps (Cursor, VS Code, Antigravity, Slack)
        // route renderer keyboard events through Blink, which keys
        // off the real virtual keycode and frequently drops events
        // whose virtualKey is 0 — even though the Quartz event tap
        // accepts them. The symptom is exactly what the user saw:
        // Cmd+I (real keycode 34) lands and opens Composer, but the
        // following unicode-only events disappear.
        //
        // Pasting via NSPasteboard + Cmd+V (real keycode 9) sidesteps
        // the issue entirely and is what tools like raycast / popclip
        // use for arbitrary text into Electron apps. We snapshot the
        // current pasteboard, write our text, send Cmd+V, wait briefly
        // for the paste to apply, then restore the original contents
        // so the user's clipboard is undisturbed.
        let pasteboardRestore = writeTextToPasteboardAndSavePrior(
            text: request.text
        )
        if pasteboardRestore != nil {
            // Cmd+V — kVK_ANSI_V = 9.
            postChord(keyCode: 9, flags: .maskCommand, source: source)
            // Give the receiving app a beat to read the pasteboard
            // before we restore the prior contents.
            usleep(150_000)
            restorePasteboard(pasteboardRestore!)
        }

        // ── 3. Optional Return / Cmd+Return to submit ──
        if request.submit {
            let returnKey: CGKeyCode = 36  // kVK_Return
            let flags: CGEventFlags = request.submitWithCommand ? .maskCommand : []
            postChord(keyCode: returnKey, flags: flags, source: source)
        }

        var response = ChimeraInjectKeystrokesResponse()
        response.success = true
        return response
    }

    // MARK: - Helpers

    /// Bring the app with ``bundleID`` to the foreground so synthesized
    /// keystrokes land on it rather than whatever was frontmost (often
    /// the terminal running the automation script).
    ///
    /// Three public mechanisms, applied in sequence:
    ///
    /// 1. ``NSRunningApplication.activate()`` — the only public call
    ///    that does not trip the broken ``.activateAllWindows`` or
    ///    deprecated ``.activateIgnoringOtherApps`` flags. Sometimes
    ///    sufficient on its own; on Sonoma+ often no-ops silently.
    /// 2. ``AXUIElement`` + ``kAXFrontmostAttribute = true`` on the
    ///    application element — documented AX path for raising
    ///    another app from a process that already holds the
    ///    Accessibility TCC grant. Shipping tools (Rectangle,
    ///    AeroSpace, Swindler) rely on this on Sonoma+.
    /// 3. ``AXUIElement`` + ``kAXRaiseAction`` on the focused window
    ///    — guarantees the specific window lifts even if app-level
    ///    activation only half-worked.
    ///
    /// All three are cheap and idempotent; running them in sequence
    /// costs <50ms and dramatically improves reliability.
    @discardableResult
    private static func bringToFront(bundleID: String) -> Bool {
        let apps = NSRunningApplication.runningApplications(
            withBundleIdentifier: bundleID
        )
        guard let app = apps.first else { return false }

        // Attempt 1: public API, no options — bare activate() avoids
        // the broken/deprecated ActivationOptions flags entirely.
        _ = app.activate()

        // Attempt 2: AX-level "make this app frontmost". Uses the
        // same TCC grant we already require for keystroke injection,
        // so no extra prompt. This is the workaround Apple's own
        // sample code (WWDC22 Accessibility session) points to.
        setAppFrontmost(pid: app.processIdentifier)

        // Attempt 3: explicitly raise the app's focused window in
        // case .activate() brought the process forward but didn't
        // pick the right window.
        raiseFocusedWindow(pid: app.processIdentifier)

        return true
    }

    /// Write ``text`` to the general pasteboard and return the prior
    /// contents (snapshotted as type→Data pairs) so the caller can
    /// restore them after the paste. Returns nil for empty text — the
    /// caller skips the Cmd+V if so.
    ///
    /// We snapshot every advertised type (string, RTF, image, etc.)
    /// so a power-user clipboard with multiple representations comes
    /// back intact. If a complex `NSPasteboardItem` carries data we
    /// can't read here, the user loses it; in practice that is rare
    /// for typical clipboard contents.
    private static func writeTextToPasteboardAndSavePrior(
        text: String
    ) -> [(NSPasteboard.PasteboardType, Data)]? {
        if text.isEmpty { return nil }
        let pb = NSPasteboard.general
        var saved: [(NSPasteboard.PasteboardType, Data)] = []
        if let types = pb.types {
            for type in types {
                if let data = pb.data(forType: type) {
                    saved.append((type, data))
                }
            }
        }
        pb.clearContents()
        pb.setString(text, forType: .string)
        return saved
    }

    /// Restore the pasteboard to whatever ``writeTextToPasteboardAndSavePrior``
    /// captured before we wrote our payload.
    private static func restorePasteboard(
        _ saved: [(NSPasteboard.PasteboardType, Data)]
    ) {
        let pb = NSPasteboard.general
        pb.clearContents()
        for (type, data) in saved {
            pb.setData(data, forType: type)
        }
    }

    /// Set ``kAXFrontmostAttribute = true`` on the AX application
    /// element for ``pid``. No-op on failure.
    private static func setAppFrontmost(pid: pid_t) {
        let axApp = AXUIElementCreateApplication(pid)
        let trueRef = kCFBooleanTrue as CFTypeRef
        _ = AXUIElementSetAttributeValue(
            axApp, kAXFrontmostAttribute as CFString, trueRef
        )
    }

    /// AX-raise the currently focused window of ``pid``. Best-effort —
    /// silently no-ops if the app exposes no focused window, or if
    /// AX is unavailable.
    private static func raiseFocusedWindow(pid: pid_t) {
        let axApp = AXUIElementCreateApplication(pid)
        var focused: CFTypeRef?
        let status = AXUIElementCopyAttributeValue(
            axApp, kAXFocusedWindowAttribute as CFString, &focused
        )
        guard status == .success, let rawWindow = focused else { return }
        // CFGetTypeID check because CFTypeRef is an opaque alias.
        if CFGetTypeID(rawWindow) == AXUIElementGetTypeID() {
            // Force a cast through CFTypeRef — AXUIElement is a CF
            // type, so this is safe when the typeID check passes.
            let window = rawWindow as! AXUIElement
            _ = AXUIElementPerformAction(window, kAXRaiseAction as CFString)
        }
    }

    /// Our modifier-mask wire encoding (see InjectKeystrokesRequest in
    /// mac_agent.proto) → CGEventFlags.
    private static func flagsFor(mask: UInt32) -> CGEventFlags {
        var flags: CGEventFlags = []
        if mask & 0x1 != 0 { flags.insert(.maskCommand) }
        if mask & 0x2 != 0 { flags.insert(.maskShift) }
        if mask & 0x4 != 0 { flags.insert(.maskControl) }
        if mask & 0x8 != 0 { flags.insert(.maskAlternate) }
        return flags
    }

    /// Post keyDown + keyUp for one virtual key with the given flags.
    /// We don't send separate modifier-down/up events because
    /// CGEvent's `flags` property is how the system learns the chord;
    /// emitting modifier keys as their own events in addition can
    /// confuse fast-repeat apps (seen on Cursor 0.42).
    private static func postChord(
        keyCode: CGKeyCode,
        flags: CGEventFlags,
        source: CGEventSource
    ) {
        if let down = CGEvent(keyboardEventSource: source, virtualKey: keyCode, keyDown: true) {
            down.flags = flags
            down.post(tap: .cghidEventTap)
        }
        if let up = CGEvent(keyboardEventSource: source, virtualKey: keyCode, keyDown: false) {
            up.flags = flags
            up.post(tap: .cghidEventTap)
        }
    }
}
