"""Mechanische controle van voorstellen tegen de bron en tegen beslissingen.md.

Gebruik: python tools/check.py <proposals.json>
Schrijft per rij 'check' = 'ok', 'LET OP: …' of 'ERROR: …' terug in hetzelfde bestand.
ERROR  = opmaak/code wijkt af van de bron (maakt de app mogelijk kapot): eerst oplossen.
LET OP = mogelijk in strijd met een beslissing; de vertaler beoordeelt het.
Elke rij heeft minstens: source (str of {vorm: str}) en proposed (idem).
"""
import collections
import json
import re
import sys

NBSP = " "
_EXC = __import__("pathlib").Path(__file__).with_name("check_exceptions.json")
EXCEPTIONS = {k: v for k, v in json.loads(_EXC.read_text(encoding="utf-8")).items() if k != "_uitleg"} \
    if _EXC.exists() else {}

# --- wat exact gelijk moet blijven -------------------------------------------
PLACEHOLDER = re.compile(
    r"%%|%(?:\d+\$)?[-+ 0#]*\d*(?:\.\d+)?[sdfuxXoeEgGc]|%n|%\([A-Za-z_]\w*\)[sd]"  # printf / python
    r"|\$\{[A-Za-z0-9_.-]+\}"                                                    # ${name} (JS-template; ≠ {name})
    r"|\{\{\s*[^{}]+?\s*\}\}"                                                     # {{ user }}
    r"|\{[A-Za-z0-9_.$-]+\}"                                                      # {name}, {0}
    r"|\$[A-Za-z_]\w*"                                                            # $user
)
HTML_TAG = re.compile(r"<(/?)([a-zA-Z][\w:-]*)([^<>]*?)(/?)>")
HTML_ATTR_KEEP = re.compile(r"\b(href|src|class|id|target|rel|style|data-[\w-]+)\s*=\s*(\"[^\"]*\"|'[^']*')")
ENTITY = re.compile(r"&(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);")
BACKTICK = re.compile(r"`[^`\n]+`")
MD_LINK_TARGET = re.compile(r"\]\(([^)\s]+)\)")
MD_BOLD = re.compile(r"\*\*|__")
MD_ITALIC = re.compile(r"(?<![*\w])\*(?![*\s])|(?<![_\w])_(?![_\s])")
URL = re.compile(r"(?:https?|ftp)://[^\s<>\"')\]]+|www\.[^\s<>\"')\]]+")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LITERAL_ESCAPE = re.compile(r"\\[ntr\\\"']")
QUOTE_MARKS = re.compile(r"[“”„»«\"]")  # aanhalingstekens zoals de bron (beslissingen.md); ' en ’ (apostrof) tellen niet
LINE_PREFIX = re.compile(r"^(\s*(?:[-*+]|\d+[.)]|#{1,6}|>)\s+)")

