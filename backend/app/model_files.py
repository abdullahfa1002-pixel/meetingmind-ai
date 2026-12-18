import os
from pathlib import Path
from threading import Lock

from .db import STORAGE

DOWNLOAD_LOCK = Lock()


def model_files(repository, patterns, required):
    """Store model assets in regular files on Windows and other platforms."""
    from huggingface_hub import snapshot_download

    root = Path(os.getenv("MM_MODEL_DIR", str(STORAGE / "models")))
    folder = root / repository.replace("/", "--")
    ready = folder / ".meetingmind-ready"
    with DOWNLOAD_LOCK:
        if not ready.is_file() or any(not (folder / file).is_file() for file in required):
            snapshot_download(repository, local_dir=folder, allow_patterns=patterns, max_workers=2)
            if any(not (folder / file).is_file() for file in required):
                raise RuntimeError(f"Required model assets missing for {repository}")
            ready.touch()
    return str(folder)
