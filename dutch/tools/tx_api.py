"""Kleine client voor de Transifex REST API v3.

Leest het token uit ~/.transifex-token en toont het nooit (niet in uitvoer, logs of bestanden).
Als module: get(), get_all(), translations(), patch_translations(), post_comment().
Als script (alleen lezen):
    python tools/tx_api.py orgs
    python tools/tx_api.py projects o:nextcloud
    python tools/tx_api.py languages o:nextcloud:p:nextcloud
    python tools/tx_api.py stats o:nextcloud:p:nextcloud nl [--out bestand.json]
    python tools/tx_api.py translations <resource_id> nl --out bestand.json
"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://rest.api.transifex.com"
TOKEN_FILE = pathlib.Path.home() / ".transifex-token"
USER_AGENT = "translation-nl-tools/0.1"


class TxError(Exception):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


def _token():
    if not TOKEN_FILE.exists():
        sys.exit(f"Geen tokenbestand gevonden: {TOKEN_FILE}")
    token = TOKEN_FILE.read_text(encoding="utf-8-sig").strip()
    if not token:
        sys.exit(f"Tokenbestand is leeg: {TOKEN_FILE}")
    return token


def _request(method, url, body=None, content_type="application/vnd.api+json"):
    if not url.startswith(BASE):
        raise ValueError("Alleen verzoeken naar de Transifex API zijn toegestaan")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", "Bearer " + _token())
    req.add_header("Accept", "application/vnd.api+json")
    req.add_header("User-Agent", USER_AGENT)
    if data is not None:
        req.add_header("Content-Type", content_type)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 4:
                time.sleep(int(e.headers.get("Retry-After", "5")))
                continue
            try:
                detail = json.loads(e.read())
                msgs = [x.get("detail") or x.get("title", "") for x in detail.get("errors", [])]
                msg = "; ".join(m for m in msgs if m) or e.reason
            except Exception:
                msg = e.reason
            raise TxError(e.code, msg) from None


def _url(path, params=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return url


def get(path, params=None):
    return _request("GET", _url(path, params))


def get_all(path, params=None):
    """Haalt alle pagina's op; geeft (data, included) terug."""
    url = _url(path, params)
    data, included = [], []
    while url:
        page = _request("GET", url)
        data.extend(page.get("data", []))
        included.extend(page.get("included", []))
        url = (page.get("links") or {}).get("next")
    return data, included


# --- lezen -------------------------------------------------------------------

def language_stats(project_id, lang):
    data, _ = get_all("/resource_language_stats",
                      {"filter[project]": project_id, "filter[language]": f"l:{lang}"})
    return data


def translations(resource_id, lang):
    """Vertalingen van één resource met de bronstrings erbij, als platte lijst van dicts."""
    data, included = get_all("/resource_translations", {
        "filter[resource]": resource_id,
        "filter[language]": f"l:{lang}",
        "include": "resource_string",
    })
    strings = {s["id"]: s for s in included if s.get("type") == "resource_strings"}
    rows = []
    for t in data:
        sid = t["relationships"]["resource_string"]["data"]["id"]
        s = strings.get(sid, {}).get("attributes", {})
        a = t["attributes"]
        rows.append({
            "id": t["id"],
            "string_id": sid,
            "key": s.get("key"),
            "context": s.get("context"),
            "source": s.get("strings"),
            "pluralized": s.get("pluralized"),
            "developer_comment": s.get("developer_comment"),
            "occurrences": s.get("occurrences"),
            "character_limit": s.get("character_limit"),
            "string_hash": s.get("string_hash"),
            "translation": a.get("strings"),
            "reviewed": a.get("reviewed"),
            "proofread": a.get("proofread"),
            "finalized": a.get("finalized"),
            "datetime_translated": a.get("datetime_translated"),
            "datetime_reviewed": a.get("datetime_reviewed"),
        })
    return rows


def translation(translation_id):
    """Eén vertaling opnieuw ophalen (voor controle vóór upload en voor terugleescontrole)."""
    t = get("/resource_translations/" + urllib.parse.quote(translation_id, safe=""))["data"]
    return t["attributes"]


def glossary(lang, glossary_id="o:nextcloud:g:nextcloud_2016-06-29"):
    """Alle termen van de organisatie-glossary met de vertaling in `lang` (alleen lezen)."""
    terms, _ = get_all("/glossary_terms", {"filter[glossary]": glossary_id})
    trans, _ = get_all("/glossary_term_translations", {"filter[glossary]": glossary_id, "filter[language]": f"l:{lang}"})
    by_term = {t["relationships"]["glossary_term"]["data"]["id"]: t["attributes"] for t in trans}
    out = []
    for t in terms:
        a = t["attributes"]
        tr = by_term.get(t["id"], {})
        out.append({
            "term": a.get("term"), "part_of_speech": a.get("part_of_speech"), "note": a.get("note"),
            "case_sensitive": a.get("case_sensitive"), "tags": a.get("tags"),
            "translation": tr.get("translation"), "translation_note": tr.get("note"),
            "reviewed": tr.get("reviewed"), "id": t["id"],
        })
    return out


