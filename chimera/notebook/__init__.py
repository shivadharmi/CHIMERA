"""Phase 4 — Jupyter notebook integration.

The data-loading half (:class:`RunReader`) is pure-Python and always
importable. The interactive widget (:class:`TraceExplorer`) needs
``ipywidgets``; the plots (:mod:`chimera.notebook.plots`) need
``matplotlib``. Both are in the ``[ui]`` optional extras.
"""

from chimera.notebook.reader import RunReader

__all__ = ["RunReader"]
