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

   
@dataclass
class AudioConfig:
    Rate: int = 16000  # Whisper expects 16 kHz mono
    Chunk: int = 1024  # frames per read, ~64 ms
    CalibrateChunks: int = 16  # ~1 s of room noise sets the speech threshold
    MinThreshold: int = 300  # floor on the speech threshold (int16 RMS)
    EndSilenceChunks: int = 20  # ~1.3 s of quiet ends a phrase
    ContinueRatio: float = 0.5  # mid-phrase, volume above this fraction of the threshold still counts as speech
    PreRollChunks: int = 5  # audio kept from just before speech starts
    
    
