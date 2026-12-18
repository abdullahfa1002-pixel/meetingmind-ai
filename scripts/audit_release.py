"""Scan the publishable file set without printing possible credential values."""
import argparse
import re
import subprocess
from pathlib import Path

MAX_BYTES = 100 * 1024 * 1024
SECRET = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|"
    r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|"
    r"gsk_[A-Za-z0-9]{30,}|sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{24,}|"
    r"AIza[A-Za-z0-9_-]{35}|hf_[A-Za-z0-9]{28,}|(?:AKIA|ASIA)[A-Z0-9]{16})\b"
)
SENSITIVE = re.compile(
    r"^(?:export\s+)?(?:OPENAI_API_KEY|GROQ_API_KEY|GEMINI_API_KEY|HF_TOKEN|"
    r"MM_LOCAL_LLM_API_KEY|MM_WORKSPACE_PASSWORD|VERCEL_TOKEN|GH_TOKEN|GITHUB_TOKEN)\s*=\s*(\S.*)$"
)
PRIVATE_DIRS = {"storage", "uploads", "recordings", "transcripts", "exports", "browser-profile",
                ".tooling", "node_modules", ".venv", ".meetingmind-venv", ".vercel", "models"}
PRIVATE_EXTENSIONS = {
    ".wav", ".m4a", ".mp3", ".mp4", ".mov", ".flac", ".webm", ".gguf", ".safetensors", ".onnx",
    ".key", ".pem", ".pfx", ".sqlite", ".sqlite3", ".db", ".srt", ".vtt", ".faiss", ".pdf",
}


def git(*arguments):
    return subprocess.check_output(["git", *arguments])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--staged", action="store_true", help="read Git index blobs instead of working files")
    mode.add_argument("--tracked", action="store_true", help="scan the tracked checkout")
    args = parser.parse_args()
    root = Path(git("rev-parse", "--show-toplevel").decode().strip())
    flags = ["--cached"] if args.staged or args.tracked else ["--cached", "--others", "--exclude-standard"]
    paths = sorted(set(git("-C", str(root), "ls-files", "-z", *flags).decode().split("\0")) - {""})
    failed = False
    largest = (0, "")
    for name in paths:
        relative = Path(name)
        path = root / relative
        if (PRIVATE_DIRS.intersection(relative.parts) or relative.suffix.lower() in PRIVATE_EXTENSIONS or
                relative.name.startswith(".env") and relative.name != ".env.example" or
                relative.parts[0] == "data" or path.is_symlink()):
            print(f"{name}: private, unrelated, or unsupported publishable path")
            failed = True
            continue
        if args.staged:
            size = int(git("-C", str(root), "cat-file", "-s", f":{name}"))
        elif path.is_file():
            size = path.stat().st_size
        else:
            continue
        largest = max(largest, (size, name))
        if size >= MAX_BYTES:
            print(f"{name}: exceeds the release file size limit")
            failed = True
            continue
        raw = git("-C", str(root), "show", f":{name}") if args.staged else path.read_bytes()
        if b"\x00" in raw:
            print(f"{name}: unexpected binary file")
            failed = True
            continue
        for number, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
            if SECRET.search(line) or SENSITIVE.fullmatch(line.strip()):
                print(f"{name}:{number}: possible credential")
                failed = True
    if not paths:
        print("No publication files were found.")
        return 1
    print(f"Scanned {len(paths)} files. Largest: {largest[1]} ({largest[0]:,} bytes).")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
