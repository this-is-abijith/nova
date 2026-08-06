"""Decides whether an ambient event should actually become a spoken/queued
nudge (cooldowns prevent spam), and composes the message text."""

from datetime import datetime
import memory

COOLDOWNS = {
    "battery_low": 3600,
    "high_cpu": 1800,
    "proc_repeated_crash": 600,
}

TEMPLATES = {
    "battery_low": lambda p: f"Battery's at {p.get('percent')}%, Sir — might want to plug in.",
    "high_cpu": lambda p: "CPU's been pegged for a while, Sir — want me to check what's eating it?",
    "proc_repeated_crash": lambda p: f"Sir, '{p.get('name')}' has crashed and restarted repeatedly — might be worth a look.",
}


def should_fire(kind: str) -> bool:
    last = memory.last_event_time(kind)
    if last is None:
        return True
    return (datetime.now() - last).total_seconds() > COOLDOWNS.get(kind, 1800)


def compose_nudge(kind: str, payload: dict) -> str:
    template = TEMPLATES.get(kind)
    if template:
        return template(payload)
    return f"Sir, heads up: {kind}"
