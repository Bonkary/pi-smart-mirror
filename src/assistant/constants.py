import os
from pathlib import Path
from dataclasses import dataclass
from dotenv import load_dotenv
import json

load_dotenv(Path(__file__).parent / '.env')

@dataclass
class UserConfigOptions:
    Weather = 'weather'

@dataclass
class Dirs:
    Base = Path(__file__).parent
    Data = Base / 'data'

@dataclass
class Files:
    History = Dirs.Data / "chat_history.json"
    Selfie = Path("./selfie.jpg")
    ActionPhrases = Dirs.Data / 'action_phrases.json'
    Dialog = Dirs.Data / 'dialog.json'
    Config = Dirs.Data / 'user_config.json'
    SystemPrompt = Dirs.Data / 'system_prompt.txt'

@dataclass
class Limits:
    MaxHistory = 20
    MaxImageSide = 1000  # longest side, in px, of photos sent to Claude (a 1280x720 webcam photo becomes 1000x563, ~750 tokens)

   
@dataclass
class AudioConfig:
    Rate: int = 16000  # speech recognition works on 16 kHz mono
    Chunk: int = 1024  # frames per read, ~64 ms
    CalibrateChunks: int = 16  # ~1 s of room noise sets the speech threshold
    MinThreshold: int = 300  # floor on the speech threshold (int16 RMS)
    EndSilenceChunks: int = 20  # ~1.3 s of quiet ends a phrase
    ContinueRatio: float = 0.5  # mid-phrase, volume above this fraction of the threshold still counts as speech
    PreRollChunks: int = 5  # audio kept from just before speech starts
    DeviceName: str = "USB"  # part of the webcam mic's name (see `python -m sounddevice`); "" uses the system default


@dataclass
class VoiceConfig:
    Default: str = "en-US-Chirp3-HD-Kore"  # used when user_config.json has no voice; any Google Cloud voice name works
    GoogleUrl: str = "https://texttospeech.googleapis.com/v1/text:synthesize"
    Timeout: int = 15  # seconds without an answer before trying the next voice
    PieceLength: int = 400  # longest piece of a reply, in characters, to request at once
    MaxDownloads: int = 4  # pieces requested at the same time


@dataclass
class CameraConfig:
    Device: str | int | None = None  # None finds the first USB webcam; or set an index (0) or a path like /dev/video0
    Width: int = 1280
    Height: int = 720
    WarmupSeconds: float = 1.0  # webcams need a moment for auto-exposure, or the photo comes out dark
    Timeout: float = 5.0  # seconds before a stalled webcam counts as a failed photo

