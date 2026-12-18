"""Produit témoin `exemple` : critères d'acceptation (noyau de tests du hook, [tests].noyau de factory.toml).

Étant donné un dossier, quand on lance `python -m exemple <dossier> [--json]`, alors chaque fichier est listé avec son
format (catalogue src/exemple/formats.py). Codes : 0 tout reconnu ; 1 au moins un format inconnu ; 2 dossier absent.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def lancer(*args):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([sys.executable, "-m", "exemple", *map(str, args)], capture_output=True, env=env)
    return p.returncode, p.stdout.decode("utf-8").replace("\r\n", "\n"), p.stderr.decode("utf-8").replace("\r\n", "\n")


def dossier(tmp_path, fichiers):
    for nom in fichiers:
        f = tmp_path / "d" / nom
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x\n")
    return tmp_path / "d"


def test_nominal_tous_reconnus_code_0(tmp_path):
    code, out, _ = lancer(dossier(tmp_path, ["a.csv", "b/c.md", "D.JSON"]), "--json")
    assert code == 0
    data = json.loads(out)
    assert data["code_sortie"] == 0
    assert {(f["fichier"], f["format"]) for f in data["fichiers"]} == {
        ("a.csv", "CSV"), ("b/c.md", "Markdown"), ("D.JSON", "JSON")}


def test_negatif_format_inconnu_code_1(tmp_path):
    code, out, _ = lancer(dossier(tmp_path, ["a.csv", "image.xyz", "sans_extension"]), "--json")
    assert code == 1
    data = json.loads(out)
    assert data["code_sortie"] == 1
    formats = {f["fichier"]: f["format"] for f in data["fichiers"]}
    assert formats == {"a.csv": "CSV", "image.xyz": None, "sans_extension": None}


def test_echec_dossier_absent_code_2(tmp_path):
    code, out, err = lancer(tmp_path / "absent", "--json")
    assert code == 2
    assert json.loads(out)["code_sortie"] == 2
    code, out, err = lancer(tmp_path / "absent")
    assert code == 2 and "introuvable" in err


def test_dossier_vide_code_0(tmp_path):
    (tmp_path / "vide").mkdir()
    code, out, _ = lancer(tmp_path / "vide", "--json")
    assert code == 0 and json.loads(out) == {"code_sortie": 0, "fichiers": []}


def test_sortie_json_deterministe_triee_par_chemin(tmp_path):
    d = dossier(tmp_path, ["z.txt", "a/b.csv", "m.md", "a.json"])
    sorties = {lancer(d, "--json")[1] for _ in range(3)}
    assert len(sorties) == 1
    chemins = [f["fichier"] for f in json.loads(sorties.pop())["fichiers"]]
    assert chemins == sorted(chemins)


def test_sortie_texte(tmp_path):
    code, out, _ = lancer(dossier(tmp_path, ["a.csv", "b.xyz"]))
    assert code == 1
    assert "a.csv : CSV" in out.splitlines() and "b.xyz : format inconnu" in out.splitlines()
    assert "2 fichier(s), 1 de format inconnu" in out


def test_catalogue_extensions_en_minuscules_avec_point():
    sys.path.insert(0, str(ROOT / "src"))
    from exemple.formats import FORMATS
    assert FORMATS and all(k.startswith(".") and k == k.lower() for k in FORMATS)
    assert all(isinstance(v, str) and v for v in FORMATS.values())
