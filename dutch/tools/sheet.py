"""Reviewblad (.xlsx) schrijven en teruglezen.

    python tools/sheet.py write <proposals.json> <blad.xlsx> [--prev <vorige proposals.json>]
        met --prev: rijen waarvan voorstel of toelichting is gewijzigd t.o.v. de vorige versie komen bovenaan,
        groen gemarkeerd, met de oude tekst in de kolom "Gewijzigd t.o.v. vorige versie".
    Rijen met "alleen reviewen" in de groep (ongewijzigd voorgelegd) krijgen een paarse markering.
    python tools/sheet.py write <proposals.json> <blad.xlsx> --correctie
        correctieblad: "Huidig Nederlands" staat direct na "Engels" (het is de tekst die verandert).
    python tools/sheet.py read  <blad.xlsx> <proposals.json>   # neemt jouw correcties over in proposals.json

Weigert te schrijven als het blad open is (lock-bestand ernaast).
"""
import json
import pathlib
import sys

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

COLS = [  # (kop, veld, breedte) — volgorde op verzoek van de vertaler (30-11-2026)
    ("Nr", "nr", 5),
    ("Engels", "source", 45),
    ("Voorstel Nederlands", "proposed", 50),
    ("Toelichting (wordt opmerking op Transifex)", "note", 45),
    ("Groep", "group", 14),
    ("Controle", "check", 14),
    # spaarzaam gebruikt (vertaler, 01-12-2026): alleen waar de betekenis zonder context makkelijk misgaat
    ("Goed lezen", "read_carefully", 30),
    ("Gewijzigd t.o.v. vorige versie", "changed", 40),
    ("Vraag aan vertaler (intern)", "question", 40),
    ("Duits (de)", "de", 40),
    ("Huidig Nederlands", "current", 25),
    ("Sleutel / code", "occurrences", 28),
    ("id", "id", 10),
]
FIELDS = [f for _, f, _ in COLS]
YELLOW = PatternFill("solid", fgColor="FFF2B2")
QUESTION = PatternFill("solid", fgColor="F8CBAD")
CHANGED = PatternFill("solid", fgColor="C6EFCE")
READ = PatternFill("solid", fgColor="DDEBF7")
REVIEW = PatternFill("solid", fgColor="E4DFEC")  # paars: ongewijzigd, alleen reviewen


def _text(v):
    if v is None:
        return ""
    if isinstance(v, dict):
        return v["other"] if set(v) == {"other"} else "\n".join(f"[{k}] {s}" for k, s in v.items())
    return str(v)


def _basis(xlsx):
    p = pathlib.Path(xlsx)
    return p.parent / (p.stem + ".basis.json")


def _locked(path):
    p = pathlib.Path(path)
    return any((p.parent / n).exists() for n in (f".~lock.{p.name}#", f"~${p.name}"))


