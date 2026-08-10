# Nova — Terminal AI Companion

A terminal-based AI assistant for Linux with persistent memory, habit detection,
and real tool-calling (system info, file ops, web search) — powered by Groq.

Unlike a stateless chatbot, Nova remembers facts about you across sessions and
notices usage patterns (e.g. "you usually check the weather on Tuesday
afternoons") using a local SQLite database. No data leaves your machine except
API calls to Groq (for the LLM) and Tavily (for web search). When voice mode
is enabled, spoken commands are also sent to Google's speech-recognition
service for transcription.

## Features

- **Persistent memory** — facts about you (preferences, projects, routines) are
  saved locally and recalled in future sessions
- **Habit detection** — tracks which tools you use and when, surfaces patterns
- **Routine prediction** — learns ordered sequences of actions you repeat and
  offers to run them for you (see below)
- **Ambient daemon** — an optional background process that notices things
  (low battery, crash loops) and speaks up on its own (see below)
- **Tool calling** — the model decides when to check the date, disk space,
  memory usage, kill a process, create a folder, open VS Code, or search the web
- **Hands-free voice mode** — speak commands through your microphone and hear
  every reply aloud (`--voice` flag; new)
- **CLI introspection** — inspect or wipe what Nova remembers at any time

## Requirements

- Linux (tested on Ubuntu/Mint) — also runs on Android via Termux, see below
- Python 3.10+
- A free [Groq API key](https://console.groq.com) (LLM)
- A free [Tavily API key](https://tavily.com) (web search — optional, only
  needed if you want the `web_search` tool to work)

## Setup

```bash
git clone https://github.com/this-is-abijith/nova.git
cd nova

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

For microphone input on Debian/Ubuntu, install PortAudio first, then reinstall
the Python requirements:

```bash
sudo apt install portaudio19-dev python3-pyaudio
pip install -r requirements.txt
```

Set your API keys (add to `~/.bashrc` to persist across terminal sessions):

```bash
echo 'export GROQ_API_KEY="your-groq-key"' >> ~/.bashrc
echo 'export TAVILY_API_KEY="your-tavily-key"' >> ~/.bashrc
source ~/.bashrc
```

See `.env.example` for the full list of expected keys.

## Usage

```bash
python3 main.py                # text mode
python3 main.py --voice        # hands-free microphone input + spoken replies
python3 main.py --memory       # view everything Nova remembers, incl. routines
python3 main.py --forget <key> # delete one remembered fact
python3 main.py --reset        # wipe all memory (asks for confirmation)
python3 main.py --daemon       # run the ambient background watcher
```

### Run it from anywhere

Make a global `nova` command:

```bash
cat > nova << 'EOF'
#!/bin/bash
source /path/to/nova/venv/bin/activate
python3 /path/to/nova/main.py "$@"
EOF
chmod +x nova
sudo mv nova /usr/local/bin/nova
```

Then just type `nova` from any terminal.

### Voice mode

Run `python3 main.py --voice` and speak naturally after Nova says it is ready.
Each phrase is transcribed, then follows the same tool-calling flow as a typed
message: for example, “what is using my memory?” or “create a folder called
notes.” Nova speaks the resulting reply. Say **“exit”** or **“quit”**, or press
`Ctrl+C`, to end the session.

Voice input needs a working default microphone and internet access for
transcription. It uses Google's public speech-recognition service; the spoken
audio is not stored in Nova's local SQLite database, although its transcript is
handled like any other chat message and is logged locally.

## Project structure

```
main.py       # conversation loop, tool-calling orchestration, retry/safety logic
tools.py      # tool implementations (system, filesystem, web search, memory)
memory.py     # SQLite persistence layer (facts, episodes, habits, routines)
voice.py      # microphone capture and speech-to-text transcription
sensors.py    # polls battery / CPU / crash-loop state, used by the daemon
triggers.py   # cooldown logic + message templates for ambient nudges
daemon.py     # the ambient background loop
tts.py        # text-to-speech replies used by voice mode
config.py     # model choice, name, tunables — edit this to customize
```

## Ambient daemon

Normal Nova only acts when you type something. The daemon is a separate
background process — run it in its own terminal and leave it running:

```bash
python3 main.py --daemon
```

It polls every 60 seconds and watches for:

| Signal | Trigger | Cooldown |
|---|---|---|
| Low battery | Under 15%, not charging | 1 hour |
| Sustained high CPU | 90%+ for 3 checks in a row | 30 min |
| Crash loop | Same process restarting 3+ times in 5 min | 10 min |

When something fires, it sends a desktop notification immediately (if
`notify-send` is installed) and queues the message so it's mentioned in
Nova's greeting next time you open a normal chat session. Nothing leaves your
machine — the daemon only reads local system stats.

## Routine prediction

Basic habit detection notices single facts like *"you use web_search on
Tuesdays."* Routine prediction goes further: it groups your tool calls into
sessions (a gap of more than 10 minutes starts a new session) and looks for
**ordered sequences** you repeat at the same time of week.

Example: if you regularly run `kill_process` → `open_in_vscode` →
`get_disk_usage` in that order on Monday mornings, three or more times, Nova
learns it as one routine and later offers:

> "You usually run [kill_process -> open_in_vscode -> get_disk_usage] around
> this time — want me to kick that off?"

Needs real usage history to build up (3+ repeats minimum, configurable via
`MIN_HABIT_OCCURRENCES` in `config.py`) — won't show anything on a fresh
install. Check anytime with `python3 main.py --memory`.

## Customizing

- Rename the assistant: change `NAME` in `config.py`
- Swap the model: change `MODEL` in `config.py` (must support tool calling —
  see [Groq's model list](https://console.groq.com/docs/models))
- Add a new tool: write the function in `tools.py`, add its schema to
  `TOOLS_SCHEMA`, register it in `TOOL_FUNCTIONS`

## Running on Android via Termux

Yes, this works. [Termux](https://termux.dev) is a real Linux-style terminal
for Android — Nova's text mode (and most of the daemon) runs fine on it.

```bash
pkg update && pkg upgrade
pkg install python git termux-api

git clone https://github.com/this-is-abijith/nova.git
cd nova
pip install -r requirements.txt
```

Also install the **Termux:API** companion app from F-Droid or Play Store
(separate app, not just the package) — Android blocks direct hardware access,
so battery/notifications go through this bridge instead. Set your API keys
the same way as above, then `python3 main.py` — text mode works exactly as on
desktop Linux.

**Differences on Android:**
- **Voice output**: `pyttsx3`/`espeak` isn't reliable on Android. Skip
  `--voice`, or swap `tts.py` to shell out to `termux-tts-speak "$text"`
  instead (built into Termux:API).
- **Battery sensor**: `psutil.sensors_battery()` often returns `None` on
  Android. For the daemon's battery check to work, swap `check_battery()` in
  `sensors.py` to call `termux-battery-status` instead.
- **Notifications**: `notify-send` doesn't exist on Android. Swap
  `notify_desktop()` in `daemon.py` to call `termux-notification --title Nova
  --content "$msg"` instead.
- **Keep the daemon alive**: Android kills background processes aggressively.
  Run `termux-wake-lock` before `--daemon`, and consider the `Termux:Boot`
  app if you want it to survive reboots.
- **Process listing**: Android sandboxing limits what
  `psutil.process_iter()` can see, so crash-loop detection is less reliable
  than on desktop — battery and CPU checks are more dependable on Termux.

Everything else (memory, tool-calling, web search) works identically, since
it's all pure Python + API calls.

## Known limitations

- Requires an internet connection (Groq + Tavily are both hosted APIs)
- Voice transcription requires a working microphone, PortAudio/PyAudio, and an
  internet connection to Google's speech-recognition service
- Tool-calling reliability depends on the underlying model; `openai/gpt-oss-120b`
  on Groq has proven solid in testing

## License

MIT — do whatever you want with it.