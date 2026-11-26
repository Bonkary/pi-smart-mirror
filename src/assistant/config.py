from dataclasses import dataclass
from constants import Files, UserConfigOptions
import json
import os
from dotenv import load_dotenv

load_dotenv()

@dataclass
class UserConfig:
    @dataclass
    class Weather:
        _Data = json.loads(Files.Config.read_text())[UserConfigOptions.Weather]
        City = _Data['city']
        Units = _Data['units']

@dataclass
class ModelConfig:
    Model = os.getenv("ANTHROPIC_MODEL")
    SystemPrompt = Files.SystemPrompt.read_text() + f"\nYou are located in {UserConfig.Weather.City}"
    WakeWords = json.loads(Files.ActionPhrases.read_text())['wake']
    MaxTokens = 1024
    
    @dataclass
    class PresetDialog:
        CheckingOut = json.loads(Files.Dialog.read_text())["checking_out"]
        FailedPhoto = json.loads(Files.Dialog.read_text())['failed_photo']
        NoCamera = json.loads(Files.Dialog.read_text())['no_camera']

    @dataclass
    class ActionPhrases:
        _Data = json.loads(Files.ActionPhrases.read_text())
        TakePhoto = _Data["photo"]
        Weather = _Data["weather"]

    @dataclass
    class Timings:
        PostWakeListen = 7

    @dataclass
    class Actions:
        Photo = "photo",
        Weather = "weather"
        Conversation = "conversation"

