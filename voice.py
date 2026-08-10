"""Microphone input for Nova's hands-free voice mode.

SpeechRecognition uses Google's public speech-recognition endpoint by default.
The audio for each recorded command is sent to that service for transcription.
"""

import speech_recognition as sr


class VoiceInput:
    """Capture one spoken command at a time from the default microphone."""

    def __init__(self):
        self.recognizer = sr.Recognizer()
        self.recognizer.pause_threshold = 0.8
        self.microphone = sr.Microphone()

    def listen(self) -> str | None:
        """Return a transcript, or None when no usable command was heard."""
        try:
            with self.microphone as source:
                print("\nListening...")
                self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
                audio = self.recognizer.listen(source, timeout=8, phrase_time_limit=30)
        except sr.WaitTimeoutError:
            return None
        except OSError as error:
            print(f"(Microphone unavailable: {error})")
            return None

        try:
            transcript = self.recognizer.recognize_google(audio)
            print(f"You: {transcript}")
            return transcript.strip()
        except sr.UnknownValueError:
            print("(I couldn't understand that. Please try again.)")
        except sr.RequestError as error:
            print(f"(Voice transcription failed: {error})")
        return None