# --- vastgelegde beslissingen (beslissingen.md) ---------------------------------
ERRORS_NL = [
    (re.compile(r"\b(u|uw|U|Uw)\b"), "aanspreekvorm: je/jij/jouw, niet u/uw"),
    (re.compile(r"\.\.\."), "beletselteken: gebruik het teken …"),
    (re.compile(r"(?<=\S) {2,}(?=\S)"), "dubbele spatie midden in de tekst"),
]
WARN_NL = [
    (re.compile(r"\b[Tt]ags?\b"), "tag → label (behalve HTML-/Git-tags)"),
    (re.compile(r"\b[Ss]hares?\b"), "share (zn.) → deling (behalve SMB-share)"),
    (re.compile(r"\s&\s"), "& → en (behalve merknamen en code)"),
    (re.compile(r"\b(ge)?encrypt\w*|\bencryptie\w*", re.I), "encryption → versleuteling"),
    (re.compile(r"\b(QR|PDF|URL|IP|CSV|PNG|JPG|HTML|SMS|LDAP|SSL|TLS) (code|codes|bestand|bestanden|adres|adressen|sleutel|link|links|bericht|berichten|formaat|document|documenten|certificaat|server|verbinding)\b"), "afkorting + woord: koppelteken (QR-code)"),
    (re.compile(r"provisi\w*|\b(ge)?(de)?provision\w*", re.I), "provisioning → inrichten / inrichting"),
    (re.compile(r"\b(server|client)[- ]side\b|\bfull[- ]disk\b", re.I), "server-side → aan serverzijde; full-disk → volledige schijf…"),
    (re.compile(r"\b[Aa]pp-[a-z]"), "app-samenstelling aaneen (appwachtwoord)"),
    (re.compile(r"\bAI(?=[a-z])|\bAI (apps?|taken|taak|functies?|functionaliteit|modellen?|providers?|integraties?|chat|tekst|afbeeldingen?)\b"), "afkorting + woord: AI-… met koppelteken"),
    (re.compile(r"\b[Ll]ogin(naam)?\b|\binlognaam\b"), "Login (zn.) → gebruikersnaam"),
    (re.compile(r"\b([Ii]nput|[Oo]utput)\b"), "input/output → invoer/uitvoer"),
    (re.compile(r"a\.u\.b\.|\balsjeblieft\b|\balstublieft\b", re.I), "please: weglaten of herschrijven"),
    (re.compile(r"\bNextcloud (?!(?:niet|te|mag|mogen|heeft|hebben|is|zijn|wordt|worden|werkt|werken|weer|kan|kunnen|"
                r"moet|moeten|zal|zullen|ziet|gebruikt|biedt|de|het|een|en|of|in|op|om|voor|met|naar|via|van|die|dat|als|"
                r"aan|bij|tot|uit|ook|nog|al|wel|zelf|core)\b)[a-z]"),
     "samenstelling: Nextcloud-… met koppelteken?"),
    (re.compile(r"\b(ge)?extrahe\w*", re.I), "extract: herkennen/bepalen/halen uit, niet extraheren"),
    (re.compile(r"\bgereedschap\w*", re.I), "tool → tool (AI)"),
    (re.compile(r"\b(aan(ge)?maken|aangemaakt|aanmaak\w*|creëer\w*|creëren|gecreëerd)\b", re.I), "create → maken"),
    (re.compile(r"\w*plank\w*", re.I), "board → bord (Deck)"),
    (re.compile(r"\bde sjabloon\b", re.I), "template → het sjabloon"),
    (re.compile(r"\bpersoonlijke voornaamwoorden\b", re.I), "pronouns → voornaamwoorden"),
    (re.compile(r"\bmoderatoren\b", re.I), "moderator → meervoud moderators"),
    (re.compile(r"\b(klonen|kloon|gekloond)\b", re.I), "clone → dupliceren"),
    (re.compile(r"\w*kalender\w*", re.I), "calendar → agenda"),
    (re.compile(r"\b(gebeurtenis\w*|evenement\w*)", re.I), "event: agenda → afspraak; festival e.d. → evenement; systeem/Flow → gebeurtenis"),
    (re.compile(r"\b(genodigde\w*|aanwezigen)\b", re.I), "attendee → deelnemer"),
    (re.compile(r"\bkamer(s|naam|type)?\b", re.I), "room → ruimte"),
    (re.compile(r"\b(embed|insluit)[- ]?code\b", re.I), "embed code → invoegcode"),
    (re.compile(r"\brijke tekst\b", re.I), "rich text → opgemaakte tekst"),
    (re.compile(r"\b(ge)?(sluimer\w*|snooze\w*|gesnoozed)", re.I), "snooze → uitstellen"),
    (re.compile(r"\b(ge)?transcribe(er|ert|erd|erde|ren)\w*", re.I), "transcribe → transcriptie (werkwoord vermijden)"),
    (re.compile(r"\bcontacten\b", re.I), "contact → contactpersoon"),
    (re.compile(r"vergaderruimte", re.I), "breakout room → aparte ruimte, room → ruimte"),
    (re.compile(r"\bconversatie", re.I), "conversation → gesprek; thread → thread"),
    (re.compile(r"\btelefoongesprek", re.I), "call → oproep"),
    (re.compile(r"\b(@-)?benoeming|\bvernoem", re.I), "mention → vermelden / vermelding"),
    (re.compile(r"\bmarkering(en)?\b", re.I), "tag → label"),
    (re.compile(r"\bremote[- ]?adres\w*", re.I), "remote address → extern adres"),
    (re.compile(r"\bregionale instelling(en)?\b", re.I), "locale → landinstelling"),
    (re.compile(r"\b(eerste|laatste) (login|aanmelding)\b", re.I), "login (moment) → ingelogd"),
    (re.compile(r"\bbruteforce[- ]?(begrenzing|begrensd)|\bafgeremd\b", re.I), "throttle → vertraagd/vertraging"),
    (re.compile(r"\btwee(traps|de[- ]factor)[- ]?(authenticatie|verificatie)|\btweetraps\w*", re.I),
     "two-factor authentication → tweestapsverificatie"),
    (re.compile(r"^admin$|\badmins?\b(?!-)", re.I), "admin → beheerder"),
    (re.compile(r"\bupdaten\b|\bgeüpdatet\b", re.I), "update → bijwerken (Microsoft-terminologie)"),
    (re.compile(r"\b(leegmaken|schoonmaken) op afstand\b|\btoestel(len)?\b", re.I), "wissen op afstand / apparaat"),
]


def _forms(v):
    return v if isinstance(v, dict) else {"other": v}


def _multiset(rx, s, group=0):
    return collections.Counter(m.group(group) if group else m.group(0) for m in rx.finditer(s))


