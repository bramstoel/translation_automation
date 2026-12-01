"""Uploadt goedgekeurde rijen van een ronde naar Transifex, markeert ze als gereviewd, leest terug en plaatst
de toelichting als opmerking.

    python tools/upload.py mark-approved <proposals.json> "<letterlijke goedkeuring van de vertaler>"
    python tools/upload.py run <proposals.json> --dry-run      # alles lezen en controleren, niets schrijven
    python tools/upload.py run <proposals.json>                # echt uploaden

Veiligheden:
- weigert zonder approved.json in de rondemap, of als proposals.json na de goedkeuring is gewijzigd (sha256);
- weigert als check.py nog een ERROR geeft;
- controleert dat de resource vertalingen accepteert;
- haalt elke string opnieuw op en slaat hem over als hij sinds fetched.json is veranderd;
- zet alleen strings + reviewed=true; nooit proofread, nooit un-review;
- opmerkingen alleen voor geüploade, teruggelezen rijen; nooit twee keer dezelfde.
Alles wordt in de rondemap geschreven: upload_plan.json, upload_payload.json, upload_results.json,
readback.json, comments.json.
"""
import datetime
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import tx_api  # noqa: E402
from check import check_row  # noqa: E402

LANG = "nl"


def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _save(p, obj):
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def _sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def _strings(v):
    return v if isinstance(v, dict) else {"other": v}


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def mark_approved(proposals, quote):
    rows = _load(proposals)
    errors = [r["nr"] for r in rows if check_row(r).startswith("ERROR")]
    if errors:
        sys.exit(f"Niet goed te keuren: rijen met ERROR: {errors}")
    folder = pathlib.Path(proposals).parent
    _save(folder / "approved.json", {
        "proposals": pathlib.Path(proposals).name,
        "sha256": _sha(proposals),
        "approved_ids": [r["id"] for r in rows],
        "approval_quote": quote,
        "datetime": _now(),
    })
    print(f"Goedkeuring vastgelegd voor {len(rows)} rijen in {folder / 'approved.json'}")


def run(proposals, dry_run):
    folder = pathlib.Path(proposals).parent
    appr_path = folder / "approved.json"
    if not appr_path.exists():
        sys.exit("Geen approved.json: dit blad is niet goedgekeurd. Upload geweigerd.")
    appr = _load(appr_path)
    if appr["sha256"] != _sha(proposals):
        sys.exit("proposals.json is gewijzigd na de goedkeuring. Upload geweigerd; opnieuw laten goedkeuren.")
    rows = [r for r in _load(proposals) if r["id"] in set(appr["approved_ids"])]
    bad = [r["nr"] for r in rows if check_row(r).startswith("ERROR")]
    if bad:
        sys.exit(f"check.py geeft ERROR voor rijen {bad}. Upload geweigerd.")

    fetched = {x["id"]: x for x in _load(folder / "fetched.json")}
    resources = {tid.split(":s:")[0] for tid in (r["id"] for r in rows)}
    for res in resources:
        attrs = tx_api.get("/resources/" + res)["data"]["attributes"]
        if not attrs.get("accept_translations"):
            sys.exit(f"Resource {res} accepteert geen vertalingen (gesloten). Upload geweigerd.")

    # 1. concurrency-controle
    to_send, skipped = [], []
    for r in rows:
        now = tx_api.translation(r["id"])
        then = fetched[r["id"]]
        if now.get("strings") != then.get("translation") or bool(now.get("reviewed")) != bool(then.get("reviewed")):
            skipped.append({"nr": r["nr"], "id": r["id"], "reden": "gewijzigd sinds ophalen",
                            "toen": then.get("translation"), "nu": now.get("strings"),
                            "reviewed_nu": now.get("reviewed")})
        else:
            to_send.append(r)
    plan = {"datetime": _now(), "dry_run": dry_run, "te_uploaden": [r["nr"] for r in to_send],
            "overgeslagen": skipped}
    _save(folder / "upload_plan.json", plan)
    print(f"Te uploaden: {len(to_send)} rijen; overgeslagen (gewijzigd): {len(skipped)}")
    for s in skipped:
        print(f"  OVERGESLAGEN rij {s['nr']}: nu {s['nu']!r} (reviewed={s['reviewed_nu']})")
    if dry_run:
        print("Dry run: niets geschreven naar Transifex.")
        return

    # 2. schrijven
    items = [(r["id"], _strings(r["proposed"]), True) for r in to_send]
    _save(folder / "upload_payload.json", [{"id": i, "strings": s, "reviewed": True} for i, s, _ in items])
    results = tx_api.patch_translations(items)
    _save(folder / "upload_results.json", {"datetime": _now(), "results": results, "skipped": skipped})

    # 3. terugleescontrole (+ reviewed opnieuw zetten waar nodig)
    readback, ok_rows = [], []
    for r in to_send:
        now = tx_api.translation(r["id"])
        text_ok = now.get("strings") == _strings(r["proposed"])
        if text_ok and not now.get("reviewed"):
            tx_api.patch_translations([(r["id"], None, True)])
            now = tx_api.translation(r["id"])
        status = "ok" if text_ok and now.get("reviewed") else "AFWIJKING"
        readback.append({"nr": r["nr"], "id": r["id"], "status": status, "strings": now.get("strings"),
                         "reviewed": now.get("reviewed"), "upload": results.get(r["id"])})
        if status == "ok":
            ok_rows.append(r)
    _save(folder / "readback.json", readback)
    print(f"Teruggelezen: {len(ok_rows)} ok, {len(to_send) - len(ok_rows)} afwijkend")
    for b in readback:
        if b["status"] != "ok":
            print(f"  AFWIJKING rij {b['nr']}: {b}")

    # 4. opmerkingen (idempotent)
    cpath = folder / "comments.json"
    comments = _load(cpath) if cpath.exists() else {}
    posted = 0
    for r in ok_rows:
        note = (r.get("note") or "").strip()
        if not note or r["id"] in comments:
            continue
        try:
            resp = tx_api.post_comment(r["string_id"], LANG, note)
            comments[r["id"]] = {"nr": r["nr"], "comment_id": (resp or {}).get("data", {}).get("id"),
                                 "message": note, "datetime": _now()}
            posted += 1
        except tx_api.TxError as e:
            comments[r["id"]] = {"nr": r["nr"], "fout": str(e)}
        _save(cpath, comments)
    print(f"Opmerkingen geplaatst: {posted}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) >= 3 and args[0] == "mark-approved":
        mark_approved(args[1], args[2])
    elif len(args) >= 2 and args[0] == "run":
        run(args[1], "--dry-run" in args)
    else:
        sys.exit(__doc__)
