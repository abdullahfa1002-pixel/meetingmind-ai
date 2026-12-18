"""Extract the licensed Urdu training word list from the Dakshina release."""
import argparse
import io
import re
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

from backend.app.roman import NORMALIZE


def import_lexicon(archive, destination):
    spellings = defaultdict(Counter)
    suffix = "/ur/lexicons/ur.translit.sampled.train.tsv"
    with tarfile.open(archive, "r:") as source:
        for member in source:
            if member.name.endswith(suffix) and member.isfile():
                with io.TextIOWrapper(source.extractfile(member), encoding="utf-8") as rows:
                    for row in rows:
                        native, roman, count = row.rstrip("\n").split("\t")
                        if re.fullmatch(r"[A-Za-z][A-Za-z' -]*", roman):
                            spellings[native.translate(NORMALIZE)][roman] += int(count)
                break
    if not spellings:
        raise ValueError("The Dakshina archive does not contain the Urdu training lexicon.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{native}\t{min(values, key=lambda text: (-values[text], text))}\n"
             for native, values in sorted(spellings.items())]
    destination.write_text("".join(lines), encoding="utf-8")
    print(f"Saved {len(lines)} romanizations to {destination}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=Path("backend/app/data/dakshina-ur.tsv"))
    args = parser.parse_args()
    import_lexicon(args.archive, args.output)
