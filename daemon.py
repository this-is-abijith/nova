"""Background watcher: polls sensors, fires nudges through the trigger engine,
and queues them for delivery next time the interactive session opens (or via
a desktop notification immediately). Run with: python3 main.py --daemon
"""

import time
import shutil
import subprocess

import memory
import sensors
import triggers


def notify_desktop(message: str):
    """Best-effort native Linux desktop notification. Silently no-ops if
    notify-send isn't installed - stays dependency-free."""
    if shutil.which("notify-send"):
        try:
            subprocess.Popen(["notify-send", "Nova", message])
        except Exception:
            pass


def run_daemon(poll_seconds: int = 60):
    memory.init_db()
    print(f"Nova daemon running (polling every {poll_seconds}s). Ctrl+C to stop.")
    try:
        while True:
            for check in sensors.ALL_SENSORS:
                event = check()
                if event and triggers.should_fire(event["kind"]):
                    memory.log_event(event["kind"], event["payload"])
                    msg = triggers.compose_nudge(event["kind"], event["payload"])
                    memory.queue_nudge(msg)
                    notify_desktop(msg)
                    print(f"(nudge queued: {msg})")
            # periodically refresh routine/habit detection so it stays current
            memory.detect_habits()
            memory.detect_routines()
            time.sleep(poll_seconds)
    except KeyboardInterrupt:
        print("\nDaemon stopped.")


if __name__ == "__main__":
    run_daemon()
