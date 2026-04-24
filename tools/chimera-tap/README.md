# chimera-tap (Phase 4)

Go + eBPF host-level telemetry collector. Captures process spawns, file
writes to sensitive paths (`~/.zshenv`, `~/.ssh/`), and outbound
connections at the kernel level — useful for detecting exfil channels
that bypass the HTTPS proxy (raw sockets, DNS tunneling).
