"""Languages exposed by the stock multilingual Whisper profiles."""

SPEECH_LANGUAGES = {
    "en": "English", "ur": "Urdu", "ar": "Arabic", "hi": "Hindi", "pa": "Punjabi",
    "bn": "Bengali", "fa": "Persian", "zh": "Chinese", "ja": "Japanese", "ko": "Korean",
    "fr": "French", "es": "Spanish", "de": "German", "tr": "Turkish", "ru": "Russian",
    "pt": "Portuguese", "it": "Italian", "nl": "Dutch", "id": "Indonesian",
    "vi": "Vietnamese", "uk": "Ukrainian", "he": "Hebrew", "ta": "Tamil",
}
SOURCE_LANGUAGES = {"auto": "Detect automatically", **SPEECH_LANGUAGES, "mixed": "Mixed / code-switching"}
URDU_VIEWS = {"ur", "mixed"}


def source_options():
    return [{"id": code, "label": name} for code, name in SOURCE_LANGUAGES.items()]
