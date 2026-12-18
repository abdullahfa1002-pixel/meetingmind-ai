from backend.app.db import STORAGE, initialize

if __name__ == "__main__":
    initialize(STORAGE)
    print(f"Initialized MeetingMind storage at {STORAGE}")
