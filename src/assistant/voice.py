import base64
import json
import os
import re
import textwrap
from concurrent.futures import ThreadPoolExecutor
import requests
from pyt2s.services import streamlabs
from constants import Files, VoiceConfig

def get_voice() -> str:
    """The user's chosen voice. Read from the config file every time, so a change applies to the next reply."""
    try:
        name = json.loads(Files.Config.read_text())["voice"]["name"]
    except (OSError, ValueError, KeyError, TypeError):
        return VoiceConfig.Default
    return name if isinstance(name, str) and name else VoiceConfig.Default

def _split_text(text: str) -> list[str]:
    """Break text into sentences, joining short neighbors and breaking up any that run past VoiceConfig.PieceLength."""
    pieces = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        for part in textwrap.wrap(sentence, VoiceConfig.PieceLength):
            if pieces and len(pieces[-1]) + len(part) < VoiceConfig.PieceLength:
                pieces[-1] += " " + part
            else:
                pieces.append(part)
    return pieces

def _google_speech(piece: str, voice_name: str) -> bytes:
    """MP3 of one piece from Google Cloud Text-to-Speech."""
    resp = requests.post(
        VoiceConfig.GoogleUrl,
        headers={"X-Goog-Api-Key": os.getenv("GOOGLE_TTS_API_KEY")},
        json={
            "input": {"text": piece},
            "voice": {"languageCode": "-".join(voice_name.split("-")[:2]), "name": voice_name},  # "en-US" from "en-US-Chirp3-HD-..."
            "audioConfig": {"audioEncoding": "MP3"},
        },
        timeout=VoiceConfig.Timeout,
    )
    if not resp.ok:
        try:
            reason = resp.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            reason = resp.text[:200]
        raise RuntimeError(f"Google error {resp.status_code}: {reason}")
    return base64.b64decode(resp.json()["audioContent"])

def make_speech(text: str) -> bytes | None:
    """MP3 of text in the user's voice, else the default voice, else the old Streamlabs voice. None if all fail."""
    pieces = _split_text(text)
    if not pieces:
        return None
    if os.getenv("GOOGLE_TTS_API_KEY"):
        for voiceName in dict.fromkeys([get_voice(), VoiceConfig.Default]):  # skips the repeat when they're the same
            try:
                # pieces are fetched side by side; MP3s joined in order play as one clip
                with ThreadPoolExecutor(VoiceConfig.MaxDownloads) as pool:
                    return b"".join(pool.map(lambda piece: _google_speech(piece, voiceName), pieces))
            except Exception as err:
                print(f"Voice '{voiceName}' failed: {err}")
    else:
        print("GOOGLE_TTS_API_KEY isn't set in .env, using the backup voice")
    try:
        return b"".join(streamlabs.requestTTS(piece, streamlabs.Voice.Kendra) for piece in pieces) or None
    except Exception as err:
        print(f"Backup voice failed: {err!r}")
        return None
