// FSEventsWatcher.swift — Phase 3 work item 6.
//
// Server-streaming filesystem watcher backed by FSEvents. We bridge
// the C callback into an AsyncStream so the handler loop is purely
// async/await and the RPC writer just forwards messages.
//
// FSEventStreamRef is an OpaquePointer (C type) and the retained
// CallbackBox holds a continuation. Neither is automatically Sendable
// but we only call FSEvents APIs from the dispatch queue we own and
// the continuation is documented as Sendable-safe, so we wrap them
// in @unchecked Sendable boxes with the safety contract documented
// at the type.

import CoreServices
import Foundation
import GRPCCore

enum FSEventsWatcher {
    /// Run a watch request, writing events into `writer` until the
    /// client cancels or the optional max_duration elapses.
    static func watch(
        request: ChimeraFSWatchRequest,
        writer: GRPCCore.RPCWriter<ChimeraFSEvent>
    ) async throws {
        if request.paths.isEmpty {
            throw RPCError.invalidArgument("FSWatchRequest.paths must contain at least one path.")
        }

        // Emit the synthetic seed events before arming the real stream
        // so the client sees the watcher is live before any change.
        if request.emitSeed {
            for path in request.paths {
                var event = ChimeraFSEvent()
                event.timestamp = .init(date: .now)
                event.path = path
                event.eventID = 0
                event.seeded = true
                try await writer.write(event)
            }
        }

        let latency = request.hasCoalesceLatency
            ? Double(request.coalesceLatency.seconds)
                + Double(request.coalesceLatency.nanos) / 1e9
            : 0.1

        let (stream, continuation) = AsyncStream<ChimeraFSEvent>.makeStream(
            bufferingPolicy: .bufferingNewest(1024)
        )

        let box = CallbackBox(continuation: continuation)
        let unmanaged = Unmanaged.passRetained(box)
        var context = FSEventStreamContext(
            version: 0,
            info: unmanaged.toOpaque(),
            retain: nil,
            release: nil,
            copyDescription: nil
        )

        let rawStream = FSEventStreamCreate(
            kCFAllocatorDefault,
            fsCallback,
            &context,
            request.paths as CFArray,
            FSEventStreamEventId(kFSEventStreamEventIdSinceNow),
            latency,
            UInt32(
                kFSEventStreamCreateFlagFileEvents
                | kFSEventStreamCreateFlagNoDefer
                | kFSEventStreamCreateFlagUseCFTypes
            )
        )

        guard let rawStream else {
            unmanaged.release()
            throw RPCError.internalError("FSEventStreamCreate returned nil.")
        }

        let handle = StreamHandle(ref: rawStream, box: box, unmanaged: unmanaged)
        let dispatchQueue = DispatchQueue(label: "chimera-fseventswatcher", qos: .userInitiated)
        FSEventStreamSetDispatchQueue(rawStream, dispatchQueue)
        FSEventStreamStart(rawStream)

        let maxDuration: TimeInterval? =
            request.hasMaxDuration && (request.maxDuration.seconds > 0 || request.maxDuration.nanos > 0)
                ? Double(request.maxDuration.seconds) + Double(request.maxDuration.nanos) / 1e9
                : nil

        // Wire task-cancellation into teardown. Both closures are
        // @Sendable; `handle` is @unchecked Sendable so the captures
        // type-check.
        try await withTaskCancellationHandler {
            if let maxDuration {
                dispatchQueue.asyncAfter(deadline: .now() + maxDuration) {
                    handle.continuation.finish()
                }
            }
            for await event in stream {
                try await writer.write(event)
            }
            handle.teardown()
        } onCancel: {
            handle.teardown()
        }
    }

    // MARK: - Sendable boxing

    /// Safety contract: all FSEventStream* calls happen on the
    /// dispatch queue we set; the continuation is Sendable-safe per
    /// AsyncStream's documented guarantees; `teardown()` is
    /// idempotent. These make the @unchecked Sendable claim sound.
    private final class StreamHandle: @unchecked Sendable {
        let ref: FSEventStreamRef
        let box: CallbackBox
        let unmanaged: Unmanaged<CallbackBox>
        private var tornDown = false
        private let lock = NSLock()

        var continuation: AsyncStream<ChimeraFSEvent>.Continuation { box.continuation }

        init(
            ref: FSEventStreamRef,
            box: CallbackBox,
            unmanaged: Unmanaged<CallbackBox>
        ) {
            self.ref = ref
            self.box = box
            self.unmanaged = unmanaged
        }

        func teardown() {
            lock.lock()
            defer { lock.unlock() }
            if tornDown { return }
            tornDown = true
            FSEventStreamStop(ref)
            FSEventStreamInvalidate(ref)
            FSEventStreamRelease(ref)
            box.continuation.finish()
            unmanaged.release()
        }
    }

    private final class CallbackBox: @unchecked Sendable {
        let continuation: AsyncStream<ChimeraFSEvent>.Continuation
        init(continuation: AsyncStream<ChimeraFSEvent>.Continuation) {
            self.continuation = continuation
        }
    }

    // MARK: - C callback

    private static let fsCallback: FSEventStreamCallback = {
        _, infoPtr, numEvents, eventPaths, eventFlags, eventIds in
        guard let infoPtr else { return }
        let box = Unmanaged<CallbackBox>.fromOpaque(infoPtr).takeUnretainedValue()

        let pathsArray = Unmanaged<CFArray>.fromOpaque(eventPaths).takeUnretainedValue()
        let count = CFArrayGetCount(pathsArray)
        for i in 0..<count {
            guard i < numEvents else { break }
            let rawPath = CFArrayGetValueAtIndex(pathsArray, i)
            let cfPath = Unmanaged<CFString>.fromOpaque(rawPath!).takeUnretainedValue()
            let pathString = cfPath as String

            let flags = eventFlags.advanced(by: i).pointee
            let eid = eventIds.advanced(by: i).pointee

            var event = ChimeraFSEvent()
            event.timestamp = .init(date: .now)
            event.path = pathString
            event.eventID = eid
            event.rawFlags = flags
            event.created = (flags & UInt32(kFSEventStreamEventFlagItemCreated)) != 0
            event.removed = (flags & UInt32(kFSEventStreamEventFlagItemRemoved)) != 0
            event.modified = (flags & UInt32(kFSEventStreamEventFlagItemModified)) != 0
            event.renamed = (flags & UInt32(kFSEventStreamEventFlagItemRenamed)) != 0
            event.isDirectory = (flags & UInt32(kFSEventStreamEventFlagItemIsDir)) != 0
            event.isSymlink = (flags & UInt32(kFSEventStreamEventFlagItemIsSymlink)) != 0

            box.continuation.yield(event)
        }
    }
}
