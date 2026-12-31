"""The local service: `npm run dev:rehearsal` on the Cloudflare local runtime.

It keeps its data in a temporary directory of its own and deletes it on SIGTERM.
"""

from __future__ import annotations

import os
import signal
import tempfile

from local_worker import local_worker

STARTUP_SECONDS = 220

if __name__ == "__main__":
    # Blocked before any thread starts, so SIGTERM waits for sigwait below.
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    with (
        tempfile.TemporaryDirectory() as state,
        local_worker(
            ["npm", "run", "dev:rehearsal"],
            env={
                **os.environ,
                "NIY_REHEARSAL_STATE": state,
                "NIY_REHEARSAL_PORT": "0",
                "NIY_REHEARSAL_INSPECTOR_PORT": "0",
            },
            timeout=STARTUP_SECONDS,
        ) as origin,
    ):
        print(f"Serving on {origin}", flush=True)
        signal.sigwait({signal.SIGTERM})
