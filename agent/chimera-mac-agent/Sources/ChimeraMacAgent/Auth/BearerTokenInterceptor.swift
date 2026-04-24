// BearerTokenInterceptor.swift
//
// Server-side interceptor that validates the "authorization: bearer <token>"
// metadata header against a single expected token. Missing or
// mismatched tokens return UNAUTHENTICATED without ever reaching the
// service handler.
//
// The token is passed in via the process env / CLI and lives for the
// lifetime of the agent process. The Python client generates a fresh
// token per run and stamps it on every RPC's metadata — see the auth
// header section at the top of proto/common.proto.
//
// Timing-safe comparison is used to avoid leaking token length /
// content via response-time differences on loopback, which is
// overkill for localhost but free to get right.

import Foundation
import GRPCCore

struct BearerTokenInterceptor: ServerInterceptor {
    /// The expected token. Compared case-sensitively in constant time.
    let expected: String

    init(expected: String) {
        precondition(!expected.isEmpty, "BearerTokenInterceptor requires a non-empty token")
        self.expected = expected
    }

    func intercept<Input, Output>(
        request: GRPCCore.StreamingServerRequest<Input>,
        context: GRPCCore.ServerContext,
        next: @Sendable (
            GRPCCore.StreamingServerRequest<Input>,
            GRPCCore.ServerContext
        ) async throws -> GRPCCore.StreamingServerResponse<Output>
    ) async throws -> GRPCCore.StreamingServerResponse<Output>
    where Input: Sendable, Output: Sendable {
        guard let header = request.metadata[stringValues: "authorization"].first(where: { _ in true }) else {
            throw RPCError(code: .unauthenticated, message: "Missing authorization header.")
        }

        let prefix = "bearer "
        guard header.lowercased().hasPrefix(prefix) else {
            throw RPCError(code: .unauthenticated, message: "Authorization scheme must be Bearer.")
        }

        let provided = String(header.dropFirst(prefix.count))
        guard Self.constantTimeEquals(provided, expected) else {
            throw RPCError(code: .unauthenticated, message: "Invalid agent token.")
        }

        return try await next(request, context)
    }

    /// Length-aware constant-time string comparison. Returns false
    /// immediately on length mismatch (the length itself isn't secret),
    /// then XORs every byte so the comparison cost is independent of
    /// where the first difference occurs.
    private static func constantTimeEquals(_ a: String, _ b: String) -> Bool {
        let ab = Array(a.utf8)
        let bb = Array(b.utf8)
        guard ab.count == bb.count else { return false }
        var diff: UInt8 = 0
        for i in 0..<ab.count {
            diff |= ab[i] ^ bb[i]
        }
        return diff == 0
    }
}
