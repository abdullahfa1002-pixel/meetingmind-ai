import argparse

from backend.app.db import STORAGE, initialize
from backend.app.demo import reset, seed

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="Delete demo meetings and their task changes.")
    args = parser.parse_args()
    with initialize(STORAGE).begin() as session:
        if args.reset:
            reset(session)
            print("Demo data removed.")
        else:
            print(f"Demo meeting: {seed(session)}")
