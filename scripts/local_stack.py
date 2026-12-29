#!/usr/bin/env python3
"""Start the local FOIL.CFD stack with structured, transparent telemetry.

Collapses the manual backend/build/serve/browser dance into one command while
printing every relevant EVENT, ERROR, SYSTEM and APP message as JSON lines and
writing the same lines to a JSONL log file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

SCHEMA = "foil-cfd.local-stack.v1"
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_API = "http://127.0.0.1:8002"
DEFAULT_PORT = 4174
BASE_PATH = "/foil-cfd-site/"


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Telemetry:
    def __init__(self, log_path: Path):
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.log_path.open("a", encoding="utf-8")
        self._lock = threading.Lock()
        self.counts = {"EVENT": 0, "ERROR": 0, "SYSTEM": 0, "APP": 0}

    def emit(self, label: str, message: str, **fields: object) -> None:
        with self._lock:
            self.counts[label] += 1
            row = {
                "schema_version": SCHEMA,
                "timestamp_utc": utc_now(),
                "kind": label,
                "message": message,
                **fields,
            }
            line = f"{label} {json.dumps(row, separators=(',', ':'), sort_keys=True)}"
            print(line, flush=True)
            self._fh.write(line + "\n")
            self._fh.flush()

    def event(self, message: str, **fields: object) -> None:
        self.emit("EVENT", message, **fields)

    def error(self, message: str, **fields: object) -> None:
        self.emit("ERROR", message, **fields)

    def system(self, message: str, **fields: object) -> None:
        self.emit("SYSTEM", message, **fields)

    def app(self, line: str, source: str) -> None:
        self.emit("APP", "subprocess output", source=source, line=line)

    def close(self) -> None:
        with self._lock:
            self._fh.close()


def health(api: str, timeout: float = 3.0) -> tuple[bool, dict | None, str | None]:
    url = api.rstrip("/") + "/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            data = json.loads(body)
            ok = resp.status == 200 and isinstance(data, dict) and data.get("status") == "online"
            return ok, data if isinstance(data, dict) else None, None if ok else "unexpected health payload"
    except urllib.error.HTTPError as exc:
        return False, None, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - surface the transport failure
        return False, None, str(exc)


def url_ok(url: str, timeout: float = 2.0) -> tuple[bool, str | None]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            resp.read(256)
            return resp.status == 200, None if resp.status == 200 else f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - surface the transport failure
        return False, str(exc)


def run_stream(tele: Telemetry, cmd: list[str], *, cwd: Path = REPO_ROOT,
               env: dict[str, str] | None = None, source: str) -> int:
    tele.event("subprocess_start", command=cmd, cwd=str(cwd), source=source)
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines = 0
    assert proc.stdout is not None
    for raw in proc.stdout:
        lines += 1
        line = raw.rstrip("\r\n")
        if line:
            tele.app(line, source)
    rc = proc.wait()
    tele.event("subprocess_end", command=cmd, source=source, rc=rc, lines=lines)
    return rc


def stream_pipe(tele: Telemetry, proc: subprocess.Popen, source: str) -> None:
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.rstrip("\r\n")
        if line:
            tele.app(line, source)


def ensure_backend(tele: Telemetry, api: str, start_backend: bool, timeout_s: float) -> bool:
    ok, data, err = health(api)
    if ok:
        tele.event("backend_ready", api=api, health=data)
        if not bool((data or {}).get("solver_available")):
            tele.error(
                "solver_unavailable",
                api=api,
                fatal=True,
                health=data,
                remediation=f"Start the OpenFOAM backend: docker compose -f {REPO_ROOT / 'docker-compose.openfoam.yml'} up -d --build backend",
            )
            return False
        return True

    tele.event("backend_unreachable", api=api, error=err)
    if not start_backend:
        tele.error(
            "backend_unreachable",
            api=api,
            fatal=True,
            error=err,
            remediation="Start the backend and retry, or omit --no-start-backend.",
        )
        return False

    loopback_api = api.rstrip("/") in ("http://127.0.0.1:8002", "http://localhost:8002")
    compose = REPO_ROOT / "docker-compose.openfoam.yml"
    if not loopback_api or not compose.is_file():
        tele.error(
            "backend_auto_start_unavailable",
            api=api,
            fatal=True,
            compose_path=str(compose),
            remediation="Start the configured API manually or use the default http://127.0.0.1:8002.",
        )
        return False
    if shutil.which("docker") is None:
        tele.error(
            "docker_missing",
            fatal=True,
            remediation="Install Docker and retry, or start the backend yourself.",
        )
        return False

    tele.event("backend_start", api=api, command=["docker", "compose", "-f", str(compose), "up", "-d", "--build", "backend"])
    rc = run_stream(
        tele,
        ["docker", "compose", "-f", str(compose), "up", "-d", "--build", "backend"],
        cwd=REPO_ROOT,
        source="docker-compose",
    )
    if rc != 0:
        tele.error("backend_start_failed", rc=rc, fatal=True, api=api)
        return False

    started = time.monotonic()
    next_progress = started + 2.0
    attempt = 0
    last_err: str | None = None
    while time.monotonic() - started < timeout_s:
        attempt += 1
        ok, data, err = health(api)
        if ok:
            tele.event("backend_ready", api=api, health=data, elapsed_s=round(time.monotonic() - started, 1), attempts=attempt)
            if not bool((data or {}).get("solver_available")):
                tele.error("solver_unavailable", api=api, fatal=True, health=data)
                return False
            return True
        last_err = err
        now = time.monotonic()
        if now >= next_progress:
            tele.event("backend_wait", api=api, attempt=attempt, elapsed_s=round(now - started, 1), last_error=last_err)
            next_progress = now + 2.0
        time.sleep(0.5)

    tele.error("backend_timeout", api=api, timeout_s=timeout_s, last_error=last_err, fatal=True)
    return False


def ensure_build(tele: Telemetry, build: bool) -> bool:
    dist_index = REPO_ROOT / "dist" / "index.html"
    dist_hydro = REPO_ROOT / "dist" / "hydro.html"
    if not build:
        if not dist_index.is_file() or not dist_hydro.is_file():
            tele.error("build_missing", dist=str(REPO_ROOT / "dist"), fatal=True, remediation="Run without --no-build or run npm run build.")
            return False
        tele.event("build_skipped", dist=str(REPO_ROOT / "dist"))
        return True
    if shutil.which("npm") is None:
        tele.error("npm_missing", fatal=True, remediation="Install Node.js/npm and retry.")
        return False

    env = os.environ.copy()
    env.pop("VITE_BACKEND_URL", None)
    started = time.monotonic()
    tele.event("build_start", dist=str(REPO_ROOT / "dist"), backend_mode="same-origin-proxy")
    rc = run_stream(tele, ["npm", "run", "build"], cwd=REPO_ROOT, env=env, source="npm-build")
    if rc != 0:
        tele.error("build_failed", rc=rc, fatal=True)
        return False
    if not dist_hydro.is_file():
        tele.error("build_output_missing", path=str(dist_hydro), fatal=True)
        return False
    tele.event("build_done", elapsed_s=round(time.monotonic() - started, 1), dist=str(REPO_ROOT / "dist"))
    return True


def port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def system_snapshot(tele: Telemetry, *, port: int, api: str, server_pid: int | None, log_path: Path) -> None:
    try:
        load1 = round(os.getloadavg()[0], 2)
    except OSError:
        load1 = None
    try:
        free_gb = round(shutil.disk_usage(REPO_ROOT).free / 1_000_000_000, 1)
    except OSError:
        free_gb = None
    tele.system(
        "host_snapshot",
        host=platform.node(),
        platform=platform.platform(),
        python=sys.version.split()[0],
        repo=str(REPO_ROOT),
        api=api,
        port=port,
        server_pid=server_pid,
        load1=load1,
        disk_free_gb=free_gb,
        log_path=str(log_path),
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"local UI port (default {DEFAULT_PORT})")
    parser.add_argument("--api", default=DEFAULT_API, help=f"OpenFOAM backend origin (default {DEFAULT_API})")
    parser.add_argument("--log", help="JSONL telemetry log path (default logs/local-stack-<utc>-<pid>.jsonl)")
    parser.add_argument("--build", dest="build", action="store_true", default=True, help="build the app before serving (default)")
    parser.add_argument("--no-build", dest="build", action="store_false", help="reuse existing dist/")
    parser.add_argument("--start-backend", dest="start_backend", action="store_true", default=True, help="start docker backend if health is down (default)")
    parser.add_argument("--no-start-backend", dest="start_backend", action="store_false", help="fail instead of starting the backend")
    parser.add_argument("--backend-timeout", type=float, default=180.0, help="seconds to wait for backend health (default 180)")
    parser.add_argument("--open", action="store_true", help="open the URL in the default browser after startup")
    parser.add_argument("--check", action="store_true", help="start, verify URL + API, then stop the local server")
    parser.add_argument("--heartbeat", type=float, default=2.0, help="foreground SYSTEM heartbeat seconds; 0 disables (default 2)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = Path(args.log).expanduser().resolve() if args.log else (REPO_ROOT / "logs" / f"local-stack-{stamp}-{os.getpid()}.jsonl")
    tele = Telemetry(log_path)
    server_proc: subprocess.Popen | None = None
    reader: threading.Thread | None = None
    stop = threading.Event()
    origin = f"http://127.0.0.1:{args.port}"
    url = f"{origin}{BASE_PATH}"
    exit_code = 1

    def on_signal(signum: int, _frame: object) -> None:
        try:
            name = signal.Signals(signum).name
        except ValueError:
            name = str(signum)
        tele.event("signal", signal=name)
        stop.set()

    old_int = signal.signal(signal.SIGINT, on_signal)
    old_term = signal.signal(signal.SIGTERM, on_signal)

    try:
        tele.event("start", url=url, api=args.api, log_path=str(log_path), check=args.check, open=args.open)
        system_snapshot(tele, port=args.port, api=args.api, server_pid=None, log_path=log_path)

        if not ensure_backend(tele, args.api, args.start_backend, args.backend_timeout):
            exit_code = 2
            return exit_code
        if not ensure_build(tele, args.build):
            exit_code = 2
            return exit_code

        base_ok, base_err = url_ok(url + "hydro.html")
        api_ok, api_data, api_err = health(origin)
        if base_ok and api_ok:
            tele.event("already_running", url=url, api=args.api, health=api_data, note="existing same-origin server answered; not starting a second server")
            system_snapshot(tele, port=args.port, api=args.api, server_pid=None, log_path=log_path)
            if args.open:
                try:
                    opened = webbrowser.open(url)
                    tele.event("browser_open", url=url, opened=opened)
                except Exception as exc:  # noqa: BLE001 - browser open is optional
                    tele.error("browser_open_failed", url=url, fatal=False, error=str(exc))
            exit_code = 0
            return exit_code

        if not port_available(args.port):
            tele.error(
                "port_in_use",
                port=args.port,
                fatal=True,
                base_error=base_err,
                api_error=api_err,
                remediation=f"Pass --port <free-port> or stop the existing listener on 127.0.0.1:{args.port}.",
            )
            exit_code = 2
            return exit_code

        if not (REPO_ROOT / "dist" / "hydro.html").is_file():
            tele.error("dist_missing", path=str(REPO_ROOT / "dist" / "hydro.html"), fatal=True)
            exit_code = 2
            return exit_code

        serve_cmd = [
            sys.executable,
            "-u",
            str(REPO_ROOT / "scripts" / "serve_local.py"),
            "--dist",
            str(REPO_ROOT / "dist"),
            "--base",
            BASE_PATH,
            "--api",
            args.api,
            "--listen",
            f"127.0.0.1:{args.port}",
        ]
        tele.event("server_start", command=serve_cmd, url=url)
        server_proc = subprocess.Popen(
            serve_cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        reader = threading.Thread(target=stream_pipe, args=(tele, server_proc, "serve_local"), daemon=True)
        reader.start()

        started = time.monotonic()
        next_progress = started + 2.0
        attempt = 0
        last_err: str | None = None
        ready = False
        while time.monotonic() - started < 20.0:
            if server_proc.poll() is not None:
                tele.error("server_exited_during_start", rc=server_proc.returncode, fatal=True, url=url)
                exit_code = 2
                return exit_code
            attempt += 1
            page_ok, page_err = url_ok(url + "hydro.html")
            proxy_ok, proxy_data, proxy_err = health(origin)
            if page_ok and proxy_ok:
                ready = True
                tele.event(
                    "server_ready",
                    url=url,
                    api=args.api,
                    pid=server_proc.pid,
                    elapsed_s=round(time.monotonic() - started, 1),
                    health=proxy_data,
                )
                break
            last_err = page_err or proxy_err
            now = time.monotonic()
            if now >= next_progress:
                tele.event("server_wait", url=url, attempt=attempt, elapsed_s=round(now - started, 1), last_error=last_err)
                next_progress = now + 2.0
            time.sleep(0.25)

        if not ready:
            tele.error("server_timeout", url=url, fatal=True, last_error=last_err, log_path=str(log_path))
            exit_code = 2
            return exit_code

        system_snapshot(tele, port=args.port, api=args.api, server_pid=server_proc.pid, log_path=log_path)
        tele.event(
            "stack_ready",
            url=url,
            api=args.api,
            ui_path="Solver & report -> Arbitrary STL/OBJ 3D GCI (snappyHexMesh)",
            log_path=str(log_path),
            next="Upload a closed STL/OBJ, choose units, then press Run STL/OBJ 3D GCI.",
        )

        if args.check:
            tele.event("check_pass", url=url, api=args.api, health_ok=True)
            exit_code = 0
            return 0

        if args.open:
            try:
                opened = webbrowser.open(url)
                tele.event("browser_open", url=url, opened=opened)
            except Exception as exc:  # noqa: BLE001 - browser open is optional
                tele.error("browser_open_failed", url=url, fatal=False, error=str(exc))

        last_beat = time.monotonic()
        while not stop.is_set():
            if server_proc.poll() is not None:
                tele.error("server_exited", rc=server_proc.returncode, fatal=True, url=url)
                exit_code = 1
                return exit_code
            if args.heartbeat > 0:
                now = time.monotonic()
                if now - last_beat >= args.heartbeat:
                    tele.system(
                        "heartbeat",
                        uptime_s=round(now - started, 1),
                        server_pid=server_proc.pid,
                        port=args.port,
                        api=args.api,
                        app_lines=tele.counts["APP"],
                        url=url,
                    )
                    last_beat = now
            time.sleep(0.2)

        exit_code = 0
        return 0
    except Exception as exc:  # noqa: BLE001 - always leave a structured error record
        tele.error("unexpected_exception", fatal=True, error=repr(exc))
        exit_code = 1
        return exit_code
    finally:
        if server_proc is not None and server_proc.poll() is None:
            tele.event("server_stop", pid=server_proc.pid)
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                tele.error("server_kill", pid=server_proc.pid, fatal=False, reason="graceful stop timed out")
                server_proc.kill()
                server_proc.wait()
            tele.event("server_stopped", pid=server_proc.pid, rc=server_proc.returncode)
        if reader is not None:
            reader.join(timeout=2)
        tele.event("stop", exit_code=exit_code, counts=tele.counts, log_path=str(log_path))
        signal.signal(signal.SIGINT, old_int)
        signal.signal(signal.SIGTERM, old_term)
        tele.close()


if __name__ == "__main__":
    raise SystemExit(main())
