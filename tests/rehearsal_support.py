"""The rehearsal server the browser tests start."""

from __future__ import annotations

import os
from contextlib import contextmanager
from local_worker import local_worker
from worktree_bootstrap import require_frontend_toolchain


@contextmanager
def rehearsal(tmp_path, port=0):
    """Runs `npm run dev:rehearsal` and yields its origin.

    Port 0 lets the OS assign it. A restart that must keep the browser's origin
    passes the port of the first run's origin; that reuses a port just
    released, a smaller race no fresh port can avoid.
    """
    require_frontend_toolchain()
    environment = {
        **os.environ,
        "NIY_REHEARSAL_STATE": str(tmp_path / "state"),
        "NIY_REHEARSAL_PORT": str(port),
        "NIY_REHEARSAL_INSPECTOR_PORT": "0",
    }
    environment.pop("CI", None)
    with local_worker(
        ["npm", "run", "dev:rehearsal"],
        env=environment,
        log_path=tmp_path / "server.log",
    ) as origin:
        yield origin