# --- schrijven (alleen via upload.py, na goedkeuring) -------------------------

def patch_translations(items):
    """items: lijst van (translation_id, strings_dict, reviewed_bool).

    Bulk-PATCH per 100; bij HTTP 409 valt hij terug op één voor één.
    Geeft per id 'ok' of een foutmelding terug. Zet nooit proofread, nooit reviewed=False.
    """
    results = {}
    for i in range(0, len(items), 100):
        chunk = items[i:i + 100]
        body = {"data": [_patch_obj(tid, strings, reviewed) for tid, strings, reviewed in chunk]}
        try:
            _request("PATCH", _url("/resource_translations"), body,
                     content_type='application/vnd.api+json;profile="bulk"')
            for tid, _, _ in chunk:
                results[tid] = "ok"
        except TxError as e:
            if e.status != 409:
                raise
            for tid, strings, reviewed in chunk:
                try:
                    _request("PATCH", _url("/resource_translations/" + urllib.parse.quote(tid, safe="")),
                             {"data": _patch_obj(tid, strings, reviewed)})
                    results[tid] = "ok"
                except TxError as e1:
                    results[tid] = str(e1)
    return results


def _patch_obj(tid, strings, reviewed):
    attrs = {}
    if strings is not None:
        attrs["strings"] = strings
    if reviewed:
        attrs["reviewed"] = True
    return {"type": "resource_translations", "id": tid, "attributes": attrs}


def post_comment(string_id, lang, message):
    body = {"data": {
        "type": "resource_string_comments",
        "attributes": {"message": message, "type": "comment"},
        "relationships": {
            "language": {"data": {"type": "languages", "id": f"l:{lang}"}},
            "resource_string": {"data": {"type": "resource_strings", "id": string_id}},
        },
    }}
    return _request("POST", _url("/resource_string_comments"), body)


# --- opdrachtregel (alleen lezen) --------------------------------------------

def _main(argv):
    out = None
    if "--out" in argv:
        i = argv.index("--out")
        out = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if not argv:
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    if cmd == "orgs":
        data, _ = get_all("/organizations")
        for o in data:
            print(o["id"], "|", o["attributes"].get("name"))
        return
    if cmd == "projects":
        data, _ = get_all("/projects", {"filter[organization]": args[0]})
        for p in data:
            print(p["id"], "|", p["attributes"].get("name"))
        return
    if cmd == "languages":
        data, _ = get_all(f"/projects/{args[0]}/languages")
        print(" ".join(sorted(l["attributes"]["code"] for l in data)))
        return
    if cmd == "stats":
        result = language_stats(args[0], args[1])
        if out:
            _write(out, result)
        tot = {"strings": 0, "translated": 0, "reviewed": 0}
        for r in result:
            a = r["attributes"]
            tot["strings"] += a["total_strings"]
            tot["translated"] += a["translated_strings"]
            tot["reviewed"] += a["reviewed_strings"]
        print(f"{len(result)} resources | strings {tot['strings']} | vertaald {tot['translated']} "
              f"| gereviewd {tot['reviewed']}")
        return
    if cmd == "glossary":
        rows = glossary(args[0])
        if not out:
            sys.exit("Gebruik --out <bestand.json>")
        _write(out, rows)
        import csv
        with open(pathlib.Path(out).with_suffix(".csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["term", "woordsoort", "toelichting (en)", "nederlands", "toelichting (nl)", "gereviewd"])
            for r in rows:
                w.writerow([r["term"], r["part_of_speech"], r["note"] or "", r["translation"] or "",
                            r["translation_note"] or "", r["reviewed"]])
        print(f"{len(rows)} termen, {sum(1 for r in rows if r['translation'])} met Nederlandse vertaling → {out}")
        return
    if cmd == "translations":
        rows = translations(args[0], args[1])
        if not out:
            sys.exit("Gebruik --out <bestand.json>")
        _write(out, rows)
        print(f"{len(rows)} strings geschreven naar {out}")
        return
    sys.exit(f"Onbekende opdracht: {cmd}")


def _write(path, obj):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    try:
        _main(sys.argv[1:])
    except TxError as e:
        sys.exit(str(e))
