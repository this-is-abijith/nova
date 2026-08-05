# Nova — Terminal AI Companion

A terminal-based AI assistant for Linux with persistent memory, habit detection,
and real tool-calling (system info, file ops, web search) — powered by Groq.

Unlike a stateless chatbot, Nova remembers facts about you across sessions and
notices usage patterns (e.g. "you usually check the weather on Tuesday
afternoons") using a local SQLite database. No data leaves your machine except
API calls to Groq (for the LLM) and Tavily (for web search).

## Features

- **Persistent memory** — facts about you (preferences, projects, routines) are
  saved locally and recalled in future sessions
- **Habit detection** — tracks which tools you use and when, surfaces patterns
- **Tool calling** — the model decides when to check the date, disk space,
  memory usage, kill a process, create a folder, open VS Code, or search the web
- **Voice output** — optional text-to-speech replies (`--voice` flag)
- **CLI introspection** — inspect or wipe what Nova remembers at any time

## Requirements

- Linux (tested on Ubuntu/Mint)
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
python3 main.py --voice        # spoken replies
python3 main.py --memory       # view everything Nova remembers
python3 main.py --forget <key> # delete one remembered fact
python3 main.py --reset        # wipe all memory (asks for confirmation)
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

## Project structure

```
main.py       # conversation loop, tool-calling orchestration, retry/safety logic
tools.py      # tool implementations (system, filesystem, web search, memory)
memory.py     # SQLite persistence layer (facts, episodes, habit detection)
tts.py        # text-to-speech output
config.py     # model choice, name, tunables — edit this to customize
```

## Customizing

- Rename the assistant: change `NAME` in `config.py`
- Swap the model: change `MODEL` in `config.py` (must support tool calling —
  see [Groq's model list](https://console.groq.com/docs/models))
- Add a new tool: write the function in `tools.py`, add its schema to
  `TOOLS_SCHEMA`, register it in `TOOL_FUNCTIONS`

## Known limitations

- Requires an internet connection (Groq + Tavily are both hosted APIs)
- No voice **input** yet — text and `--voice` (output only) for now
- Tool-calling reliability depends on the underlying model; `openai/gpt-oss-120b`
  on Groq has proven solid in testing

## License

MIT — do whatever you want with it.
