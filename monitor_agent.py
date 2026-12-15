"""InfraWatch Windows/Linux metrics agent.

Configure INFRAWATCH_URL and INFRAWATCH_TOKEN, then run:
    python monitor_agent.py
"""
import json
import os
import platform
import time
import urllib.error
import urllib.request

import psutil

BASE_URL = os.environ.get("INFRAWATCH_URL", "").rstrip("/")
TOKEN = os.environ.get("INFRAWATCH_TOKEN", "")
INTERVAL = max(30, int(os.environ.get("INFRAWATCH_INTERVAL", "60")))


def collect_metrics():
    root = os.environ.get("SystemDrive", "C:") + "\\" if platform.system() == "Windows" else "/"
    return {
        "cpu_percent": psutil.cpu_percent(interval=1),
        "memory_percent": psutil.virtual_memory().percent,
        "disk_percent": psutil.disk_usage(root).percent,
        "uptime_seconds": max(0, int(time.time() - psutil.boot_time())),
    }


def report():
    body = json.dumps(collect_metrics()).encode("utf-8")
    req = urllib.request.Request(
        BASE_URL + "/api/agent/report",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN},
        method="POST",
    )
    # Default TLS certificate verification remains enabled.
    with urllib.request.urlopen(req, timeout=20) as response:
        return response.status, response.read().decode("utf-8", "replace")


def main():
    if not BASE_URL.startswith("https://") and not BASE_URL.startswith("http://127.0.0.1"):
        raise SystemExit("Set INFRAWATCH_URL to your HTTPS website URL (or localhost for testing).")
    if len(TOKEN) < 32:
        raise SystemExit("Set INFRAWATCH_TOKEN to the one-time enrollment token.")
    print("InfraWatch agent started. Press Ctrl+C to stop.")
    while True:
        try:
            status, message = report()
            print(f"Report accepted ({status}): {message}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"Report failed; will retry: {exc}")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
