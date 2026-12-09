"""Run from Windows to verify Codex usage retrieval in WSL."""

import argparse
import json
import queue
import subprocess
import threading
import time
import sys
from pathlib import Path

# Allow running from a clone without installing the GUI package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from usage_monitor.config import WslConfig, add_connection_arguments  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_connection_arguments(parser)
    args = parser.parse_args()
    command = WslConfig(args.distro, args.user, args.codex_path).command()
    process = None
    messages = queue.Queue()

    def read_output():
        try:
            for line in process.stdout:
                messages.put(line)
        finally:
            messages.put(None)

    def send(message):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()

    def receive(request_id):
        deadline = time.monotonic() + 30
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            try:
                line = messages.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError() from None
            if line is None:
                raise RuntimeError("WSL/Codex exited before responding")
            message = json.loads(line)
            if message.get("id") == request_id:
                if "error" in message:
                    raise RuntimeError("Codex rejected the request")
                return message["result"]

    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   text=True, encoding="utf-8")
        threading.Thread(target=read_output, daemon=True).start()
        send({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "usage_monitor_probe", "version": "0.1.0"}}})
        receive(1)
        send({"method": "initialized"})
        send({"id": 2, "method": "account/rateLimits/read"})
        result = receive(2)
        buckets = result.get("rateLimitsByLimitId")
        bucket = buckets.get("codex") if buckets else result.get("rateLimits")
        if not bucket or bucket.get("limitId") not in (None, "codex"):
            raise RuntimeError("Codex bucket missing")
        windows = {}
        for name in ("primary", "secondary"):
            window = bucket.get(name) or {}
            duration, used = window.get("windowDurationMins"), window.get("usedPercent")
            if type(duration) is int and type(used) in (int, float) and 0 <= used <= 100:
                windows[duration] = used
        for duration, label in ((300, "5-hour"), (10080, "Weekly")):
            print(f"{label} usage: {windows.get(duration, '??')}%")
        if not all(duration in windows for duration in (300, 10080)):
            raise RuntimeError("Required usage windows missing")
        print("PASS: Windows-to-WSL request returned both usage windows.")
        return 0
    except (
        OSError, RuntimeError, TimeoutError, ValueError, KeyError, TypeError, AttributeError
    ) as error:
        # Raw responses and logs may contain private information.
        print(f"FAIL: {type(error).__name__}; usage connection could not be verified.")
        return 1
    finally:
        if process is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


if __name__ == "__main__":
    raise SystemExit(main())
