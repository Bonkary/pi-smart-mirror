from constants import *
import collections
import queue
import pygame
import ai
import numpy as np
from dotenv import load_dotenv
import speech_recognition as sr
import string
import subprocess
import time
from pyt2s.services import streamlabs
from config import UserConfig, ModelConfig
import audio
from random import randrange

load_dotenv(Path(__file__).parent / '.env')

if __name__ == "__main__":
    print("Setting up audio...")
    recognizer = sr.Recognizer()
    stream = audio.open_mic()
    print("Setting up camera...")
    camera = ai.open_camera()  # None if no camera is connected; the chatbot still works
    response = ""

    # Sample the room for the first second to set the speech threshold
    ambient = []
    for _ in range(AudioConfig.CalibrateChunks):
        samples = np.frombuffer(audio.CHUNKS.get(), dtype=np.int16)
        ambient.append(np.sqrt(np.mean(samples.astype(np.float32) ** 2)))
    threshold = max(AudioConfig.MinThreshold, 3 * float(np.mean(ambient)))

    try:
        print("\nAssistant ready...")
        utterance = []
        silentChunks = 0
        preRoll = collections.deque(maxlen=AudioConfig.PreRollChunks)
        conversationUntil = 0.0  # until this time, no wake word is needed
        conversationActive = False  # whether the current utterance started inside that window
        awaitingPlaybackEnd = False  # a response is playing; start the follow-up window once it ends
        while True:
            try:
                data = audio.CHUNKS.get(timeout=0.05)

                # ignore the mic while the mirror is talking so it doesn't answer itself
                if pygame.mixer.get_busy():
                    utterance, silentChunks = [], 0
                    preRoll.clear()
                    continue

                # the response just finished playing, so start the follow-up window now
                if awaitingPlaybackEnd:
                    conversationUntil = time.monotonic() + ModelConfig.Timings.PostWakeListen
                    awaitingPlaybackEnd = False

                samples = np.frombuffer(data, dtype=np.int16)
                level = np.sqrt(np.mean(samples.astype(np.float32) ** 2))

                # once speaking, only a drop well below the threshold counts as a pause
                if level > threshold or (utterance and level > threshold * AudioConfig.ContinueRatio):
                    if not utterance:
                        utterance.extend(preRoll)  # keep the start of the first word
                        conversationActive = time.monotonic() < conversationUntil
                    utterance.append(data)
                    silentChunks = 0
                    
                elif utterance:
                    utterance.append(data)
                    silentChunks += 1
                    if silentChunks >= AudioConfig.EndSilenceChunks:
                        newAudio = sr.AudioData(b"".join(utterance), AudioConfig.Rate, 2)  # 16-bit mono
                        try:
                            text = recognizer.recognize_google(newAudio).strip()
                        except sr.UnknownValueError:
                            text = ""  # speech wasn't intelligible
                        except sr.RequestError as err:
                            print(f"Speech recognition request failed: {err}")
                            text = ""
                        
                        # THIS IS WHERE THE REAL MAGIC HAPPENS
                        # an empty transcript (noise / unintelligible) never goes to the AI, even mid-conversation
                        if text and (ai.is_awakened(text) or conversationActive):
                            action = ai.determine_action(text)
                            match action:
                                case ModelConfig.Actions.Photo:
                                    if camera is None:
                                        camera = ai.open_camera()  # it may have been plugged in since startup
                                    if camera is None:
                                        randIndex = randrange(len(ModelConfig.PresetDialog.NoCamera))
                                        response = ModelConfig.PresetDialog.NoCamera[randIndex]
                                    elif ai.take_photo(camera):
                                        if 'weather' in text.lower():
                                            weatherInfo = ai.get_weather()
                                            if weatherInfo:
                                                prefix = f"({weatherInfo}) You need this weather data for this message. Only respond to: "
                                                text = prefix + text
                                        response = ai.send_message(text, image=True)
                                    else:
                                        randIndex = randrange(len(ModelConfig.PresetDialog.FailedPhoto))
                                        response = ModelConfig.PresetDialog.FailedPhoto[randIndex]
                                
                                case ModelConfig.Actions.Conversation:
                                    response = ai.send_message(text)
                                
                                # case ModelConfig.Actions.Weather:
                                #     weatherInfo = ai.get_weather()
                                #     if weatherInfo:
                                #         response = ai.describe_weather(weatherInfo)
                                #     else:
                                #         response = "Sorry, I can't seem to get the weather right now."
                                    
                            if response:
                                ai.play_response(response)
                                awaitingPlaybackEnd = True
                            
                        utterance, silentChunks = [], 0
                        preRoll.clear()
                        
                else:
                    preRoll.append(data)
                    
            except queue.Empty:
                pass  # nothing new from the mic; other work can go here
    
    finally:
        stream.stop()
        stream.close()
        ai.close_camera(camera)
