"""Zoekt in de Microsoft-terminologie (Nederlands).

Eerste keer: zet sources/ms-terminology/DUTCH.tbx om naar dutch.tsv (Engels, Nederlands, woordsoort, definitie).
Gebruik:
    python tools/msterm.py tag            # exacte Engelse term (hoofdletterongevoelig)
    python tools/msterm.py --contains tag # Engelse term bevat het woord
    python tools/msterm.py --nl label     # zoek op de Nederlandse kant (bevat het woord)
"""
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

DIR = pathlib.Path(__file__).resolve().parent.parent / "sources" / "ms-terminology"
TBX = DIR / "DUTCH.tbx"
TSV = DIR / "dutch.tsv"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def build():
    with open(TSV, "w", encoding="utf-8", newline="\n") as out:
        for _, el in ET.iterparse(TBX, events=("end",)):
            if el.tag != "termEntry":
                continue
            en, nl, pos, definition = [], [], "", ""
            for ls in el.findall("langSet"):
                lang = ls.get(XML_LANG, "")
                terms = [t.text or "" for t in ls.iter("term")]
                if lang.startswith("en"):
                    en += terms
                    d = ls.find(".//descrip[@type='definition']")
                    definition = (d.text or "") if d is not None else ""
                    p = ls.find(".//termNote[@type='partOfSpeech']")
                    pos = (p.text or "") if p is not None else ""
                elif lang.startswith("nl"):
                    nl += terms
            for e in en:
                out.write("\t".join(x.replace("\t", " ").replace("\n", " ")
                                    for x in (e, " | ".join(nl), pos, definition)) + "\n")
            el.clear()


def main(argv):
    if not TSV.exists():
        build()
    mode, word = "exact", None
    if argv and argv[0] in ("--contains", "--nl"):
        mode, word = argv[0][2:], " ".join(argv[1:])
    else:
        word = " ".join(argv)
    if not word:
        sys.exit(__doc__)
    w = word.lower()
    rx = re.compile(r"\b" + re.escape(w) + r"\b")
    hits = 0
    with open(TSV, encoding="utf-8") as f:
        for line in f:
            en, nl, pos, definition = line.rstrip("\n").split("\t")
            if (mode == "exact" and en.lower() == w) or \
               (mode == "contains" and rx.search(en.lower())) or \
               (mode == "nl" and rx.search(nl.lower())):
                hits += 1
                print(f"{en}  ->  {nl}   [{pos}]\n      {definition[:200]}")
    print(f"({hits} treffers)")


if __name__ == "__main__":
    main(sys.argv[1:])
