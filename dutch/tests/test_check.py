"""Tests voor check.py. Draai: python tools/test_check.py  (moet eindigen met 'alle tests geslaagd')."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
from check import check_row  # noqa: E402

NB = " "
CASES = [
    # (bron, voorstel, verwacht begin van de uitkomst)
    ("Hello {name}", "Hallo {naam}", "ERROR"),                                   # vertaalde variabelenaam
    ("Hello {name}", "Hallo {name}", "ok"),
    ("E.g. {pronounsExample}", "Bijvoorbeeld ${pronounsExample}", "ERROR"),      # extra $ maakt placeholder kapot
    ("%1$s shared %2$s", "%1$s heeft gedeeld", "ERROR"),                          # placeholder kwijt
    ("%1$s shared %2$s", "%2$s gedeeld door %1$s", "ok"),                         # volgorde mag wisselen
    ("{{ user }} joined", "{{ gebruiker }} is toegevoegd", "ERROR"),
    ("Line one<br>Line two", "Regel een Regel twee", "ERROR"),                    # <br> kwijt
    ("Line one<br>Line two", "Regel een<br>Regel twee", "ok"),
    ('Read <a href="https://x.org">docs</a>', 'Lees <a href="https://y.org">documentatie</a>', "ERROR"),
    ('Read <a href="https://x.org">docs</a>', 'Lees de <a href="https://x.org">documentatie</a>', "ok"),
    ('<span title="Hello">Hi</span>', '<span title="Hallo">Hoi</span>', "ok"),  # title mag vertaald
    ("This is **important**", "Dit is belangrijk", "ERROR"),                      # vet kwijt
    ("This is **important**", "Dit is **belangrijk**", "ok"),
    ("See [the docs](https://x.org/a)", "Zie [de documentatie](https://x.org/a)", "ok"),
    ("See [the docs](https://x.org/a)", "Zie [de documentatie](https://x.org/b)", "ERROR"),
    ("First line\n\nSecond line", "Eerste regel\nTweede regel", "ERROR"),        # lege regel kwijt
    ("First line\n\nSecond line", "Eerste regel\n\nTweede regel", "ok"),
    ("- item one\n- item two", "item een\n- item twee", "ERROR"),                 # lijstteken kwijt
    ("Run `occ files:scan`", "Voer `occ bestanden:scan` uit", "ERROR"),           # commando vertaald
    ("Run `occ files:scan`", "Voer `occ files:scan` uit", "ok"),
    ("Loading" + NB + "…", "Laden…", "ERROR"),                                    # harde spatie kwijt
    ("Loading" + NB + "…", "Laden" + NB + "…", "ok"),
    ("Loading …", "Laden …", "ERROR"),                                            # gewone spatie
    ("Loading...", "Laden...", "ERROR"),                                          # drie puntjes
    ("Do you want to save?", "Wilt u opslaan?", "ERROR"),                          # u
    ("Save file", "Bestand opslaan", "ok"),
    ("Save file", "bestand opslaan", "LET OP"),                                   # hoofdletter
    ("Add tag", "Tag toevoegen", "LET OP"),                                       # tag → label
    ("Not found.", "Niet gevonden", "LET OP"),                                    # eindteken
    (" padded ", "opgevuld", "ERROR"),                                            # witruimte
    ("50%% done", "50% klaar", "ERROR"),
    ("Value: %s", "Waarde: %s", "ok"),
    ("Use trusted_domains", "Gebruik trusted_domains", "ok"),                     # underscore in woord
    ("Click on “{newnote}”.", "Klik op \"{newnote}\".", "ERROR"),                # aanhalingstekens anders dan bron
    ("Click on “{newnote}”.", "Klik op “{newnote}”.", "ok"),
    ("Wiping »%s«", "Leegmaken \"%s\"", "ERROR"),
    ("Upload PDFs", "PDF's uploaden", "ok"),                                      # apostrof telt niet mee
    ("* item\n  more", "* punt\n  meer", "ok"),                                    # inspringing is geen dubbele spatie
    ("Connect to Nextcloud", "Met Nextcloud te verbinden", "ok"),                  # geen samenstelling
    ("Nextcloud configuration", "Nextcloud configuratie", "LET OP"),              # wel samenstelling
    ("Token expired. Reload.", "Token verlopen.  Herlaad.", "ERROR"),             # dubbele spatie tussen woorden
    ("Create breakout rooms", "Aparte vergaderruimtes maken", "LET OP"),          # breakout room → aparte ruimte
    ("Move thread", "Conversatie verplaatsen", "LET OP"),                         # thread → thread
    ("Notify about calls", "Melding over telefoongesprekken", "LET OP"),          # call → oproep
    ("@-mentions only", "Alleen @-benoemingen", "LET OP"),                        # mention → vermelding
    ("Show all locations", "Toon alle locaties", "LET OP"),                       # knop in gebiedende wijs
    ("Show all locations", "Alle locaties weergeven", "ok"),
    ("Help & privacy", "Help & privacy", "LET OP"),                              # & → en
    ("Help & privacy", "Help en privacy", "ok"),
    ("Encryption", "Encryptie", "LET OP"),                                        # encryption → versleuteling
    ("Encrypted files", "Versleutelde bestanden", "ok"),
    ("App password", "App-wachtwoord", "LET OP"),                                # app-samenstelling aaneen
    ("App password", "Appwachtwoord", "ok"),
    ("AI tasks", "AI taken", "LET OP"),                                            # AI-… met koppelteken
    ("AI tasks", "AI-taken", "ok"),
    ("Server-side encryption", "Server-side versleuteling", "LET OP"),            # aan serverzijde
    ("Server-side encryption", "Versleuteling aan serverzijde", "ok"),
    ("Account provisioning", "Account provisie", "LET OP"),                      # provisioning → inrichten
    ("Account provisioning", "Accounts inrichten", "ok"),
    ("{temperature} {unit} rain", "{temperature}{unit} regen", "ERROR"),             # spatie tussen placeholders
    ("{temperature} {unit} rain", "{temperature} {unit} regen", "ok"),
    ("Log in with QR code", "Inloggen met QR code", "LET OP"),                      # QR-code
    ("Log in with QR code", "Inloggen met QR-code", "ok"),
]
PLURAL = [
    ({"one": "%n file", "other": "%n files"}, {"one": "%n bestand", "other": "%n bestanden"}, "ok"),
    ({"one": "%n file", "other": "%n files"}, {"other": "%n bestanden"}, "ERROR"),
    ({"one": "%n file", "other": "%n files"}, {"one": "1 bestand", "other": "%n bestanden"}, "ERROR"),
]

LENGTH = [  # (bron, voorstel, character_limit, verwacht)
    ("Save", "Opslaan", 10, "ok"),
    ("Save", "Wijzigingen opslaan", 10, "ERROR"),          # harde grens
    ("Open", "De geselecteerde map openen", None, "LET OP"),  # kort label veel langer
    ("Could not create account", "Het account kon niet worden gemaakt", None, "ok"),
]

fail = 0
for src, prop, limit, want in LENGTH:
    got = check_row({"source": src, "proposed": prop, "character_limit": limit})
    if not got.startswith(want):
        fail += 1
        print(f"FOUT (lengte): {src!r} → {prop!r}\n   verwacht {want}, kreeg {got}")
for src, prop, want in CASES + PLURAL:
    got = check_row({"source": src, "proposed": prop})
    if not got.startswith(want):
        fail += 1
        print(f"FOUT: {src!r} → {prop!r}\n   verwacht {want}, kreeg {got}")
print("alle tests geslaagd" if not fail else f"{fail} tests mislukt")
sys.exit(1 if fail else 0)
