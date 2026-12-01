"""Staat een bronstring nog in de code van main of van een versie die gebruikers draaien?

Gebruik als module:
    from incode import Code
    code = Code.server(["lib", "apps/settings"])          # main + stable33..35 (repos/server-stable/)
    code = Code.app("deck", release="v1.19.3")            # main + release-tag van een app-clone
    code.where("Some source string")                      # → ["main", "stable35"] of []

Zoekt op de eerste regel van de bron (max. 40 tekens), zodat ook strings met regelovergangen (\\n in PHP) en
lichte verschillen in escaping gevonden worden. Alleen lezen.
"""
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXT = (".php", ".vue", ".js", ".ts", ".xml")


def _read_dir(base, subdirs):
    parts = []
    for sd in subdirs:
        d = base / sd
        if d.exists():
            for p in d.rglob("*"):
                if p.is_file() and p.suffix in EXT and "node_modules" not in p.parts and "l10n" not in p.parts:
                    parts.append(p.read_text(encoding="utf-8", errors="ignore"))
    return _norm("\n".join(parts))


def _read_ref(repo, ref, subdirs):
    files = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", ref], capture_output=True,
                           text=True).stdout.split()
    files = [f for f in files if any(f.startswith(sd + "/") for sd in subdirs) and f.endswith(EXT) and "/l10n/" not in f]
    parts = [subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{f}"], capture_output=True).stdout
             .decode("utf-8", "ignore") for f in files]
    return _norm("\n".join(parts))


def _norm(text):
    return text + "\n" + text.replace("\\n", "\n").replace('\\"', '"').replace("\\'", "'").replace("\\u2026", "…")


def _key(source):
    return source.split("\n")[0][:40]


class Code:
    def __init__(self, versions):
        self.versions = versions  # {naam: tekst}

    @classmethod
    def server(cls, subdirs, stables=("stable33", "stable34", "stable35")):
        v = {"main": _read_dir(ROOT / "repos/nextcloud-l10n", subdirs)}
        for s in stables:
            v[s] = _read_dir(ROOT / "repos/server-stable" / s, subdirs)
        return cls(v)

    @classmethod
    def app(cls, name, release=None, subdirs=("src", "lib", "templates", "appinfo")):
        repo = ROOT / "repos/nextcloud-apps" / name
        v = {"main": _read_dir(repo, subdirs)}
        if release:
            v[release] = _read_ref(repo, release, subdirs)
        return cls(v)

    def where(self, source):
        k = _key(source)
        if len(source) < 30 and "\n" not in source:
            # korte strings: alleen als volledige string tussen aanhalingstekens (anders matcht 'installed' overal)
            pats = ["'" + source + "'", '"' + source + '"']
            return [name for name, text in self.versions.items() if any(p in text for p in pats)]
        return [name for name, text in self.versions.items() if k in text]
