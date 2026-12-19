"""Recette « ajouter un format » : YAML (.yaml et .yml) reconnu par le produit témoin `exemple`.

Étant donné un dossier avec des fichiers .yaml / .yml (casse quelconque), quand on lance `python -m exemple <dossier>
--json`, alors ils sont listés au format « YAML » et le code est 0.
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
    return p.returncode, p.stdout.decode("utf-8").replace("\r\n", "\n")


def test_yaml_et_yml_reconnus_code_0(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    for nom in ("a.yaml", "b.yml", "C.YML"):
        (d / nom).write_bytes(b"cle: valeur\n")
    code, out = lancer(d, "--json")
    assert code == 0
    data = json.loads(out)
    assert {(f["fichier"], f["format"]) for f in data["fichiers"]} == {
        ("a.yaml", "YAML"), ("b.yml", "YAML"), ("C.YML", "YAML")}


def test_catalogue_contient_yaml():
    sys.path.insert(0, str(ROOT / "src"))
    from exemple.formats import FORMATS
    assert FORMATS.get(".yaml") == "YAML" and FORMATS.get(".yml") == "YAML"
