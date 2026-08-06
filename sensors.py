"""Lightweight system sensors polled by daemon.py. Each returns an event
dict {"kind": ..., "payload": {...}} or None. No new dependencies - psutil only,
which is already required by tools.py."""

import time
import psutil

_proc_start_history = {}  # name -> list of recent start timestamps


def check_battery():
    b = psutil.sensors_battery()
    if b and not b.power_plugged and b.percent <= 15:
        return {"kind": "battery_low", "payload": {"percent": b.percent}}
    return None


def check_high_cpu(threshold=90, sustained_checks=3, _state={"count": 0}):
    if psutil.cpu_percent(interval=1) >= threshold:
        _state["count"] += 1
    else:
        _state["count"] = 0
    if _state["count"] >= sustained_checks:
        _state["count"] = 0
        return {"kind": "high_cpu", "payload": {}}
    return None


def check_repeated_crash(window_seconds=300, min_restarts=3):
    """Flag a process name that has (re)started 3+ times within 5 minutes -
    a crash-loop signal. Naive but dependency-free."""
    now = time.time()
    seen_now = set()
    for proc in psutil.process_iter(["name", "create_time"]):
        try:
            name = proc.info["name"]
            started = proc.info["create_time"]
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if name in seen_now:
            continue
        seen_now.add(name)
        history = _proc_start_history.setdefault(name, [])
        if not history or abs(history[-1] - started) > 1:
            history.append(started)
        history[:] = [t for t in history if now - t <= window_seconds]
        if len(history) >= min_restarts:
            _proc_start_history[name] = []  # reset so it doesn't fire every poll
            return {"kind": "proc_repeated_crash", "payload": {"name": name, "restarts": min_restarts}}
    return None


ALL_SENSORS = [check_battery, check_high_cpu, check_repeated_crash]
