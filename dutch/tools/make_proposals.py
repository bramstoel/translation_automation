"""Van fetched.json naar proposals.json, via een eenvoudig in te vullen drafts.json (model-onafhankelijk).

    python tools/make_proposals.py template <rondemap> --onvertaald
    python tools/make_proposals.py template <rondemap> --meldingen [--alleen-in-gebruik app:<naam>[@<release>] | server:<map>,<map>]
    python tools/make_proposals.py template <rondemap> --ids ids.json
    python tools/make_proposals.py build <rondemap> [--de <pad naar l10n/de.json>]

template: schrijft <rondemap>/drafts.json met per rij: id, bron, huidig, melding (van check.py), en lege velden
          voorstel, groep, toelichting, vraag. Bestaat drafts.json al, dan weigert het (niets overschrijven).
build:    leest drafts.json en schrijft proposals.json (voor check.py, sheet.py en upload.py). Controleert:
          - elk id staat in fetched.json en komt maar één keer voor;
          - elke rij heeft een voorstel óf een lijst 'vervang' ([[oud, nieuw], …]) die op de huidige tekst past;
          - een meervoud ({"one": …, "other": …}) heeft precies de vormen one en other;
          - groep is ingevuld (de reden waarom de rij op het blad staat).
          Rijen met "overslaan": true worden niet meegenomen.

drafts.json-rij (alleen 'id' en 'voorstel'/'vervang' en 'groep' zijn verplicht):
    {"id": "...", "bron": "...", "huidig": "...", "voorstel": "...", "groep": "eindteken",
     "toelichting": "...", "vraag": "", "goed_lezen": ""}
'goed_lezen' (optioneel, SPAARZAAM): alleen waar de betekenis zonder context makkelijk misgaat (korte string zonder
duidelijke context, ontkenning, vrij vertaald). Twijfels van Claude horen in 'vraag', niet hier.
'bron' en 'huidig' zijn alleen ter informatie; build haalt ze opnieuw uit fetched.json.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))

FIELDS_OUT = ("nr", "id", "string_id", "occurrences", "source", "de", "current", "proposed", "group", "note",
              "question", "character_limit")


def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _save(p, obj):
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def _src(x):
    return x["source"] if x["pluralized"] else x["source"]["other"]


def _cur(x):
    t = x["translation"]
    if not t:
        return None
    return t if x["pluralized"] else t.get("other")


def template(folder, mode, arg=None, in_use=None):
    folder = pathlib.Path(folder)
    out = folder / "drafts.json"
    if out.exists():
        sys.exit(f"{out} bestaat al; niets overschreven. Verwijder of hernoem het eerst als je opnieuw wilt beginnen.")
    fetched = _load(folder / "fetched.json")
    code = None
    if in_use:
        from incode import Code
        kind, spec = in_use.split(":", 1)
        if kind == "app":
            name, _, rel = spec.partition("@")
            code = Code.app(name, release=rel or None)
        else:
            code = Code.server(spec.split(","))
    rows = []
    if mode == "--onvertaald":
        sel = [(x, "") for x in fetched if not x["translation"]]
    elif mode == "--ids":
        ids = set(_load(arg))
        sel = [(x, "") for x in fetched if x["id"] in ids]
    else:  # --meldingen
        from check import check_row
        sel = []
        for x in fetched:
            if not x["translation"]:
                continue
            r = check_row({"source": _src(x), "proposed": _cur(x), "character_limit": x.get("character_limit")})
            if r != "ok":
                sel.append((x, r))
    for x, melding in sel:
        where = code.where(x["source"]["other"]) if code else None
        if code is not None and not where:
            continue
        rows.append({"id": x["id"], "bron": _src(x), "huidig": _cur(x), "melding": melding,
                     "in_gebruik": where, "voorstel": "", "groep": "", "toelichting": "", "vraag": ""})
    _save(out, rows)
    print(f"{len(rows)} rijen in {out}. Vul per rij 'voorstel' (of 'vervang') en 'groep' in; zet 'overslaan': true "
          f"voor rijen die niet op het blad moeten.")


def _de_lookup(de, x):
    if not de:
        return None
    if x["pluralized"]:
        key = f"_{x['source']['one']}_::_{x['source']['other']}_"
        v = de.get(key)
        return {"one": v[0], "other": v[-1]} if isinstance(v, list) else v
    return de.get(x["source"]["other"])


def build(folder, de_path=None):
    folder = pathlib.Path(folder)
    fetched = {x["id"]: x for x in _load(folder / "fetched.json")}
    drafts = _load(folder / "drafts.json")
    de = _load(de_path)["translations"] if de_path else None
    errors, rows, seen = [], [], set()
    for i, d in enumerate(drafts, 1):
        if d.get("overslaan"):
            continue
        tid = d.get("id")
        label = str(d.get("bron") or fetched.get(tid, {}).get("source", {}).get("other", "")).replace("\n", "⏎")
        where = f"drafts-rij {i} ({label[:40]})"
        if tid not in fetched:
            errors.append(f"{where}: id staat niet in fetched.json")
            continue
        if tid in seen:
            errors.append(f"{where}: id komt dubbel voor")
            continue
        seen.add(tid)
        x = fetched[tid]
        cur = _cur(x)
        prop = d.get("voorstel")
        if d.get("vervang"):
            if prop:
                errors.append(f"{where}: zowel 'voorstel' als 'vervang' ingevuld; kies één")
                continue
            if not isinstance(cur, str):
                errors.append(f"{where}: 'vervang' kan alleen op een bestaande enkelvoudige vertaling")
                continue
            prop = cur
            for old, new in d["vervang"]:
                if old not in prop:
                    errors.append(f"{where}: vervanging {old!r} komt niet voor in de huidige tekst")
                prop = prop.replace(old, new)
        if not prop:
            errors.append(f"{where}: geen voorstel")
            continue
        if x["pluralized"]:
            if not isinstance(prop, dict) or set(prop) != {"one", "other"}:
                errors.append(f"{where}: meervoud vraagt {{\"one\": …, \"other\": …}}")
                continue
        elif not isinstance(prop, str):
            errors.append(f"{where}: enkelvoudige string vraagt een tekst als voorstel")
            continue
        if not d.get("groep"):
            errors.append(f"{where}: 'groep' (de reden) is leeg")
        rows.append({
            "nr": len(rows) + 1, "id": tid, "string_id": x["string_id"],
            "occurrences": (x.get("developer_comment") or x.get("occurrences") or "").strip(),
            "source": _src(x), "de": _de_lookup(de, x), "current": cur, "proposed": prop,
            "group": d.get("groep", ""), "note": d.get("toelichting", ""), "question": d.get("vraag", ""),
            "read_carefully": d.get("goed_lezen", ""),
            "character_limit": x.get("character_limit"),
        })
    if errors:
        print("NIET gebouwd; los eerst op:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    _save(folder / "proposals.json", rows)
    print(f"{len(rows)} rijen → {folder / 'proposals.json'}. Volgende stap: python tools/check.py {folder / 'proposals.json'}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "template":
        arg = a[a.index("--ids") + 1] if "--ids" in a else None
        use = a[a.index("--alleen-in-gebruik") + 1] if "--alleen-in-gebruik" in a else None
        mode = next(m for m in ("--onvertaald", "--meldingen", "--ids") if m in a)
        template(a[1], mode, arg, use)
    elif len(a) >= 2 and a[0] == "build":
        build(a[1], a[a.index("--de") + 1] if "--de" in a else None)
    else:
        sys.exit(__doc__)
