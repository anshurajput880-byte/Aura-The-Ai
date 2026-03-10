import pyttsx3

engine = pyttsx3.init()
engine.say("हैलो भाई, ये टेस्ट है। सुनाई दे रहा है?")
engine.runAndWait()
print("Test khatam ho gaya")