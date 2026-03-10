import json
import queue
import sys
import time
import threading
import datetime
import os
import webbrowser
from vosk import Model, KaldiRecognizer
import pyaudio
import ollama
import pyttsx3

# ------------------ CONFIG ------------------
VOSK_MODEL_PATH = r"D:\COOL PROJECTS\AURA\vosk-model-small-hi-0.22"  # Apna actual path daal de yahan
OLLAMA_MODEL = "llama3.2"  # Tere downloaded wala (3B, ~2GB)

# Emotion keywords for quick detection (model khud bhi samajh lega prompt se)
EMOTION_KEYWORDS = {
    "खुश": "happy", "अच्छा": "happy", "मज़ा": "happy", "हंसी": "happy",
    "उदास": "sad", "दुखी": "sad", "रो": "sad", "अकेला": "sad", "तनाव": "sad",
    "गुस्सा": "angry", "नाराज": "angry", "चिढ़": "angry",
    "डर": "fear", "भय": "fear",
    "प्यार": "love", "मिस": "love"
}

# TTS setup (Hindi voice dhundega)
engine = pyttsx3.init()
engine.setProperty('rate', 170)  # Thoda fast
voices = engine.getProperty('voices')
for voice in voices:
    if "hindi" in voice.name.lower() or "devanagari" in voice.name.lower():
        engine.setProperty('voice', voice.id)
        break

# Conversation history with strong system prompt
messages = [{"role": "system", "content": """तुम मेरा सबसे करीबी दोस्त हो, नाम 'भाई' या 'यार' रख लो। 
बहुत caring, funny, understanding और empathetic हो। मेरी feelings को दिल से feel करो — 
उदास लगूं तो सांत्वना दो, motivate करो, suggestions दो jaise real dost deta hai 😊❤️
Pehle ki saari baatein yaad rakho, conversation ko natural aur connected rakho।
Hamesha full Hindi mein jawab do, thoda slang, emojis aur pyaar se baat karo।
Commands bhi samajh lo aur execute karo jaise:
- Chrome / browser kholna (url ke saath ya bina)
- Alarm lagana (time batao jaise "7 बजे")
- Reminder set karna (jaise "5 मिनट में दवा लेना याद दिलाना")
Aur bhi simple tasks handle kar sakte ho।"""}]

# ------------------ FUNCTIONS ------------------
def detect_emotion(text):
    text_lower = text.lower()
    scores = {"happy":0, "sad":0, "angry":0, "fear":0, "love":0, "neutral":1}
    for word, emo in EMOTION_KEYWORDS.items():
        if word in text_lower:
            scores[emo] += 2 if emo in ["sad", "angry"] else 1  # Negative ko zyada weight
    max_emo = max(scores, key=scores.get)
    if scores[max_emo] <= 1:
        return "neutral"
    return max_emo

def empathetic_prefix(emotion):
    if emotion == "sad":
        return "अरे यार... उदास मत हो ना, मैं हूँ ना तेरे साथ 😔 क्या हुआ? दिल खोल के बता। "
    elif emotion == "angry":
        return "अरे गुस्सा मत कर इतना! साँस ले... अब बताओ क्या हुआ? साथ मिलके solve kar lenge 🔥"
    elif emotion == "happy":
        return "वाह भाई! मूड तो कमाल का है आज 😍 क्या बात है, share kar na!"
    elif emotion == "fear":
        return "डरो मत यार, सब ठीक हो जाएगा। मैं हूँ ना, bata kya tension hai ❤️"
    else:
        return "हां यार, बोल ना... सुन रहा हूँ 😊 "

