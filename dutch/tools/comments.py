"""Opmerkingen op Transifex vervangen (alleen eigen opmerkingen, na goedkeuring).

    python tools/comments.py mark-approved <comments_fix.json> "<letterlijke goedkeuring>"
    python tools/comments.py run <comments_fix.json> [--dry-run]

comments_fix.json: lijst van {nr, id, string_id, old_comment_id, message}.
Per rij: nieuwe opmerking plaatsen; daarna de oude (eigen, uit comments.json van de ronde) verwijderen.
Lukt verwijderen niet, dan blijft de oude staan en wordt dat gemeld. Resultaat: comments_fix_results.json.
"""
import datetime
import hashlib
import json
import pathlib
import sys
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import tx_api  # noqa: E402

LANG = "nl"


def _sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def _approval_path(p):
    p = pathlib.Path(p)
    return p.parent / (p.stem + ".approved.json")


def mark_approved(path, quote):
    rows = json.load(open(path, encoding="utf-8"))
    json.dump({"file": pathlib.Path(path).name, "sha256": _sha(path), "rows": len(rows), "approval_quote": quote,
               "datetime": datetime.datetime.now().isoformat(timespec="seconds")},
              open(_approval_path(path), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
    print(f"Goedkeuring vastgelegd voor {len(rows)} opmerkingen")


def run(path, dry_run):
    ap = _approval_path(path)
    if not ap.exists() or json.load(open(ap, encoding="utf-8"))["sha256"] != _sha(path):
        sys.exit("Niet goedgekeurd, of gewijzigd na goedkeuring. Geweigerd.")
    rows = json.load(open(path, encoding="utf-8"))
    res_path = pathlib.Path(path).parent / "comments_fix_results.json"
    results = json.load(open(res_path, encoding="utf-8")) if res_path.exists() else {}
    todo = [r for r in rows if results.get(r["id"], {}).get("new_comment_id") is None]
    print(f"Te plaatsen: {len(todo)}; te verwijderen (oud): {sum(1 for r in todo if r.get('old_comment_id'))}")
    if dry_run:
        print("Dry run: niets geschreven.")
        return
    for r in todo:
        res = results.setdefault(r["id"], {"nr": r["nr"]})
        try:
            resp = tx_api.post_comment(r["string_id"], LANG, r["message"])
            res["new_comment_id"] = (resp or {}).get("data", {}).get("id")
            res["message"] = r["message"]
        except tx_api.TxError as e:
            res["fout_plaatsen"] = str(e)
            json.dump(results, open(res_path, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
            continue
        if r.get("old_comment_id"):
            try:
                tx_api._request("DELETE", tx_api._url("/resource_string_comments/"
                                                      + urllib.parse.quote(r["old_comment_id"], safe="")))
                res["oud_verwijderd"] = True
            except tx_api.TxError as e:
                res["oud_verwijderd"] = False
                res["fout_verwijderen"] = str(e)
        json.dump(results, open(res_path, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
    placed = sum(1 for v in results.values() if v.get("new_comment_id"))
    deleted = sum(1 for v in results.values() if v.get("oud_verwijderd"))
    failed_del = [v["nr"] for v in results.values() if v.get("oud_verwijderd") is False]
    print(f"Geplaatst: {placed}; oud verwijderd: {deleted}; verwijderen mislukt: {failed_del}")
    for v in results.values():
        if v.get("fout_plaatsen") or v.get("fout_verwijderen"):
            print(f"  rij {v['nr']}: {v.get('fout_plaatsen') or v.get('fout_verwijderen')}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "mark-approved":
        mark_approved(a[1], a[2])
    elif len(a) >= 2 and a[0] == "run":
        run(a[1], "--dry-run" in a)
    else:
        sys.exit(__doc__)
