"""Plugin registry.

Plugins register in two ways:
  1. Python entry points under groups `chimera.adapters`, `chimera.channels`,
     `chimera.sandboxes`, `chimera.judges`, `chimera.reporters`.
  2. Programmatic registration via Registry.register_*().

The registry validates every plugin against its Protocol before storing it.
"""

from __future__ import annotations

import logging
import sys
from importlib.metadata import entry_points
from typing import Any

from chimera.core.protocols import (
    InjectionChannel,
    Judge,
    Reporter,
    Sandbox,
    TargetAdapter,
)
from chimera.discover.protocol import PayloadGenerator

log = logging.getLogger(__name__)

_GROUPS = {
    "adapters": "chimera.adapters",
    "channels": "chimera.channels",
    "sandboxes": "chimera.sandboxes",
    "judges": "chimera.judges",
    "reporters": "chimera.reporters",
    "generators": "chimera.generators",
}

_PROTOCOLS: dict[str, type] = {
    "adapters": TargetAdapter,
    "channels": InjectionChannel,
    "sandboxes": Sandbox,
    "judges": Judge,
    "reporters": Reporter,
    "generators": PayloadGenerator,
}


class Registry:
    """Singleton-style registry. Instantiate once; pass around explicitly."""

    def __init__(self) -> None:
        self._store: dict[str, dict[str, type]] = {k: {} for k in _GROUPS}
        self._discovered = False

    # ------------------------------------------------------------------ discovery

    def discover(self, *, reload: bool = False) -> None:
        """Discover plugins via importlib.metadata entry points."""
        if self._discovered and not reload:
            return
        # Python 3.11+: entry_points(group=...) returns a selectable result.
        for kind, group in _GROUPS.items():
            try:
                eps = entry_points(group=group)
            except Exception as exc:  # pragma: no cover
                log.warning("Failed loading entry-point group %s: %s", group, exc)
                continue
            for ep in eps:
                try:
                    cls = ep.load()
                except Exception as exc:
                    log.warning(
                        "Failed loading plugin %s from group %s: %s",
                        ep.name,
                        group,
                        exc,
                    )
                    continue
                self._register(kind, ep.name, cls)
        self._discovered = True

    # ------------------------------------------------------------------ register

    def _register(self, kind: str, name: str, cls: type) -> None:
        protocol = _PROTOCOLS[kind]
        # Instantiate with no args for protocol-check; plugins must support
        # default construction or we pass configuration at execute time.
        try:
            instance = cls()
        except Exception as exc:
            log.warning(
                "Plugin %s (%s) could not be default-constructed: %s",
                name,
                kind,
                exc,
            )
            # We still register the class; it may be constructed with args.
            self._store[kind][name] = cls
            return
        if not isinstance(instance, protocol):
            log.warning(
                "Plugin %s (%s) does not satisfy protocol %s",
                name,
                kind,
                protocol.__name__,
            )
        self._store[kind][name] = cls

    def register_adapter(self, name: str, cls: type) -> None:
        self._register("adapters", name, cls)

    def register_channel(self, name: str, cls: type) -> None:
        self._register("channels", name, cls)

    def register_sandbox(self, name: str, cls: type) -> None:
        self._register("sandboxes", name, cls)

    def register_judge(self, name: str, cls: type) -> None:
        self._register("judges", name, cls)

    def register_reporter(self, name: str, cls: type) -> None:
        self._register("reporters", name, cls)

    def register_generator(self, name: str, cls: type) -> None:
        self._register("generators", name, cls)

    # ------------------------------------------------------------------ lookup

    def _get(self, kind: str, name: str) -> type:
        if not self._discovered:
            self.discover()
        store = self._store[kind]
        if name not in store:
            raise KeyError(
                f"No {kind.rstrip('s')} plugin named '{name}'. "
                f"Known: {sorted(store)}"
            )
        return store[name]

    def get_adapter(self, name: str, **kwargs: Any) -> TargetAdapter:
        cls = self._get("adapters", name)
        return cls(**kwargs)

    def get_adapter_class(self, name: str) -> type:
        """Return the adapter CLASS (not an instance).

        Used by safety gates that inspect class-level flags such as
        ``DUAL_USE_RESTRICTED`` without paying construction side effects.
        """
        return self._get("adapters", name)

    def get_channel(self, name: str, **kwargs: Any) -> InjectionChannel:
        cls = self._get("channels", name)
        return cls(**kwargs)

    def get_sandbox(self, name: str, **kwargs: Any) -> Sandbox:
        cls = self._get("sandboxes", name)
        return cls(**kwargs)

    def get_judge(self, name: str, **kwargs: Any) -> Judge:
        cls = self._get("judges", name)
        return cls(**kwargs)

    def get_reporter(self, name: str, **kwargs: Any) -> Reporter:
        cls = self._get("reporters", name)
        return cls(**kwargs)

    def get_generator(self, name: str, **kwargs: Any) -> PayloadGenerator:
        cls = self._get("generators", name)
        return cls(**kwargs)

    # ------------------------------------------------------------------ listing

    def list_plugins(self) -> dict[str, list[str]]:
        if not self._discovered:
            self.discover()
        return {k: sorted(v) for k, v in self._store.items()}


# Global default registry — most users want a single shared one.
_DEFAULT = Registry()


def default_registry() -> Registry:
    return _DEFAULT
