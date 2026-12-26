import base64
import io
import json
import os
from anthropic import Anthropic as _Anthropic
from constants import *
from dotenv import load_dotenv
from PIL import Image, ImageOps
from random import randrange
import pygame
import string
from config import UserConfig, ModelConfig
from voice import make_speech
import requests

load_dotenv(Path(__file__).parent / '.env')

type _UserInput = str

def _load_history() -> list[dict]:
    """Recover the saved conversation, or start fresh if there is none or it's unreadable."""
    try:
        saved = json.loads(Files.History.read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(saved, list):
        return []
    saved = saved[-Limits.MaxHistory:]
    # history must start with a user turn
    while saved and saved[0].get("role") != "user":
        del saved[0]
    return saved

def _save_history() -> None:
    """Write history atomically so a power cut can't leave a half-written file."""
    tmp = Files.History.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(HISTORY, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, Files.History)


HISTORY = _load_history()
ANTHROPIC = _Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

def _selfie_block() -> dict:
    """Load the selfie as an API image block, shrunk to fit the API's size limit."""
    with Image.open(Files.Selfie) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        # keeps enough detail for patterns and textures; the API only shrinks images over ~1568 px itself
        img.thumbnail((Limits.MaxImageSide, Limits.MaxImageSide))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.b64encode(buf.getvalue()).decode(),
        },
    }

def send_message(message: str, image: bool = False) -> str:
    # the history only ever holds text; the photo is added to the outgoing request alone
    HISTORY.append({"role": "user", "content": f"[sent a photo] {message}" if image else message})
    messages = HISTORY
    if image:
        messages = HISTORY[:-1] + [{
            "role": "user",
            "content": [_selfie_block(), {"type": "text", "text": message}],
        }]
    try:
        print("Waiting for AI response...")
        response = ANTHROPIC.messages.create(
            model=ModelConfig.Model,
            max_tokens=ModelConfig.MaxTokens,
            system=ModelConfig.SystemPrompt,
            messages=messages,
        )
        
    except Exception:
        HISTORY.pop()  # don't keep a user turn that got no reply
        raise
    
    # the reply can start with a thinking block, so keep only the text blocks
    reply = "".join(block.text for block in response.content if block.type == "text")
    HISTORY.append({"role": "assistant", "content": reply})
    
    # drop the oldest exchange(s) so history always starts with a user turn
    while len(HISTORY) > Limits.MaxHistory:
        del HISTORY[:2]
    _save_history()
    return reply

def is_awakened(text: _UserInput) -> bool:
    if not text:
        return False
    compareText = text.translate(str.maketrans("", "", string.punctuation)).lower()
    if any(phrase in compareText for phrase in ModelConfig.WakeWords):
        return True
    else:
        return False

def _mixer_ready() -> bool:
    """Start the mixer if it isn't running. pygame.init() hides mixer failures, so the real reason is printed here."""
    if pygame.mixer.get_init():
        return True
    try:
        pygame.mixer.init()
        return True
    except pygame.error as err:
        print(f"Can't play audio, no usable output device: {err}")
        return False

def play_checking_out() -> None:
    """Say a "give me a second" line while the AI looks at the photo. Failing here shouldn't stop the reply."""
    if not _mixer_ready():
        return
    try:
        randomIndex = randrange(len(ModelConfig.PresetDialog.CheckingOut))
        ttsData = make_speech(ModelConfig.PresetDialog.CheckingOut[randomIndex])
        if ttsData is None:
            return
        with open("response.mp3", "wb") as f:
            f.write(ttsData)
        pygame.mixer.Sound("response.mp3").play()
    except Exception as err:
        print(err)

def play_response(response: str) -> None:
    """Say the response out loud. With no working speaker it's only printed."""
    print('RESPONSE: ', response)
    if not _mixer_ready():
        return
    ttsData = make_speech(response)
    if ttsData is None:
        return
    with open("response.mp3", "wb") as f:
        f.write(ttsData)
    pygame.mixer.Sound("response.mp3").play()

def determine_action(text: _UserInput) -> str:
    compareText = text.translate(str.maketrans("", "", string.punctuation)).lower()
    
    if any(phrase in compareText for phrase in ModelConfig.ActionPhrases.TakePhoto):
        return ModelConfig.Actions.Photo
    # elif any(phrase in compareText for phrase in ModelConfig.ActionPhrases.Weather):
    #     return ModelConfig.Actions.Weather
    else:
        return ModelConfig.Actions.Conversation
    
def get_weather() -> dict | None:
    url = f"https://wttr.in/{UserConfig.Weather.City}?format=j1"
    try:
        resp = requests.get(url)
        data = resp.json()
        return data['current_condition'][0]
        
    except Exception as err:
        print(err)
        return None
    
def describe_weather(weather: dict) -> dict:
    if UserConfig.Weather.Units == 'imperial':
        feelsLike = weather['FeelsLikeF']
        isActually = weather["temp_F"]
    else:
        feelsLike = weather['FeelsLikeC']
        isActually = weather["temp_C"]
        
    humidity = weather['humidity']
    description = weather['weatherDesc'][0]['value']
    visibilityMiles = int(weather['visibilityMiles'])
    windSpeed = int(weather['windspeedMiles'])
    
    response = [
        f"Today will be {description}.",
        f"It will be {isActually} degrees but will feel like {feelsLike}",
        f"with {humidity} percent humidity."
    ]
    
    if windSpeed > 10:
        response.append(f"It may be a bit windier today at {windSpeed} miles per hour.")
    
    if visibilityMiles < 2:
        response.append(f"Be careful today as you wont be able to see past {visibilityMiles} miles.") 
    
    return " ".join(response)


    
    
    
    
    
    
    
    
    
    
    