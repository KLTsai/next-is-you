"""Stub for the Workers-only `js` module, which only Pyodide provides.

Every name is untyped (`Any`); the reader and LINE adapters that import it are
checked against everything else.
"""

from typing import Any

def __getattr__(name: str) -> Any: ...