def _html_sig(s):
    sig = collections.Counter()
    for m in HTML_TAG.finditer(s):
        attrs = tuple(sorted(a.group(0).replace(" ", "") for a in HTML_ATTR_KEEP.finditer(m.group(3))))
        sig[(m.group(1), m.group(2).lower(), attrs, m.group(4))] += 1
    return sig


def _diff(name, a, b):
    if a == b:
        return None
    missing = list((a - b).elements())
    extra = list((b - a).elements())
    parts = []
    if missing:
        parts.append(f"mist {missing}")
    if extra:
        parts.append(f"extra {extra}")
    return f"{name}: " + ", ".join(parts)


DOCS_LANG = re.compile(r"(docs\.nextcloud\.com/server/[^/\s]+/(?:user|admin)_manual/)(?:en|nl)/")


def check_pair(src, tr):
    errs, warns = [], []
    # Beslissing vertaler 01-12-2026: links naar de Nextcloud-handleiding mogen naar de Nederlandse versie (/nl/)
    src, tr = DOCS_LANG.sub(r"\1nl/", src), DOCS_LANG.sub(r"\1nl/", tr)
    for name, rx in (("placeholder", PLACEHOLDER), ("code tussen backticks", BACKTICK),
                     ("HTML-entiteit", ENTITY), ("URL", URL), ("e-mailadres", EMAIL),
                     ("escape-teken", LITERAL_ESCAPE), ("vet (**/__)", MD_BOLD), ("cursief (*/_)", MD_ITALIC),
                     ("aanhalingstekens", QUOTE_MARKS)):
        d = _diff(name, _multiset(rx, src), _multiset(rx, tr))
        if d:
            errs.append(d)
    d = _diff("link-doel", _multiset(MD_LINK_TARGET, src, 1), _multiset(MD_LINK_TARGET, tr, 1))
    if d:
        errs.append(d)
    # Witruimte tussen twee placeholders die in de bron naast elkaar staan (bv. "{temperature} {unit}")
    for m in re.finditer(r"(?=(" + PLACEHOLDER.pattern + r")(\s*)(" + PLACEHOLDER.pattern + r"))", src):
        p1, p2 = m.group(1), m.groups()[-1]
        sep = src[m.start() + len(p1):].split(p2, 1)[0]
        if sep.strip():
            continue
        t = re.search(re.escape(p1) + r"(\s*)" + re.escape(p2), tr)
        if t and t.group(1) != sep:
            errs.append(f"witruimte tussen {p1} en {p2} wijkt af van de bron")
    if _html_sig(src) != _html_sig(tr):
        errs.append("HTML-tags wijken af (tags, href/src/class of zelfsluitend)")

    # regels: aantal, lege regels, inspringing en lijst-/kopteken per regel
    ls, lt = src.split("\n"), tr.split("\n")
    if len(ls) != len(lt):
        errs.append(f"aantal regels {len(ls)} ≠ {len(lt)}")
    else:
        for i, (a, b) in enumerate(zip(ls, lt), 1):
            if (a.strip() == "") != (b.strip() == ""):
                errs.append(f"regel {i}: lege regel wijkt af")
            ia, ib = a[: len(a) - len(a.lstrip())], b[: len(b) - len(b.lstrip())]
            if ia != ib:
                errs.append(f"regel {i}: inspringing wijkt af")
            pa, pb = LINE_PREFIX.match(a), LINE_PREFIX.match(b)
            if (pa and pa.group(1)) != (pb and pb.group(1)):
                errs.append(f"regel {i}: lijst-/kopteken wijkt af")
    lead_s, lead_t = src[: len(src) - len(src.lstrip())], tr[: len(tr) - len(tr.lstrip())]
    trail_s, trail_t = src[len(src.rstrip()):], tr[len(tr.rstrip()):]
    if lead_s != lead_t or trail_s != trail_t:
        errs.append("witruimte aan begin/eind wijkt af")

    # beletselteken met harde spatie
    if re.search(r"[  ](…|\.\.\.)", src) and not re.search(NBSP + "…", tr):
        errs.append("beletselteken: bron heeft spatie vóór …, gebruik harde spatie + …")
    if re.search(r" …", tr):
        errs.append("gewone spatie vóór …: gebruik een harde spatie")

    # eindteken en beginhoofdletter
    end_s, end_t = src.rstrip()[-1:], tr.rstrip()[-1:]
    if (end_s in ".:!?…") != (end_t in ".:!?…") or (end_s in ".:!?" and end_s != end_t):
        warns.append(f"eindteken bron '{end_s}' vs voorstel '{end_t}'")
    fs = next((c for c in PLACEHOLDER.sub("", src) if c.isalpha()), "")
    ft = next((c for c in PLACEHOLDER.sub("", tr) if c.isalpha()), "")
    starts_special = re.match(r"\s*(" + PLACEHOLDER.pattern + r"|@|\d)", tr) or re.match(r"\s*(@|\d)", src)
    if fs and ft and fs.isupper() != ft.isupper() and not starts_special:
        warns.append("beginhoofdletter wijkt af van de bron")

    # beslissingen
    plain = BACKTICK.sub("§", PLACEHOLDER.sub("§", tr))
    for rx, msg in ERRORS_NL:
        if rx.search(plain):
            errs.append(msg)
    for rx, msg in WARN_NL:
        if rx.search(plain):
            warns.append(msg)
    if is_imperative_button(src, tr):
        warns.append("knop/label in gebiedende wijs: infinitief gebruiken")
    return errs, warns


