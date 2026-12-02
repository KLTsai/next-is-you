"""#340 spike driver. Run: uv run --with psutil python research/spike-340/driver.py

Starts local workerd with worker.py, serves one committed capture on 127.0.0.1,
and for each case arms N alarms, reading the workerd process CPU (user+system)
before the arm and after the report is back. The same is done for a `noop`
alarm; the case's cost is its median minus the noop median. A fresh workerd
is started per (page, case) so the Pyodide heap high-water mark is per case.
Local workerd does not enforce the Free plan CPU limit: these are estimates.
"""

from __future__ import annotations

import json
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from local_worker import local_worker, wrangler_dev  # noqa: E402

CAPTURES = ROOT / "tests/fixtures/hospitals/ntuh_captures"
PAGES = {
    "MED": "schedule_med_2026-11-25_1015.html",
    "OPH": "schedule_oph_2026-11-25_1015.html",
}
CASES = [
    "noop",
    "a_text",
    "b_stream_js",
    "b_stream_py",
    "b_byob_js",
    "c_stream_drop_scan",
    "c_byob_drop_scan",
    "f_fetch_cancel",
    "d0_arraybuffer_only",
    "d_store_one_row",
    "d_store_1mib_rows",
    "d_store_4mib_rows",
]


def serve(path: Path) -> tuple[ThreadingHTTPServer, str]:
    body = path.read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/page"


def workerd_processes(root_pid: int) -> list[psutil.Process]:
    tree = psutil.Process(root_pid).children(recursive=True)
    return [p for p in tree if "workerd" in p.name()]


def cpu(procs) -> float:
    return sum(p.cpu_times().user + p.cpu_times().system for p in procs)


def rss(procs) -> int:
    return sum(p.memory_info().rss for p in procs)


def measure(origin: str, page_url: str, case: str, reps: int, procs) -> dict:
    cpus, peaks, reports = [], [], []
    for _ in range(reps):
        idle = rss(procs)
        peak = [idle]
        stop = threading.Event()

        def sample():
            while not stop.is_set():
                peak[0] = max(peak[0], rss(procs))
                time.sleep(0.002)

        thread = threading.Thread(target=sample)
        thread.start()
        start = cpu(procs)
        urlopen(f"{origin}/arm?case={case}&url={quote(page_url, safe='')}").read()
        while True:
            report = json.loads(urlopen(f"{origin}/status").read())
            if report is not None:
                break
            time.sleep(0.005)
        used = cpu(procs) - start
        stop.set()
        thread.join()
        cpus.append(used * 1000)
        peaks.append((peak[0] - idle) / 2**20)
        reports.append(report)
    return {
        "cpu_ms": cpus,
        "rss_rise_mb": peaks,
        "report": reports[-1],
        "heap_max": max(r["heap_after"] for r in reports),
    }


def main() -> None:
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    pages = sys.argv[2].split(",") if len(sys.argv) > 2 else list(PAGES)
    cases = sys.argv[3].split(",") if len(sys.argv) > 3 else CASES
    out = {}
    for page in pages:
        server, page_url = serve(CAPTURES / PAGES[page])
        for case in cases:
            config = ROOT / "wrangler.spike340.tmp.jsonc"
            # wrangler bundles python_modules/ from the config's directory, so
            # the config sits at the repository root for the run.
            config.write_text(
                (ROOT / "research/spike-340/wrangler.jsonc")
                .read_text()
                .replace('"worker.py"', '"research/spike-340/worker.py"')
            )
            command = wrangler_dev(
                config,
                ROOT / ".spike-340-state" / f"{page}-{case}",
            )
            with local_worker(command, env=dict(__import__("os").environ)) as origin:
                import subprocess

                pid = int(
                    subprocess.check_output(
                        ["pgrep", "-f", "pywrangler_reporting"], text=True
                    ).split()[0]
                )
                procs = workerd_processes(pid)
                measure(origin, page_url, "noop", 5, procs)  # warm up
                rss_before = rss(procs)
                first = measure(origin, page_url, case, 1, procs)  # first run
                measure(origin, page_url, case, 2, procs)  # warm up the case
                noop = measure(origin, page_url, "noop", reps, procs)
                result = measure(origin, page_url, case, reps, procs)
                rss_after = rss(procs)
            med = statistics.median(result["cpu_ms"])
            base = statistics.median(noop["cpu_ms"])
            out[f"{page}/{case}"] = {
                "median_cpu_ms": round(med, 1),
                "noop_median_ms": round(base, 1),
                "net_cpu_ms": round(med - base, 1),
                "min_ms": round(min(result["cpu_ms"]), 1),
                "max_ms": round(max(result["cpu_ms"]), 1),
                "first_run_rss_rise_mb": round(first["rss_rise_mb"][0], 1),
                "wasm_heap_mb": round(
                    max(result["heap_max"], first["heap_max"]) / 2**20, 1
                ),
                "report": result["report"],
            }
            print(
                page,
                case,
                json.dumps(out[f"{page}/{case}"], ensure_ascii=False),
                flush=True,
            )
        server.shutdown()
    (ROOT / "wrangler.spike340.tmp.jsonc").unlink(missing_ok=True)
    Path(ROOT / "research/spike-340/results.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False)
    )


if __name__ == "__main__":
    main()
