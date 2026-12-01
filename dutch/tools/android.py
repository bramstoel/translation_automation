"""Zoekt in de Android-systeemstrings (Google) naar Engels en de Nederlandse vertaling, gekoppeld via de sleutel.

    python tools/android.py "login"            # Engelse tekst bevat het woord (hele woorden, hoofdletterongevoelig)
    python tools/android.py --nl "gebruikersnaam"
Bronnen: sources/android/<naam>_values.xml en <naam>_values-nl.xml (AOSP).
"""
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

DIR = pathlib.Path(__file__).resolve().parent.parent / "sources" / "android"


def load(path):
    out = {}
    for el in ET.parse(path).getroot().iter("string"):
        out[el.get("name")] = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
    return out


def main(argv):
    side = "en"
    if argv and argv[0] == "--nl":
        side, argv = "nl", argv[1:]
    rx = re.compile(r"\b" + re.escape(" ".join(argv)) + r"\b", re.I)
    hits = 0
    for en_file in sorted(DIR.glob("*_values.xml")):
        name = en_file.name[: -len("_values.xml")]
        en, nl = load(en_file), load(DIR / f"{name}_values-nl.xml")
        for key, e in en.items():
            n = nl.get(key)
            if n and rx.search(e if side == "en" else n):
                hits += 1
                print(f"[{name}] {key}\n   EN: {e}\n   NL: {n}")
    print(f"({hits} treffers)")


if __name__ == "__main__":
    main(sys.argv[1:])
