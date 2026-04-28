"""Optional ``.env`` loader for the CLI.

Walks upward from the current working directory looking for a ``.env``
file and loads it via ``python-dotenv``. Existing environment variables
are never overwritten — an explicit ``export`` in the shell always wins.
"""

from __future__ import annotations

import logging
from pathlib import Path

_log = logging.getLogger(__name__)


def load_dotenv_if_present(start: Path | None = None) -> Path | None:
    """Find and load a ``.env`` file, returning the path that was loaded.

    Searches ``start`` (default: cwd) and each parent directory. Uses
    ``override=False`` so shell exports take precedence. Returns ``None``
    if no ``.env`` is found or ``python-dotenv`` is not installed.
    """
    try:
        from dotenv import load_dotenv
    except ImportError:
        return None

    here = (start or Path.cwd()).resolve()
    for candidate in [here, *here.parents]:
        env_path = candidate / ".env"
        if env_path.is_file():
            load_dotenv(env_path, override=False)
            _log.debug("loaded environment from %s", env_path)
            return env_path
    return None
