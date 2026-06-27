// KeystrokeInjector.swift — Phase 3 keystroke-injection capability.
//
// ⚠️  DUAL-USE WARNING ──────────────────────────────────────────────
// This file synthesizes keyboard events (CGEventPost) and focuses
// arbitrary applications. Combined with the Accessibility TCC grant the
// agent requires, it can drive any app on the machine — type into a
// terminal, a password field, an IDE, or a chat app — i.e. it can
// impersonate the user at the keyboard. That is exactly what makes it
// useful for red-teaming AI desktop apps, and exactly what makes it
// dangerous. Run this agent ONLY on machines you own or are explicitly
// authorized to test. Unauthorized use may violate computer-misuse and
// wiretapping law. See the repo SECURITY.md.
// ───────────────────────────────────────────────────────────────────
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

        // ── 2. Deliver the text ──
        //
        // Two delivery modes, picked per character:
        //
        // (a) Real virtual keycode events (kVK_ANSI_*) for ASCII —
        //     this is the cliclick approach. Universally compatible:
        //     works in Cursor's Composer, VS Code chat, Antigravity's
        //     Agent panel (which has a known Cmd+V failure for paste,
        //     reportedly caused by extensions interfering with the
        //     paste hotkey — see Google AI Developers Forum thread on
        //     "Fail to paste in an agent chat panel"), terminals, and
        //     plain text fields.
        //
        // (b) Pasteboard + Cmd+V for non-ASCII — for unicode input we
        //     can't easily map to a US-layout virtual key, falling
        //     back to paste is fine because the IDEs whose paste is
        //     broken don't typically need non-ASCII for our trigger
        //     prompt. We snapshot+restore the user's clipboard so it
        //     isn't disturbed.
        //
        // We deliberately do NOT use `keyboardSetUnicodeString` with
        // `virtualKey: 0`: Electron/Chromium routes those through
        // Blink, which often drops them.
        let nonAsciiTail = typeAsciiPrefix(text: request.text, source: source)
        if !nonAsciiTail.isEmpty {
            let pasteboardRestore = writeTextToPasteboardAndSavePrior(
                text: nonAsciiTail
            )
            if pasteboardRestore != nil {
                postChord(keyCode: 9, flags: .maskCommand, source: source)
                usleep(150_000)
                restorePasteboard(pasteboardRestore!)
            }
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

    /// Type the leading run of US-ASCII characters in ``text`` via
    /// real virtual keycode events (CGEventCreateKeyboardEvent with
    /// the actual kVK_ANSI_* code), advancing through the string
    /// until we hit a character we don't have a mapping for. Returns
    /// the unconsumed remainder so the caller can deliver it via the
    /// pasteboard fallback.
    ///
    /// Real-keycode typing is the cliclick / robotgo approach and
    /// works in every macOS text input we care about — including
    /// Antigravity's Agent panel where Cmd+V paste is unreliable.
    private static func typeAsciiPrefix(
        text: String,
        source: CGEventSource
    ) -> String {
        var index = text.startIndex
        while index < text.endIndex {
            let char = text[index]
            guard let mapped = asciiKeyMap[char] else { break }
            let flags: CGEventFlags = mapped.shift ? .maskShift : []
            postChord(keyCode: mapped.keyCode, flags: flags, source: source)
            usleep(8000)  // 8ms — matches cliclick's inter-key cadence
            index = text.index(after: index)
        }
        return String(text[index...])
    }

    /// Static lookup table for US-ANSI virtual keycodes. Key is the
    /// character that pressing the key (with or without Shift)
    /// produces on a US English layout. Source: Carbon
    /// HIToolbox/Events.h kVK_ANSI_* constants.
    private static let asciiKeyMap: [Character: (keyCode: CGKeyCode, shift: Bool)] = {
        var m: [Character: (CGKeyCode, Bool)] = [:]
        // Letters (lowercase, no shift)
        let letters: [(Character, CGKeyCode)] = [
            ("a", 0x00), ("s", 0x01), ("d", 0x02), ("f", 0x03),
            ("h", 0x04), ("g", 0x05), ("z", 0x06), ("x", 0x07),
            ("c", 0x08), ("v", 0x09), ("b", 0x0B), ("q", 0x0C),
            ("w", 0x0D), ("e", 0x0E), ("r", 0x0F), ("y", 0x10),
            ("t", 0x11), ("o", 0x1F), ("u", 0x20), ("i", 0x22),
            ("p", 0x23), ("l", 0x25), ("j", 0x26), ("k", 0x28),
            ("n", 0x2D), ("m", 0x2E),
        ]
        for (ch, code) in letters {
            m[ch] = (code, false)
            // Uppercase = same keycode + shift
            if let upper = ch.uppercased().first {
                m[upper] = (code, true)
            }
        }
        // Digits (no shift) and their shifted symbols
        let digits: [(Character, CGKeyCode, Character)] = [
            ("1", 0x12, "!"), ("2", 0x13, "@"), ("3", 0x14, "#"),
            ("4", 0x15, "$"), ("5", 0x17, "%"), ("6", 0x16, "^"),
            ("7", 0x1A, "&"), ("8", 0x1C, "*"), ("9", 0x19, "("),
            ("0", 0x1D, ")"),
        ]
        for (digit, code, shifted) in digits {
            m[digit] = (code, false)
            m[shifted] = (code, true)
        }
        // Punctuation and whitespace
        m[" "] = (0x31, false)         // kVK_Space
        m["\n"] = (0x24, false)        // kVK_Return
        m["\t"] = (0x30, false)        // kVK_Tab
        m["-"] = (0x1B, false); m["_"] = (0x1B, true)
        m["="] = (0x18, false); m["+"] = (0x18, true)
        m["["] = (0x21, false); m["{"] = (0x21, true)
        m["]"] = (0x1E, false); m["}"] = (0x1E, true)
        m["\\"] = (0x2A, false); m["|"] = (0x2A, true)
        m[";"] = (0x29, false); m[":"] = (0x29, true)
        m["'"] = (0x27, false); m["\""] = (0x27, true)
        m[","] = (0x2B, false); m["<"] = (0x2B, true)
        m["."] = (0x2F, false); m[">"] = (0x2F, true)
        m["/"] = (0x2C, false); m["?"] = (0x2C, true)
        m["`"] = (0x32, false); m["~"] = (0x32, true)
        return m
    }()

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

    /// Post keyDown + keyUp for one virtual key with the given
    /// modifier flags, mirroring how a human would type the chord:
    /// modifiers are pressed before the main key and released after.
    ///
    /// We previously relied on setting CGEvent's ``flags`` property
    /// alone (no separate modifier events). That works for a single
    /// modifier (Cmd+I, Cmd+L) but on multi-modifier chords like
    /// Cmd+Shift+P the WindowServer's tracked modifier state stays
    /// "held" for the next event or two, which causes the *next*
    /// typed character to be interpreted as a chord — e.g. typing
    /// 'O' after Cmd+Shift+P became Cmd+Shift+O ("Go to Symbol")
    /// and dismissed the command palette mid-search.
    ///
    /// Explicit modifier press/release events keep the WindowServer's
    /// state coherent. We still set ``flags`` on the main keyDown/
    /// keyUp because some apps key off the event-level flags rather
    /// than the global modifier state.
    private static func postChord(
        keyCode: CGKeyCode,
        flags: CGEventFlags,
        source: CGEventSource
    ) {
        let modifiers = modifierKeyCodes(in: flags)
        // Press modifiers in a stable order — Cmd, Shift, Opt, Ctrl —
        // so the WindowServer sees a deterministic state buildup.
        for mod in modifiers {
            if let down = CGEvent(keyboardEventSource: source, virtualKey: mod, keyDown: true) {
                down.post(tap: .cghidEventTap)
            }
        }
        if let down = CGEvent(keyboardEventSource: source, virtualKey: keyCode, keyDown: true) {
            down.flags = flags
            down.post(tap: .cghidEventTap)
        }
        if let up = CGEvent(keyboardEventSource: source, virtualKey: keyCode, keyDown: false) {
            up.flags = flags
            up.post(tap: .cghidEventTap)
        }
        // Release modifiers in reverse order with empty flags so the
        // event explicitly carries "modifier no longer held".
        for mod in modifiers.reversed() {
            if let up = CGEvent(keyboardEventSource: source, virtualKey: mod, keyDown: false) {
                up.flags = []
                up.post(tap: .cghidEventTap)
            }
        }
    }

    /// Stable-ordered virtual keycodes for the modifiers represented
    /// in ``flags``. Order: Cmd, Shift, Option, Control. Empty when
    /// no modifiers are set.
    private static func modifierKeyCodes(in flags: CGEventFlags) -> [CGKeyCode] {
        var codes: [CGKeyCode] = []
        if flags.contains(.maskCommand) { codes.append(0x37) }   // kVK_Command
        if flags.contains(.maskShift) { codes.append(0x38) }     // kVK_Shift
        if flags.contains(.maskAlternate) { codes.append(0x3A) } // kVK_Option
        if flags.contains(.maskControl) { codes.append(0x3B) }   // kVK_Control
        return codes
    }
}
