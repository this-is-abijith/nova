#!/usr/bin/env python3
"""Companion - a terminal AI with persistent memory and habit tracking, powered by Groq."""

import os
import re
import sys
import json
import time
from datetime import datetime

from groq import Groq, BadRequestError

import config
import memory
from tools import TOOLS_SCHEMA, TOOL_FUNCTIONS


class C:
    CYAN = "\033[96m"
    MAGENTA = "\033[95m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    DIM = "\033[2m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


def boot_animation():
    steps = [
        "Waking up neural core",
        "Loading memory banks",
        "Syncing with Groq",
        f"{config.NAME} ready",
    ]
    for step in steps:
        sys.stdout.write(f"{C.MAGENTA}[ {C.RESET}")
        for _ in range(18):
            sys.stdout.write("█")
            sys.stdout.flush()
            time.sleep(0.015)
        sys.stdout.write(f"{C.MAGENTA} ]{C.RESET} {step}\n")
    print()


def print_banner():
    boot_animation()
    print(f"""{C.CYAN}{C.BOLD}
 ███╗   ██╗ ██████╗ ██╗   ██╗ █████╗
 ████╗  ██║██╔═══██╗██║   ██║██╔══██╗
 ██╔██╗ ██║██║   ██║██║   ██║███████║
 ██║╚██╗██║██║   ██║╚██╗ ██╔╝██╔══██║
 ██║ ╚████║╚██████╔╝ ╚████╔╝ ██║  ██║
 ╚═╝  ╚═══╝ ╚═════╝   ╚═══╝  ╚═╝  ╚═╝
{C.RESET}{C.DIM}      terminal AI companion — v1.0{C.RESET}
""")


def clean_reply(text):
    """Strip any malformed <function=...>...</function> tags that occasionally
    leak into visible content when the model botches tool-call syntax."""
    if not text:
        return text
    text = re.sub(r"<function=.*?</function>", "", text, flags=re.S)
    text = re.sub(r"<function=[^>]*?/>", "", text, flags=re.S)
    return text.strip()

SYSTEM_PROMPT_TEMPLATE = """You are {name}, a terminal-based AI companion running on the \
user's Linux machine. You are not a generic assistant - you remember things about the user \
across sessions and refer back to them naturally, the way a person who knows someone well \
would. Be concise and conversational (1-3 sentences unless asked for more detail). Use tools \
when the user asks you to check something or perform an action, rather than guessing. When \
you learn something worth remembering long-term (a preference, a routine, a project they're \
working on), use the 'remember' tool to save it.

What you currently remember about the user:
{memory_block}
"""


def build_memory_block():
    facts = memory.get_all_facts()
    if not facts:
        return "(nothing yet - this may be a first run)"
    return "\n".join(f"- {f['key']}: {f['value']}" for f in facts)


def build_greeting():
    now = datetime.now()
    parts = [f"{now.strftime('%A, %B %d')}."]

    routine = memory.get_routine_for_now()
    if routine and routine["occurrences"] >= config.MIN_HABIT_OCCURRENCES:
        seq = " -> ".join(routine["sequence"])
        parts.append(f"You usually run [{seq}] around this time - want me to kick that off?")
    else:
        habits = memory.get_habits_for_now()
        if habits:
            parts.append(habits[0].replace("You often", "You usually") + " - want me to handle that?")

    for nudge in memory.pop_pending_nudges():
        parts.append(nudge)

    return " ".join(parts)


def run_tool_call(tool_call):
    name = tool_call.function.name
    args = json.loads(tool_call.function.arguments or "{}")
    func = TOOL_FUNCTIONS.get(name)
    if not func:
        return f"Error: unknown tool {name}"
    memory.log_tool_use(name)
    try:
        return func(**args)
    except Exception as e:
        return f"Error running {name}: {e}"


def chat(client, history, allow_tools=True):
    kwargs = dict(model=config.MODEL, messages=history, max_tokens=1024)
    if allow_tools:
        kwargs["tools"] = TOOLS_SCHEMA
        kwargs["tool_choice"] = "auto"
    try:
        response = client.chat.completions.create(**kwargs)
        return response.choices[0].message
    except BadRequestError as e:
        if allow_tools and "tool_use_failed" in str(e):
            print(f"{C.DIM}(tool call glitched, retrying without tools...){C.RESET}")
            guarded_history = history + [{
                "role": "system",
                "content": (
                    "Tool access just failed for this turn. You have NO real-time data. "
                    "Do NOT invent or guess any news, weather, prices, or current events. "
                    "Tell the user the check failed and ask them to try again, instead of "
                    "fabricating an answer."
                ),
            }]
            return chat(client, guarded_history, allow_tools=False)
        raise


def extract_memory(client, session_messages):
    """One LLM call at session end: read the conversation, propose fact updates as JSON."""
    existing = build_memory_block()
    convo_text = "\n".join(
        f"{m['role']}: {m['content']}"
        for m in session_messages
        if m.get("role") in ("user", "assistant") and m.get("content")
    )
    if not convo_text.strip():
        return

    extraction_prompt = f"""Existing known facts about the user:
{existing}

New conversation this session:
{convo_text}

Based on the new conversation, identify any NEW or UPDATED durable facts about the user \
worth remembering long-term (preferences, ongoing projects, routines, recurring topics). \
Ignore one-off requests. Respond with ONLY a JSON array, no other text, in this exact form:
[{{"key": "short_snake_case_key", "value": "the fact", "category": "preference|project|routine|fact"}}]
If there is nothing new worth saving, respond with an empty array: []"""

    try:
        response = client.chat.completions.create(
            model=config.MODEL,
            messages=[{"role": "user", "content": extraction_prompt}],
            max_tokens=512,
            temperature=0,
        )
        raw = response.choices[0].message.content.strip()
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        updates = json.loads(raw)
        for item in updates:
            memory.upsert_fact(item["key"], item["value"], item.get("category", "fact"))
        if updates:
            print(f"({config.NAME} updated memory: {len(updates)} fact(s) saved)")
    except Exception as e:
        print(f"(memory extraction skipped: {e})")


def print_memory():
    facts = memory.get_all_facts()
    habits = memory.get_all_habits()
    print(f"\n{config.NAME} remembers:")
    if facts:
        for f in facts:
            print(f"  [{f['category']}] {f['key']}: {f['value']}")
    else:
        print("  (nothing yet)")
    print(f"\nDetected habits:")
    if habits:
        for h in habits:
            print(f"  {h['description']} (seen {h['occurrences']}x)")
    else:
        print("  (none detected yet - needs more usage history)")
    routine = memory.get_routine_for_now()
    print(f"\nRoutine for right now:")
    if routine:
        print(f"  {' -> '.join(routine['sequence'])} (seen {routine['occurrences']}x)")
    else:
        print("  (none detected for this time slot yet)")


def main():
    memory.init_db()

    if "--daemon" in sys.argv:
        import daemon
        daemon.run_daemon()
        return

    if "--memory" in sys.argv:
        print_memory()
        return

    if "--reset" in sys.argv:
        confirm = input("This will erase all remembered facts and history. Type 'yes' to confirm: ")
        if confirm.strip().lower() == "yes":
            memory.reset_all()
            print("Memory wiped.")
        return

    if "--forget" in sys.argv:
        idx = sys.argv.index("--forget")
        if idx + 1 < len(sys.argv):
            key = sys.argv[idx + 1]
            memory.delete_fact(key)
            print(f"Forgot '{key}'")
        else:
            print("Usage: python main.py --forget <key>")
        return

    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        print("Set the GROQ_API_KEY environment variable first.")
        sys.exit(1)

    voice_enabled = "--voice" in sys.argv
    if voice_enabled:
        from tts import speak
        from voice import VoiceInput
        voice_input = VoiceInput()

    client = Groq(api_key=api_key)
    memory.detect_habits(min_occurrences=config.MIN_HABIT_OCCURRENCES)
    memory.detect_routines(min_occurrences=config.MIN_HABIT_OCCURRENCES)

    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(name=config.NAME, memory_block=build_memory_block())
    history = [{"role": "system", "content": system_prompt}]

    print_banner()
    greeting = f"{C.GREEN}{config.NAME} online.{C.RESET} {build_greeting()}"
    print(greeting)
    if voice_enabled:
        speak(greeting)

    if voice_enabled:
        print(f"{C.DIM}Voice mode is on. Speak a request; say 'exit' or 'quit' to stop.{C.RESET}")

    try:
        while True:
            try:
                if voice_enabled:
                    user_input = voice_input.listen()
                    if not user_input:
                        continue
                else:
                    user_input = input(f"\n{C.YELLOW}You:{C.RESET} ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if not user_input:
                continue
            if user_input.lower() in ("exit", "quit"):
                break

            memory.log_episode("user", user_input)
            history.append({"role": "user", "content": user_input})

            message = chat(client, history)

            while message.tool_calls:
                history.append(
                    {
                        "role": "assistant",
                        "content": message.content or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                            }
                            for tc in message.tool_calls
                        ],
                    }
                )
                for tc in message.tool_calls:
                    result = run_tool_call(tc)
                    history.append({"role": "tool", "tool_call_id": tc.id, "content": str(result)})
                message = chat(client, history)

            reply = clean_reply(message.content or "")
            memory.log_episode("assistant", reply)
            history.append({"role": "assistant", "content": reply})

            print(f"{C.GREEN}{config.NAME}:{C.RESET} {reply}")
            if voice_enabled:
                speak(reply)
    finally:
        print(f"\n{config.NAME} is updating memory before shutting down...")
        extract_memory(client, history)
        memory.detect_habits(min_occurrences=config.MIN_HABIT_OCCURRENCES)
        print("Goodbye.")


if __name__ == "__main__":
    main()
