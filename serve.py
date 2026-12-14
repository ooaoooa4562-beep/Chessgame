"""Start the ASGI server and the deadline worker in the existing Docker web service."""

import os
import signal
import subprocess
import sys
import time


def main():
    port = str(int(os.getenv("PORT", "10000")))
    if os.getenv("DEBUG") != "1" and not os.getenv("DATABASE_URL", "").startswith(
        ("postgresql://", "postgres://")
    ):
        raise SystemExit("Set a PostgreSQL DATABASE_URL before running production migrations.")
    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], check=True)
    children = []
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, stop)
    try:
        children.append(subprocess.Popen([sys.executable, "manage.py", "arena_worker"]))
        children.append(
            subprocess.Popen(
                [
                    "daphne",
                    "-b",
                    "0.0.0.0",
                    "-p",
                    port,
                    "--proxy-headers",
                    "--websocket_timeout",
                    "21600",
                    "--access-log",
                    "-",
                    "config.asgi:application",
                ]
            )
        )
        while not stopping:
            if any(proc.poll() is not None for proc in children):
                raise SystemExit("A required process stopped")
            time.sleep(0.5)
    finally:
        for proc in children:
            if proc.poll() is None:
                proc.terminate()
        for proc in children:
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    main()
