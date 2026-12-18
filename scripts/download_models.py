import argparse

from backend.app.analysis import seq2seq
from backend.app.language import translator
from backend.app.media import urdu_whisper, whisper
from backend.app.retrieval import encoder

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download and load local MeetingMind models.")
    parser.add_argument("--whisper", choices=["tiny", "base", "small", "medium"], default="base")
    parser.add_argument("--assistant", action="store_true", help="Also download the optional FLAN-T5 model.")
    parser.add_argument("--english", action="store_true", help="Also download local Urdu-to-English QuickMT translation.")
    parser.add_argument("--search", action="store_true", help="Also cache the semantic search encoder.")
    parser.add_argument("--urdu", action="store_true", help="Also cache the Urdu-tuned High Accuracy model.")
    args = parser.parse_args()
    whisper(args.whisper, "cpu")
    if args.search:
        encoder()
    if args.urdu:
        urdu_whisper("cpu")
    if args.english:
        translator()
    if args.assistant:
        seq2seq("google/flan-t5-small")
    print("Local models are ready.")