def write(proposals, xlsx, prev=None, correction=False):
    global COLS, FIELDS
    if correction:
        cur = next(c for c in COLS if c[1] == "current")
        rest = [c for c in COLS if c[1] != "current"]
        COLS = rest[:2] + [cur] + rest[2:]
        FIELDS = [f for _, f, _ in COLS]
    if _locked(xlsx):
        sys.exit(f"{xlsx} is open (lock-bestand gevonden); sluit het eerst.")
    rows = json.load(open(proposals, encoding="utf-8"))
    old = {r["id"]: r for r in json.load(open(prev, encoding="utf-8"))} if prev else {}
    for r in rows:
        o = old.get(r["id"])
        parts = []
        if o is not None:
            if _text(o.get("proposed")) != _text(r.get("proposed")):
                parts.append("Voorstel was: " + _text(o.get("proposed")))
            if _text(o.get("note")) != _text(r.get("note")):
                parts.append("Toelichting was: " + (_text(o.get("note")) or "(geen)"))
        elif prev:
            parts.append("Nieuwe rij")
        r["changed"] = "\n".join(parts)
    wb = Workbook()
    ws = wb.active
    ws.title = "Voorstellen"
    ws.append([c[0] for c in COLS])
    for c in ws[1]:
        c.font = Font(bold=True)
    for i, r in enumerate(rows, 1):
        r.setdefault("nr", i)
    # eerst gewijzigde rijen, dan rijen met een vraag of controlemelding, dan de rest; binnen elke groep op nummer
    def rank(r):
        if r.get("changed"):
            return 0
        if r.get("question") or r.get("check", "ok") != "ok":
            return 1
        return 2
    order = sorted(rows, key=lambda r: (rank(r), r["nr"]))
    for r in order:
        ws.append([_text(r.get(f)) for _, f, _ in COLS])
    for idx, (_, field, width) in enumerate(COLS, 1):
        letter = ws.cell(1, idx).column_letter
        ws.column_dimensions[letter].width = width
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        row[FIELDS.index("proposed")].fill = YELLOW
        if "alleen reviewen" in (row[FIELDS.index("group")].value or ""):
            for f in ("nr", "source", "current", "group"):
                if f in FIELDS:
                    row[FIELDS.index(f)].fill = REVIEW
        rc = row[FIELDS.index("read_carefully")]
        if rc.value:
            rc.fill = READ
        q = row[FIELDS.index("question")]
        if q.value:
            row[0].fill = q.fill = QUESTION
        ch = row[FIELDS.index("changed")]
        if ch.value:
            for i in (0, FIELDS.index("source"), FIELDS.index("note"), FIELDS.index("changed")):
                row[i].fill = CHANGED
    id_col = FIELDS.index("id") + 1
    ws.column_dimensions[ws.cell(1, id_col).column_letter].hidden = True
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(xlsx)
    # basis bewaren: read() vergelijkt het blad met de versie waarmee het blad gemaakt is,
    # zodat latere wijzigingen in proposals.json niet als "correctie van de vertaler" worden teruggedraaid
    json.dump(rows, open(_basis(xlsx), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
    n_changed = sum(1 for r in rows if r.get("changed"))
    print(f"{len(rows)} rijen geschreven naar {xlsx}" + (f" ({n_changed} gewijzigd, bovenaan)" if prev else ""))


def read(xlsx, proposals):
    if _locked(xlsx):
        sys.exit(f"{xlsx} is nog open; sla op en sluit het eerst.")
    rows = json.load(open(proposals, encoding="utf-8"))
    by_id = {r["id"]: r for r in rows}
    basis_path = _basis(xlsx)
    basis = {r["id"]: r for r in json.load(open(basis_path, encoding="utf-8"))} if basis_path.exists() else by_id
    ws = load_workbook(xlsx).active
    head = [c.value for c in ws[1]]
    by_head = {h: f for h, f, _ in COLS}
    i_id = head.index("id")
    changed = 0
    for row in ws.iter_rows(min_row=2):
        r = by_id.get(row[i_id].value)
        if not r:
            if any(c.value for c in row):
                print(f"Onbekende rij (geen id): {[c.value for c in row if c.value]}")
            continue
        for i, cell in enumerate(row):
            h = head[i] if i < len(head) else None
            val = "" if cell.value is None else str(cell.value).replace("\r\n", "\n")
            if cell.comment:
                print(f"Rij {r['nr']} celnotitie bij '{h}': {cell.comment.text!r}")
            field = by_head.get(h)
            if field in ("proposed", "note"):
                if isinstance(r.get(field), dict):
                    continue  # meervoud: handmatig overnemen
                base = _text(basis.get(r["id"], r).get(field))
                if val != base:  # alleen wat de vertaler in het blad veranderde
                    if val != _text(r.get(field)):
                        print(f"Rij {r['nr']} {field}: '{_text(r.get(field))}' → '{val}'")
                        r[field] = val
                        changed += 1
            elif field in (None,) and val:
                print(f"Rij {r['nr']} extra kolom '{h}': {val!r}")
            elif field and field not in ("id", "nr", "changed") and val.strip() != _text(basis.get(r["id"], r).get(field)).strip():
                print(f"Rij {r['nr']} opmerking in '{h}': {val!r}")
    json.dump(rows, open(proposals, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
    print(f"{changed} rijen gewijzigd")


if __name__ == "__main__":
    args = sys.argv[1:]
    prev = args[args.index("--prev") + 1] if "--prev" in args else None
    cmd, a, b = args[:3]
    write(a, b, prev, "--correctie" in args) if cmd == "write" else read(a, b)