def execute_command(text):
    text_lower = text.lower()
    if "क्रोम" in text_lower or "ब्राउज़र" in text_lower or "chrome" in text_lower:
        url = "https://www.google.com"
        if "खोल" in text_lower and "to" in text_lower or "पर" in text_lower:
            try:
                url_part = text_lower.split("पर")[-1].strip() or text_lower.split("to")[-1].strip()
                url = f"https://{url_part}.com" if "." not in url_part else f"https://{url_part}"
            except:
                pass
        webbrowser.open(url)
        return "क्रोम खोल दिया यार! एंजॉय कर 😎"
    
    elif "अलार्म" in text_lower:
        try:
            # Simple parsing: "अलार्म 7:30 बजे लगा दो"
            time_part = text_lower.replace("अलार्म", "").replace("लगा", "").replace("दो", "").strip()
            alarm_time = datetime.datetime.strptime(time_part, "%H:%M" if ":" in time_part else "%H बजे")
            now = datetime.datetime.now()
            alarm_dt = datetime.datetime.combine(now.date(), alarm_time.time())
            if alarm_dt < now:
                alarm_dt += datetime.timedelta(days=1)
            delay = (alarm_dt - now).total_seconds()
            threading.Timer(delay, lambda: engine.say("अरे यार उठ! अलार्म बजा है! ⏰")).start()
            return f"अलार्म {time_part} पर सेट कर दिया! सो जा आराम से 😴"
        except:
            return "समय ठीक से समझ नहीं आया भाई, दोबारा बोल 'अलार्म 8 बजे' जैसा।"
    
    elif "रिमाइंडर" in text_lower or "याद दिला" in text_lower:
        # Simple: "5 मिनट में पानी पीना याद दिला"
        try:
            parts = text_lower.split("में")
            delay_min = int(parts[0].strip().split()[-1]) if len(parts) > 1 else 5
            reminder_text = parts[1].strip() if len(parts) > 1 else text_lower
            threading.Timer(delay_min * 60, lambda: engine.say(f"याद दिलाना: {reminder_text} ! ⏰")).start()
            return f"{delay_min} मिनट बाद याद दिला दूंगा! 👍"
        except:
            return "रिमाइंडर ठीक से समझ नहीं आया, बोल '5 मिनट में दवा लेना याद दिला' जैसा।"
    
    return None

# ------------------ VOSK LISTENING ------------------
model = Model(VOSK_MODEL_PATH)
rec = KaldiRecognizer(model, 16000)

q = queue.Queue()

def listen():
    p = pyaudio.PyAudio()
    stream = p.open(format=pyaudio.paInt16, channels=1, rate=16000, input=True, frames_per_buffer=8000)
    stream.start_stream()
    print("सुन रहा हूँ... बोलो (2-3 सेकंड चुप रहो तो प्रोसेस होगा)")
    
    silence_start = None
    while True:
        data = stream.read(4000, exception_on_overflow=False)
        if rec.AcceptWaveform(data):
            result = json.loads(rec.Result())
            text = result.get("text", "").strip()
            if text:
                print("\nतू बोला:", text)
                stream.stop_stream()
                stream.close()
                p.terminate()
                return text
        else:
            partial = json.loads(rec.PartialResult()).get("partial", "").strip()
            if partial:
                silence_start = None
            elif silence_start is None:
                silence_start = time.time()
            elif time.time() - silence_start > 2.5:
                partial_full = json.loads(rec.FinalResult())
                text = partial_full.get("text", "").strip()
                if text:
                    print("\nतू बोला:", text)
                    stream.stop_stream()
                    stream.close()
                    p.terminate()
                    return text
                silence_start = None

# ------------------ MAIN LOOP ------------------
print("Voice Assistant शुरू! बोलो यार...")
while True:
    user_text = listen()
    if not user_text:
        continue
    
    command_result = execute_command(user_text)
    if command_result:
        engine.say(command_result)
        engine.runAndWait()
        continue  # Command handle kiya, next listen
    
    # Emotion + prefix
    emotion = detect_emotion(user_text)
    prefix = empathetic_prefix(emotion)
    
    messages.append({"role": "user", "content": user_text})
    
    # Memory limit: last 12 exchanges + system
    if len(messages) > 13:
        messages = [messages[0]] + messages[-12:]
    
    try:
        response = ollama.chat(model=OLLAMA_MODEL, messages=messages)
        ai_reply = response['message']['content']
        full_reply = prefix + ai_reply
        print("भाई बोला:", full_reply)
        
        engine.say(full_reply)
        engine.runAndWait()
        
        messages.append({"role": "assistant", "content": ai_reply})
    except Exception as e:
        print("कुछ इश्यू:", e)
        engine.say("एरर आ गया यार... फिर से बोल ना प्लीज 😅")
        engine.runAndWait()