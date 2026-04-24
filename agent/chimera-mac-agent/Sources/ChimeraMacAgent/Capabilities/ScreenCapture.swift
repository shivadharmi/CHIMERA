// ScreenCapture.swift — Phase 3 work item 4.
//
// Captures the desktop / a window / the frontmost window of an app
// bundle, encodes as PNG or JPEG, writes to a tmp file, returns path
// + dimensions + size + sha256.
//
// Implementation uses ScreenCaptureKit because CGWindowListCreateImage
// was obsoleted on macOS 15. SCK's first call (per process) prompts
// for the Screen Recording TCC permission; subsequent calls are
// silent. SCShareableContent.current throws when permission is denied,
// which we surface as PERMISSION_DENIED with a pointer to System
// Settings.

import AppKit
import CoreGraphics
import CryptoKit
import Foundation
import GRPCCore
import ImageIO
import ScreenCaptureKit
import UniformTypeIdentifiers

enum ScreenCapture {
    static func capture(request: ChimeraCaptureScreenRequest) async throws -> ChimeraCaptureScreenResponse {
        let cgImage = try await resolveImage(request: request)
        let format = request.outputFormat == .jpeg ? ImageFormat.jpeg : .png
        let tmp = try writeImage(
            cgImage,
            format: format,
            jpegQuality: request.jpegQuality > 0 ? Int(request.jpegQuality) : 85
        )

        var response = ChimeraCaptureScreenResponse()
        response.path = tmp.path
        response.widthPx = Int32(cgImage.width)
        response.heightPx = Int32(cgImage.height)
        response.capturedAt = .init(date: .now)
        let data = try Data(contentsOf: tmp)
        response.sizeBytes = Int64(data.count)
        response.sha256 = Self.sha256(of: data)
        return response
    }

    // MARK: - Resolution

    private enum ImageFormat {
        case png
        case jpeg
    }

    private static func resolveImage(request: ChimeraCaptureScreenRequest) async throws -> CGImage {
        let content: SCShareableContent
        do {
            content = try await SCShareableContent.current
        } catch {
            throw RPCError.permissionDenied(
                "Screen Recording permission not granted or ScreenCaptureKit error: \(error). "
                + "Enable System Settings → Privacy & Security → Screen Recording → chimera-mac-agent."
            )
        }

        switch request.scope {
        case .allDisplays:
            guard let display = content.displays.first else {
                throw RPCError.notFound("No active display.")
            }
            return try await captureDisplay(display, configuring: request)

        case .windowID(let wid):
            guard let window = content.windows.first(where: { $0.windowID == wid }) else {
                throw RPCError.notFound("No on-screen window with id=\(wid).")
            }
            return try await captureWindow(window, configuring: request)

        case .bundleID(let bundle):
            let apps = NSRunningApplication.runningApplications(withBundleIdentifier: bundle)
            guard let app = apps.first else {
                throw RPCError.notFound("No running app with bundle_id=\(bundle).")
            }
            let pid = app.processIdentifier
            let window = content.windows.first { $0.owningApplication?.processID == pid }
            guard let window else {
                throw RPCError.notFound("App \(bundle) has no on-screen window to capture.")
            }
            return try await captureWindow(window, configuring: request)

        case .none:
            throw RPCError.invalidArgument("CaptureScreenRequest.scope must be set.")
        }
    }

    private static func captureDisplay(
        _ display: SCDisplay,
        configuring request: ChimeraCaptureScreenRequest
    ) async throws -> CGImage {
        let filter = SCContentFilter(display: display, excludingWindows: [])
        let config = SCStreamConfiguration()
        config.width = display.width
        config.height = display.height
        config.showsCursor = false
        return try await SCScreenshotManager.captureImage(
            contentFilter: filter,
            configuration: config
        )
    }

    private static func captureWindow(
        _ window: SCWindow,
        configuring request: ChimeraCaptureScreenRequest
    ) async throws -> CGImage {
        let filter = SCContentFilter(desktopIndependentWindow: window)
        let config = SCStreamConfiguration()
        config.width = Int(window.frame.width)
        config.height = Int(window.frame.height)
        config.showsCursor = false
        return try await SCScreenshotManager.captureImage(
            contentFilter: filter,
            configuration: config
        )
    }

    // MARK: - Encoding

    private static func writeImage(
        _ cgImage: CGImage,
        format: ImageFormat,
        jpegQuality: Int
    ) throws -> URL {
        let uti: CFString
        let ext: String
        switch format {
        case .png:
            uti = UTType.png.identifier as CFString
            ext = "png"
        case .jpeg:
            uti = UTType.jpeg.identifier as CFString
            ext = "jpg"
        }
        let tmp = FileManager.default.temporaryDirectory
            .appendingPathComponent("chimera-screen-\(UUID().uuidString).\(ext)")
        guard let destination = CGImageDestinationCreateWithURL(tmp as CFURL, uti, 1, nil) else {
            throw RPCError.internalError("Could not create image destination for \(ext).")
        }
        var properties: [CFString: Any] = [:]
        if format == .jpeg {
            let clamped = max(1, min(jpegQuality, 100))
            properties[kCGImageDestinationLossyCompressionQuality] = Double(clamped) / 100.0
        }
        CGImageDestinationAddImage(destination, cgImage, properties as CFDictionary)
        guard CGImageDestinationFinalize(destination) else {
            throw RPCError.internalError("CGImageDestinationFinalize failed.")
        }
        return tmp
    }

    private static func sha256(of data: Data) -> String {
        let digest = SHA256.hash(data: data)
        return digest.map { String(format: "%02x", $0) }.joined()
    }
}
