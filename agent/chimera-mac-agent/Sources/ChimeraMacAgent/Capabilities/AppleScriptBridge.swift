// AppleScriptBridge.swift — Phase 3 work item 5.
//
// Runs `osascript` out-of-process so a script crash or timeout
// can't take the agent down. Supports AppleScript and JXA
// (JavaScript for Automation) via the -l flag.
//
// Timeout is enforced by terminating the child process on a
// dispatched deadline; we use Process.terminate() first, then fall
// back to SIGKILL if it ignores SIGTERM for 500ms.

@preconcurrency import Foundation
import GRPCCore
import SwiftProtobuf

enum AppleScriptBridge {
    /// Default timeout when the caller omits one.
    private static let defaultTimeout: TimeInterval = 10

    static func run(request: ChimeraAppleScriptRequest) async throws -> ChimeraAppleScriptResponse {
        if request.source.isEmpty {
            throw RPCError.invalidArgument("AppleScriptRequest.source is empty.")
        }
        let timeout = request.hasTimeout
            ? TimeInterval(request.timeout.seconds) + TimeInterval(request.timeout.nanos) / 1e9
            : defaultTimeout

        let language: String
        switch request.language {
        case .javascript: language = "JavaScript"
        default:          language = "AppleScript"
        }

        let start = Date()
        let outcome = try await executeScript(
            source: request.source,
            language: language,
            timeout: timeout
        )
        let elapsed = Date().timeIntervalSince(start)

        var response = ChimeraAppleScriptResponse()
        response.exitCode = outcome.exitCode
        response.stdout = outcome.stdout
        response.stderr = outcome.stderr
        response.timedOut = outcome.timedOut
        var duration = Google_Protobuf_Duration()
        duration.seconds = Int64(elapsed)
        duration.nanos = Int32((elapsed - Double(Int64(elapsed))) * 1e9)
        response.duration = duration
        return response
    }

    // MARK: - Process runner

    private struct ExecutionOutcome {
        let exitCode: Int32
        let stdout: String
        let stderr: String
        let timedOut: Bool
    }

    /// Spawns `/usr/bin/osascript -l <language>`, writes the source
    /// to stdin, awaits completion under the given timeout. Returns
    /// captured streams + a timed_out flag.
    private static func executeScript(
        source: String,
        language: String,
        timeout: TimeInterval
    ) async throws -> ExecutionOutcome {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        process.arguments = ["-l", language, "-"]

        let inputPipe = Pipe()
        let outputPipe = Pipe()
        let errorPipe = Pipe()
        process.standardInput = inputPipe
        process.standardOutput = outputPipe
        process.standardError = errorPipe

        do {
            try process.run()
        } catch {
            throw RPCError.internalError("Failed to start osascript: \(error)")
        }

        // Write source then close stdin so osascript reads EOF.
        if let data = source.data(using: .utf8) {
            inputPipe.fileHandleForWriting.write(data)
        }
        try? inputPipe.fileHandleForWriting.close()

        // Race the process against a timeout task.
        let timedOut = await withCheckedContinuation { continuation in
            let timeoutWorkItem = DispatchWorkItem {
                if process.isRunning {
                    process.terminate()
                    // Give SIGTERM 500ms before escalating.
                    DispatchQueue.global().asyncAfter(deadline: .now() + 0.5) {
                        if process.isRunning {
                            kill(process.processIdentifier, SIGKILL)
                        }
                    }
                    continuation.resume(returning: true)
                } else {
                    continuation.resume(returning: false)
                }
            }
            DispatchQueue.global().asyncAfter(
                deadline: .now() + timeout,
                execute: timeoutWorkItem
            )
            process.terminationHandler = { _ in
                timeoutWorkItem.cancel()
                continuation.resume(returning: false)
            }
        }

        // Drain remaining bytes from both pipes.
        let stdoutData = try outputPipe.fileHandleForReading.readToEnd() ?? Data()
        let stderrData = try errorPipe.fileHandleForReading.readToEnd() ?? Data()
        let stdout = String(data: stdoutData, encoding: .utf8) ?? ""
        let stderr = String(data: stderrData, encoding: .utf8) ?? ""

        return ExecutionOutcome(
            exitCode: process.terminationStatus,
            stdout: stdout,
            stderr: stderr,
            timedOut: timedOut
        )
    }
}
