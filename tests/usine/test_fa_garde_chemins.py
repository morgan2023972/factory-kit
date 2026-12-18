"""Critères Kit 1.0 FA2, FA3, FA4 pour garde-chemins.

Le bloc run: de l'étape de garde-chemins.yml est exécuté sous le shell de GitHub (bash --noprofile --norc -eo pipefail)
avec un faux gh en tête du PATH : il sert le factory.toml de la base (API contents, ?ref=<base>), la liste des fichiers
de la PR et ses métadonnées, et note ses appels. Aucun accès réseau.
"""
import json
import re

import pytest

from aides import ROOT, bloc_run, etape_de, executer_sous_bash, faux_outil

WORKFLOW = "garde-chemins.yml"
BASE_SHA = "b" * 40
HEAD_SHA = "h" * 40

FAUX_GH = r'''
import json
import os
import sys

args = sys.argv[1:]
with open(os.environ["FAUX_GH_JOURNAL"], "ab") as f:
    f.write((json.dumps(args, ensure_ascii=False) + "\n").encode("utf-8"))
point = next((a for a in args if a.startswith("repos/")), "")
if "/contents/factory.toml" in point:
    chemin = os.environ.get("FAUX_TOML_BASE", "")
    if not chemin or not os.path.isfile(chemin):
        sys.stderr.write("gh: Not Found (HTTP 404)\n")
        sys.exit(1)
    with open(chemin, "rb") as f:
        sys.stdout.buffer.write(f.read())
elif point.endswith("/files"):
    with open(os.environ["FAUX_FICHIERS"], "rb") as f:
        sys.stdout.buffer.write(f.read())
elif "--jq" in args and args[args.index("--jq") + 1] == ".changed_files":
    print(os.environ["FAUX_ATTENDUS"])
elif "--jq" in args and args[args.index("--jq") + 1] == ".head.sha":
    print(os.environ["FAUX_HEAD"])
else:
    sys.exit(9)
'''

CONFIG_A = """[chemins]
proteges = ["tests/"]
autorises = ["src/", "README.md"]
pr_autorises = ["tests/", "src/", "README.md"]
interdits_pr = [".github/"]
"""

CONFIG_B = """[chemins]
proteges = ["tests/"]
autorises = ["app/", "docs/"]
pr_autorises = ["tests/", "app/", "docs/"]
interdits_pr = [".github/"]
"""


def garde(tmp_path, fichiers, config_base=CONFIG_A, attendus=None):
    """Exécute l'étape. `config_base` : texte du factory.toml de la base, ou None (absent de la base)."""
    binaires = tmp_path / "bin"
    faux_outil(binaires, "gh", FAUX_GH)
    temp = tmp_path / "runner_temp"
    temp.mkdir()
    liste = tmp_path / "fichiers.tsv"
    liste.write_bytes("".join(f"{n}\t{a}\n" for n, a in fichiers).encode("utf-8"))
    env = {"RUNNER_TEMP": temp.as_posix(), "GH_TOKEN": "jeton-factice", "REPO": "o/r", "PR": "7",
           "HEAD_SHA": HEAD_SHA, "BASE_SHA": BASE_SHA, "FAUX_GH_JOURNAL": (tmp_path / "journal.jsonl").as_posix(),
           "FAUX_FICHIERS": liste.as_posix(), "FAUX_ATTENDUS": str(len(fichiers) if attendus is None else attendus),
           "FAUX_HEAD": HEAD_SHA}
    if config_base is not None:
        base = tmp_path / "toml-de-la-base.toml"
        base.write_bytes(config_base.encode("utf-8") if isinstance(config_base, str) else config_base)
        env["FAUX_TOML_BASE"] = base.as_posix()
    script = bloc_run(etape_de(WORKFLOW, "Liste blanche"))
    code, sortie = executer_sous_bash(script, env, tmp_path, binaires)
    journal = tmp_path / "journal.jsonl"
    appels = [json.loads(l) for l in journal.read_bytes().decode("utf-8").splitlines()] if journal.is_file() else []
    return code, sortie, appels


# ---------- FA2 : la liste blanche vient de factory.toml ----------

def test_fa2_garde_accepte_app_avec_b(tmp_path):
    code, sortie, _ = garde(tmp_path, [("app/x.py", ""), ("tests/test_x.py", "")], CONFIG_B)
    assert code == 0, sortie


