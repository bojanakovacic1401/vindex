"""Launch a disposable, explicitly labelled Vindex portfolio demo.

Requires installed Python ML requirements and npm dependencies. No GitHub,
PostgreSQL, Redis, external model or repository code is accessed.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps/web"


def valid_port(value: str) -> int:
    port = int(value)
    if not 1024 <= port <= 65535:
        raise argparse.ArgumentTypeError("Use a port from 1024 to 65535.")
    return port


def free_port(port: int) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))


def wait_ready(url: str, process: subprocess.Popen, token: str | None = None) -> None:
    deadline = time.monotonic() + 90
    with httpx.Client(timeout=1.0, follow_redirects=False, trust_env=False) as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("Demo process exited. Check the console output.")
            try:
                response = client.get(url)
                if response.status_code == 200 and (token is None or response.json().get("fixture_token") == token):
                    return
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(0.3)
    raise RuntimeError("Timed out waiting for the local demo.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-port", type=valid_port, default=18763)
    parser.add_argument("--web-port", type=valid_port, default=5176)
    args = parser.parse_args()
    if args.api_port == args.web_port:
        parser.error("API and web ports must differ.")
    node = shutil.which("node")
    vite = WEB / "node_modules/vite/bin/vite.js"
    if not node or not vite.is_file():
        parser.error("Install Node.js and run npm ci in apps/web first.")
    for port in (args.api_port, args.web_port):
        try:
            free_port(port)
        except OSError:
            parser.error(f"Port {port} is in use. Stop the other process or change the demo port.")
    token, key = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
    base = f"http://127.0.0.1:{args.api_port}"
    web_url = f"http://127.0.0.1:{args.web_port}"
    processes = []
    try:
        processes.append(subprocess.Popen([
            sys.executable, str(ROOT / "apps/api/tests/web_fixture_server.py"),
            "--port", str(args.api_port), "--token", token, "--demo",
        ], cwd=ROOT, env={**os.environ, "VINDEX_DEMO_ACCESS_KEY": key}))
        wait_ready(base + "/fixture-health", processes[0], token)
        processes.append(subprocess.Popen([
            node, str(vite), "--host", "127.0.0.1", "--port", str(args.web_port), "--strictPort",
        ], cwd=WEB, env={**os.environ, "VINDEX_API_TARGET": base}))
        wait_ready(web_url, processes[1])
        print(f"\nVindex isolated demo: {web_url}\nAccess key (this session only): {key}\n"
              "Synthetic data only. Ctrl+C stops the demo.\n", flush=True)
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
        raise RuntimeError("One demo process unexpectedly stopped.")
    except KeyboardInterrupt:
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
