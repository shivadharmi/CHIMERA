// main.swift — chimera-mac-agent entry point (Phase 3 work item 2).
//
// Starts a gRPC server over loopback HTTP/2 with a single service
// registered. Auth is a bearer-token interceptor; the token must be
// provided at startup via env / flag — the agent refuses to start
// without one.
//
// Handshake for the Python client:
//   1. Spawn this binary with CHIMERA_MAC_AGENT_TOKEN in env.
//   2. Read ONE line of JSON from stdout: {"listening":"127.0.0.1:50555"}.
//   3. Dial that address with an "authorization: bearer <token>" header.
//
// SIGINT / SIGTERM trigger graceful shutdown.

import Dispatch
import Foundation
import GRPCCore
import GRPCNIOTransportHTTP2

struct CLIOptions {
    var host: String = "127.0.0.1"
    var port: Int = 50555
    var token: String?
}

func parseArgs(_ argv: [String]) -> CLIOptions {
    var opts = CLIOptions()
    var i = 1
    while i < argv.count {
        switch argv[i] {
        case "--host":
            i += 1
            if i < argv.count { opts.host = argv[i] }
        case "--port":
            i += 1
            if i < argv.count, let p = Int(argv[i]) { opts.port = p }
        case "--token":
            i += 1
            if i < argv.count { opts.token = argv[i] }
        case "--token-env":
            i += 1
            if i < argv.count, let v = ProcessInfo.processInfo.environment[argv[i]] {
                opts.token = v
            }
        case "--help", "-h":
            print("""
            chimera-mac-agent — macOS native agent for CHIMERA

            Usage: chimera-mac-agent [--host 127.0.0.1] [--port 50555]
                                     [--token <value> | --token-env <NAME>]

            If neither --token nor --token-env is given, falls back to
            the CHIMERA_MAC_AGENT_TOKEN environment variable. The agent
            refuses to start without a token.

            Port 0 asks the OS to pick a free port; the bound address is
            printed on stdout as a JSON line so the caller can pipe-read it.
            """)
            exit(0)
        default:
            fputs("chimera-mac-agent: unknown argument: \(argv[i])\n", stderr)
            exit(2)
        }
        i += 1
    }
    return opts
}

/// Bridges SIGINT / SIGTERM into async/await so the server's
/// `withGRPCServer` closure can return on signal and trigger a
/// graceful shutdown.
actor SignalTrap {
    static let shared = SignalTrap()
    private var continuation: CheckedContinuation<Void, Never>?
    private var fired = false

    func wait() async {
        if fired { return }
        await withCheckedContinuation { cont in
            continuation = cont
        }
    }

    func fire() {
        guard !fired else { return }
        fired = true
        continuation?.resume()
        continuation = nil
    }
}

func installSignalHandlers() {
    for sig in [SIGINT, SIGTERM] {
        signal(sig, SIG_IGN)
        let src = DispatchSource.makeSignalSource(signal: sig, queue: .main)
        src.setEventHandler {
            Task { await SignalTrap.shared.fire() }
        }
        src.resume()
        // Intentionally leaked: the source must live for the process
        // lifetime. Releasing it disables signal delivery.
        _ = Unmanaged.passRetained(src)
    }
}

@main
struct ChimeraMacAgentMain {
    static func main() async throws {
        let opts = parseArgs(CommandLine.arguments)

        let token = opts.token
            ?? ProcessInfo.processInfo.environment["CHIMERA_MAC_AGENT_TOKEN"]
        guard let token, !token.isEmpty else {
            fputs(
                "chimera-mac-agent: no token provided. Set --token / --token-env "
                + "or CHIMERA_MAC_AGENT_TOKEN.\n",
                stderr
            )
            exit(2)
        }

        installSignalHandlers()

        let service = MacAgentService()
        let auth = BearerTokenInterceptor(expected: token)

        try await withGRPCServer(
            transport: .http2NIOPosix(
                address: .ipv4(host: opts.host, port: opts.port),
                transportSecurity: .plaintext
            ),
            services: [service],
            interceptors: [auth]
        ) { server in
            // The listeningAddress is async-throwing because the
            // transport resolves it only once the socket binds —
            // critical when --port 0 was used so we emit the *real*
            // OS-assigned port, not the requested 0.
            //
            // Swift stdout is line-buffered to a tty but block-buffered
            // when piped, which would defeat the handshake — flush
            // explicitly so the Python client can read the JSON line
            // immediately.
            let addr = try await server.listeningAddress
            let rendered = render(listeningAddress: addr, fallback: "\(opts.host):\(opts.port)")
            print(#"{"listening":"\#(rendered)"}"#)
            fflush(stdout)

            await SignalTrap.shared.wait()
        }
    }

    /// Turn a GRPCCore.SocketAddress into a host:port string for the
    /// stdout handshake. Falls back to the user-supplied host:port if
    /// the address isn't IPv4/IPv6 (e.g., UDS in a future build).
    private static func render(
        listeningAddress: GRPCNIOTransportCore.SocketAddress?,
        fallback: String
    ) -> String {
        guard let listeningAddress else { return fallback }
        if let ipv4 = listeningAddress.ipv4 {
            return "\(ipv4.host):\(ipv4.port)"
        }
        if let ipv6 = listeningAddress.ipv6 {
            return "[\(ipv6.host)]:\(ipv6.port)"
        }
        return fallback
    }
}