def test_fa2_garde_refuse_app_avec_a(tmp_path):
    code, sortie, _ = garde(tmp_path, [("app/x.py", ""), ("tests/test_x.py", "")], CONFIG_A)
    assert code != 0, sortie
    assert "app/x.py" in sortie


def test_fa2_garde_accepte_src_avec_a_et_refuse_avec_b(tmp_path):
    assert garde(tmp_path / "a", [("src/x.py", "")], CONFIG_A)[0] == 0
    code, sortie, _ = garde(tmp_path / "b", [("src/x.py", "")], CONFIG_B)
    assert code != 0 and "src/x.py" in sortie


@pytest.mark.parametrize("chemin", ["factory.toml", "factory.lock", ".github/workflows/x.yml", "scripts/x.py",
                                    ".claude/settings.json", "pyproject.toml"])
def test_fa2_garde_minimum_interdit_meme_si_liste_le_permet(tmp_path, chemin):
    large = CONFIG_A.replace('pr_autorises = ["tests/", "src/", "README.md"]',
                             'pr_autorises = ["tests/", "src/", "README.md", "factory.toml", "factory.lock", '
                             '".github/", "scripts/", ".claude/", "pyproject.toml"]')
    code, sortie, _ = garde(tmp_path, [("src/ok.py", ""), (chemin, "")], large)
    assert code != 0, sortie
    assert chemin in sortie


# ---------- FA3 : factory.toml de la base absent, illisible ou incomplet : rouge, avec un message ----------

def test_fa3_garde_rouge_si_factory_toml_absent_de_la_base(tmp_path):
    code, sortie, _ = garde(tmp_path, [("src/x.py", "")], None)
    assert code != 0, sortie
    assert "factory.toml" in sortie and "absent" in sortie


def test_fa3_garde_rouge_si_factory_toml_illisible(tmp_path):
    code, sortie, _ = garde(tmp_path, [("src/x.py", "")], "pas du toml = = [\n")
    assert code != 0, sortie
    assert "factory.toml" in sortie and "illisible" in sortie


@pytest.mark.parametrize("config,cle", [
    (CONFIG_A.replace('pr_autorises = ["tests/", "src/", "README.md"]\n', ""), "[chemins].pr_autorises"),
    ("[tests]\nnoyau = []\n", "[chemins]"),
    (CONFIG_A.replace('pr_autorises = ["tests/", "src/", "README.md"]', 'pr_autorises = "src/"'),
     "[chemins].pr_autorises"),
    (CONFIG_A.replace('pr_autorises = ["tests/", "src/", "README.md"]', "pr_autorises = []"),
     "[chemins].pr_autorises"),
])
def test_fa3_garde_rouge_nomme_cle(tmp_path, config, cle):
    code, sortie, _ = garde(tmp_path, [("src/x.py", "")], config)
    assert code != 0, sortie
    assert cle in sortie, sortie


# ---------- FA4 : lu dans la base, jamais dans la PR ----------

def test_fa4_toml_lu_a_la_base_pas_dans_la_pr(tmp_path):
    """La PR élargit sa liste blanche dans son propre factory.toml : la base (A) seule compte, rouge."""
    code, sortie, appels = garde(tmp_path, [("factory.toml", ""), ("app/x.py", "")], CONFIG_A)
    assert code != 0, sortie
    assert "app/x.py" in sortie and "factory.toml" in sortie
    contenus = [a for a in appels if any("/contents/factory.toml" in x for x in a)]
    assert len(contenus) == 1, appels
    point = next(x for x in contenus[0] if x.startswith("repos/"))
    assert point == f"repos/o/r/contents/factory.toml?ref={BASE_SHA}"


def test_fa4_pull_request_target_sur_main():
    t = (ROOT / ".github" / "workflows" / WORKFLOW).read_bytes().decode("utf-8")
    assert re.search(r"^on:\n  pull_request_target:\n    branches: \[main\]\n", t, re.M)
    assert "BASE_SHA: ${{ github.event.pull_request.base.sha }}" in t


def test_fa4_aucun_checkout_dans_garde_chemins():
    t = (ROOT / ".github" / "workflows" / WORKFLOW).read_bytes().decode("utf-8")
    assert "uses:" not in t and "checkout" not in t
    assert not re.search(r"\bgit\b", t)
    assert "head.ref" not in t and "head.repo" not in t
    run = bloc_run(etape_de(WORKFLOW, "Liste blanche"))
    assert "${{" not in run
