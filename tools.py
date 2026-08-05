"""Tool implementations for the companion, exposed to the LLM via function calling."""

import os
import re
import json
import shutil
import subprocess
import platform
import urllib.parse
import urllib.request
from datetime import datetime

import psutil

import memory


# --- System / filesystem tools ---

def get_datetime():
    now = datetime.now()
    return now.strftime("It's %A, %B %d, %Y, %I:%M %p")


def get_disk_usage(path: str = "/"):
    total, used, free = shutil.disk_usage(path)
    gb = 1024 ** 3
    return (
        f"Total: {total / gb:.1f} GB, Used: {used / gb:.1f} GB, "
        f"Free: {free / gb:.1f} GB ({free / total * 100:.0f}% free)"
    )


def get_memory_usage():
    mem = psutil.virtual_memory()
    gb = 1024 ** 3
    return f"{mem.available / gb:.1f} GB available out of {mem.total / gb:.1f} GB total ({mem.percent}% used)"


def get_system_info():
    return (
        f"OS: {platform.system()} {platform.release()}, "
        f"Machine: {platform.machine()}, "
        f"Processor: {platform.processor() or 'unknown'}"
    )


def create_folder(path: str):
    expanded = os.path.expanduser(path)
    os.makedirs(expanded, exist_ok=True)
    return f"Created folder at {expanded}"


def open_in_vscode(path: str):
    expanded = os.path.expanduser(path)
    if not os.path.exists(expanded):
        return f"Path {expanded} does not exist"
    subprocess.Popen(["code", expanded])
    return f"Opened {expanded} in VS Code"


def kill_process(name: str):
    killed = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if name.lower() in (proc.info["name"] or "").lower():
                proc.terminate()
                killed.append(f'{proc.info["name"]}({proc.info["pid"]})')
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    if killed:
        return f"Terminated: {', '.join(killed)}"
    return f"No running process found matching '{name}'"


def web_search(query: str):
    """Web search via Tavily API - reliable, built for AI agents, free tier available."""
    api_key = os.environ.get("TAVILY_API_KEY")
    if not api_key:
        return "Web search unavailable: TAVILY_API_KEY not set."
    url = "https://api.tavily.com/search"
    payload = json.dumps({
        "api_key": api_key,
        "query": query,
        "max_results": 3,
        "search_depth": "basic",
    }).encode()
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
    except Exception as e:
        return f"Search failed: {e}"
    results = data.get("results", [])
    if not results:
        return "No results found."
    return " | ".join(f"{r['title']}: {r['content'][:150]}" for r in results)


# --- Memory tools (explicit, user-triggered) ---

def remember(key: str, value: str):
    memory.upsert_fact(key, value, category="preference")
    return f"Got it, I'll remember: {key} = {value}"


def recall(key: str = ""):
    if not key:
        facts = memory.get_all_facts()
        if not facts:
            return "I don't have anything stored about you yet."
        return "; ".join(f"{f['key']}: {f['value']}" for f in facts[:10])
    value = memory.get_fact(key)
    return value if value else f"I don't have anything stored for '{key}'"


def forget(key: str):
    memory.delete_fact(key)
    return f"Forgot what I knew about '{key}'"


# --- Schema for Groq tool calling ---

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "get_datetime",
            "description": "Get the current date and time",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_disk_usage",
            "description": "Get free/used/total disk space",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Path to check, defaults to '/'"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_memory_usage",
            "description": "Get current RAM usage",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_system_info",
            "description": "Get OS, machine architecture, and processor info",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_folder",
            "description": "Create a new folder/directory at the given path",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Folder path, e.g. ~/notes"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_in_vscode",
            "description": "Open a folder or file in VS Code",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Path to open"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "kill_process",
            "description": "Terminate a running process by (partial) name match",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Process name or partial match"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web for current info, news, or events",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Search query"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": "Explicitly save a fact or preference about the user for future sessions (e.g. user says 'remember that I prefer dark mode')",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Short label for the fact, e.g. 'editor_preference'"},
                    "value": {"type": "string", "description": "The fact/preference itself"},
                },
                "required": ["key", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall",
            "description": "Recall a specific stored fact by key, or list everything remembered if no key given",
            "parameters": {
                "type": "object",
                "properties": {"key": {"type": "string", "description": "Fact key to look up, optional"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget",
            "description": "Delete a stored fact by key when the user asks to forget something",
            "parameters": {
                "type": "object",
                "properties": {"key": {"type": "string", "description": "Fact key to delete"}},
                "required": ["key"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "get_datetime": get_datetime,
    "get_disk_usage": get_disk_usage,
    "get_memory_usage": get_memory_usage,
    "get_system_info": get_system_info,
    "create_folder": create_folder,
    "open_in_vscode": open_in_vscode,
    "kill_process": kill_process,
    "web_search": web_search,
    "remember": remember,
    "recall": recall,
    "forget": forget,
}
