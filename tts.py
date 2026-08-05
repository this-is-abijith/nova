"""Optional text-to-speech output using edge-tts (free, no API key needed)."""

import asyncio
import os
import subprocess
import tempfile

import edge_tts

VOICE = "en-US-AriaNeural"


async def _generate(text: str, out_path: str):
    communicate = edge_tts.Communicate(text, VOICE)
    await communicate.save(out_path)


def _get_player():
    for cmd in (
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"],
        ["mpg123", "-q"],
    ):
        check = subprocess.run(["which", cmd[0]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if check.returncode == 0:
            return cmd
    return None


def speak(text: str):
    if not text.strip():
        return
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        out_path = f.name
    try:
        asyncio.run(_generate(text, out_path))
        player = _get_player()
        if player:
            subprocess.run(player + [out_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            print("(No audio player found - install ffmpeg to hear voice replies)")
    except Exception as e:
        print(f"(Voice output failed: {e})")
    finally:
        if os.path.exists(out_path):
            os.remove(out_path)