# Gebiedende wijs als eerste woord van een korte knop/label (geen instructie in lopende tekst)
IMP_NL = re.compile(
    r"(Toon|Verberg|Bewerk|Verwijder|Hernoem|Verplaats|Kies|Selecteer|Sorteer|Deel|Draai|Bewaar|Download|"
    r"Upload|Zoek|Maak|Voeg|Open|Sluit|Kopieer|Annuleer|Stel|Ga|Zet|Herstel|Wis|Laad|Bekijk|Start|Stop|"
    r"Markeer|Pas|Vernieuw|Ververs|Creëer|Wijzig|Sla|Leeg|Schakel|Activeer|Deactiveer|Genereer|Vertaal|"
    r"Beheer|Exporteer|Importeer|Registreer|Verstuur|Verzend|Stuur|Plan|Beantwoord|Speel|Pauzeer|Spiegel|"
    r"Hef|Verlaat|Word|Koppel|Ontkoppel|Blokkeer|Deblokkeer|Archiveer|Dupliceer|Vergroot|Verklein|Verberg|"
    r"Bevestig|Probeer|Verbind|Accepteer|Weiger|Neem|Geef|Meld|Vind|Kopieer|Plak|Knip|Print|Druk)\b")
IMP_EN = re.compile(r"[A-Z][a-z]+\b")


def is_imperative_button(src, tr):
    """Kort label (≤ 60 tekens, geen zin): bron begint met een werkwoord, vertaling met een gebiedende wijs."""
    s, t = src.strip(), tr.strip()
    if not t or len(s) > 60 or "\n" in s or s.endswith((".", "?", "!", ":")):
        return False
    if re.search(r",| to | so | if | om | zodat | als | die | dat ", t):
        return False  # waarschijnlijk een instructie in lopende tekst
    return bool(IMP_NL.match(t) and IMP_EN.match(s))


def _length(src, tr, limit):
    """Lengte: harde grens uit Transifex (character_limit) = ERROR; korte UI-tekst veel langer dan de bron = LET OP."""
    if limit and len(tr) > limit:
        return [f"te lang: {len(tr)} tekens, maximum {limit}"], []
    if len(src) <= 25 and len(tr) > max(len(src) * 1.6, len(src) + 12):
        return [], [f"veel langer dan de bron ({len(src)} → {len(tr)} tekens): past het in de interface?"]
    return [], []


def check_row(row):
    if not row.get("proposed"):
        return "ERROR: geen voorstel"
    src, prop = _forms(row["source"]), _forms(row["proposed"])
    errs, warns = [], []
    for form, t in prop.items():
        e, w = _length(src.get(form) or src.get("other") or "", t, row.get("character_limit"))
        errs += e
        warns += w
    if len(src) > 1 and set(prop) != {"one", "other"}:
        errs.append(f"meervoud: Nederlands heeft vormen one + other, voorstel heeft {sorted(prop)}")
    for form, t in prop.items():
        s = src.get(form) or src.get("other") or next(iter(src.values()))
        e, w = check_pair(s, t)
        errs += [f"[{form}] {x}" if len(prop) > 1 else x for x in e]
        warns += [f"[{form}] {x}" if len(prop) > 1 else x for x in w]
    src_key = src.get("other") if isinstance(row["source"], dict) else row["source"]
    ignore = EXCEPTIONS.get(src_key, {}).get("negeer", [])
    if ignore:
        errs = [e for e in errs if not any(i in e for i in ignore)]
        warns = [w for w in warns if not any(i in w for i in ignore)]
    if errs:
        return "ERROR: " + "; ".join(errs + warns)
    if warns:
        return "LET OP: " + "; ".join(warns)
    return "ok"


def main(path):
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    n_err = 0
    for i, row in enumerate(rows, 1):
        row["check"] = check_row(row)
        if row["check"] != "ok":
            print(f"{row.get('nr', i):3}. {row['check']}")
            n_err += row["check"].startswith("ERROR")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"{len(rows)} rijen, {n_err} met ERROR")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
