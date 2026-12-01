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


CACHE = pathlib.Path(__file__).resolve().parent.parent / "repos" / ".incode-cache"


def _prefetch(repo, ref):
    """In een gedeeltelijke clone (--filter=blob:none) haalt git ontbrekende bestanden één voor één op; voor een
    grote app duurt dat meer dan 10 minuten. Een losse worktree uitchecken haalt ze in één keer op (~15 s)."""
    wt = pathlib.Path(repo).parent / f".wt-{pathlib.Path(repo).name}-{ref}"
    if not wt.exists():
        subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(wt), ref],
                       capture_output=True)


def _read_ref(repo, ref, subdirs):
    """Code van een tag/branch. Cache per commit-sha (een tag verandert niet), en alle bestanden in één
    git-proces (cat-file --batch) in plaats van één 'git show' per bestand."""
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", ref + "^{commit}"], capture_output=True,
                         text=True).stdout.strip()
    cache = CACHE / f"{pathlib.Path(repo).name}-{sha}-{'_'.join(subdirs)}.txt"
    if sha and cache.exists():
        return cache.read_text(encoding="utf-8")
    files = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", ref], capture_output=True,
                           text=True).stdout.split("\n")
    files = [f for f in files if any(f.startswith(sd + "/") for sd in subdirs) and f.endswith(EXT) and "/l10n/" not in f]
    out = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"], input="".join(f"{ref}:{f}\n" for f in files)
                         .encode("utf-8"), capture_output=True).stdout
    text = _norm(out.decode("utf-8", "ignore"))
    if sha:
        CACHE.mkdir(parents=True, exist_ok=True)
        cache.write_text(text, encoding="utf-8", newline="\n")
    return text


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
        """release: één tag of een lijst/tuple van tags (bv. de nieuwste release per ondersteunde serverversie)."""
        repo = ROOT / "repos/nextcloud-apps" / name
        v = {"main": _read_dir(repo, subdirs)}
        for rel in ([release] if isinstance(release, str) else (release or [])):
            _prefetch(repo, rel)
            v[rel] = _read_ref(repo, rel, subdirs)
        return cls(v)

    def where(self, source):
        k = _key(source)
        if len(source) < 30 and "\n" not in source:
            # korte strings: alleen als volledige string tussen aanhalingstekens (anders matcht 'installed' overal)
            pats = ["'" + source + "'", '"' + source + '"']
            return [name for name, text in self.versions.items() if any(p in text for p in pats)]
        return [name for name, text in self.versions.items() if k in text]
