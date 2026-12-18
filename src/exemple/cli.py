"""exemple <dossier> [--json] : liste les fichiers du dossier (sous-dossiers compris) et leur format.

Codes : 0 tous les formats reconnus ; 1 au moins un fichier de format inconnu ; 2 dossier absent ou illisible.
Sortie déterministe : fichiers triés par chemin relatif (séparateur « / »).
"""
import argparse
import json
import sys
from pathlib import Path

from exemple.formats import FORMATS


def analyser(dossier):
    racine = Path(dossier)
    if not racine.is_dir():
        raise OSError(f"dossier introuvable : {dossier}")
    fichiers = []
    for f in sorted(racine.rglob("*"), key=lambda p: p.relative_to(racine).as_posix()):
        if f.is_file():
            fichiers.append({"fichier": f.relative_to(racine).as_posix(),
                             "format": FORMATS.get(f.suffix.lower())})
    return fichiers


def main(argv=None):
    ap = argparse.ArgumentParser(prog="exemple", description=__doc__.splitlines()[0])
    ap.add_argument("dossier")
    ap.add_argument("--json", action="store_true", help="sortie JSON")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        fichiers = analyser(args.dossier)
    except OSError as e:
        code = 2
        if args.json:
            print(json.dumps({"code_sortie": code, "erreur": str(e), "fichiers": []}, ensure_ascii=False))
        else:
            print(f"erreur : {e}", file=sys.stderr)
        return code
    code = 1 if any(f["format"] is None for f in fichiers) else 0
    if args.json:
        print(json.dumps({"code_sortie": code, "fichiers": fichiers}, ensure_ascii=False))
    else:
        for f in fichiers:
            print(f"{f['fichier']} : {f['format'] or 'format inconnu'}")
        print(f"{len(fichiers)} fichier(s), {sum(f['format'] is None for f in fichiers)} de format inconnu")
    return code
