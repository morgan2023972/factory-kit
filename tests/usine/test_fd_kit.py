"""Critère Kit 1.0 FD1 (la CI du kit fait tourner les tests usine sur le produit témoin, sans le code de l'analyseur
d'origine), gabarits, installation par factory.toml, et documentation (README : factory.toml clé par clé, Limites
connues)."""
import json
import re
import subprocess
import sys
import tomllib

import pytest

from aides import ROOT, bloc_run, etape_de, executer_sous_bash, faux_outil



def uc():
    """scripts/usine_config.py, importé à l'appel : son absence fait échouer chaque test, pas la collecte."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import usine_config
    return usine_config

PAQUET_ORIGINE = "shopify" + "_consent"


def lire(rel):
    return (ROOT / rel).read_bytes().decode("utf-8")


def section(texte, titre):
    assert f"\n## {titre}\n" in texte, titre
    return texte.split(f"\n## {titre}\n", 1)[1].split("\n## ", 1)[0]


# ---------- FD1 ----------

def test_fd1_aucun_import_de_l_analyseur():
    fautifs = []
    for dossier in ("tests", "src", "scripts"):
        for f in (ROOT / dossier).rglob("*.py"):
            if PAQUET_ORIGINE in f.read_bytes().decode("utf-8", "replace"):
                fautifs.append(f.relative_to(ROOT).as_posix())
    assert fautifs == []
    assert not (ROOT / "src" / PAQUET_ORIGINE).exists()


def test_fd1_tests_separes_usine_et_produit():
    assert (ROOT / "tests" / "usine").is_dir() and (ROOT / "tests" / "produit").is_dir()
    assert list((ROOT / "tests").glob("test_*.py")) == []  # aucun test hors des deux dossiers
    assert len(list((ROOT / "tests" / "usine").glob("test_*.py"))) >= 15
    assert (ROOT / "tests" / "produit" / "test_acceptance.py").is_file()


def test_fd1_ci_lance_tests_usine_et_produit():
    t = lire(".github/workflows/verifier.yml")
    assert "python scripts/verifier.py" in t
    assert "tests/usine" not in t and "tests/produit" not in t and " -m " not in t  # rien n'est exclu
    pyproject = tomllib.loads(lire("pyproject.toml"))
    assert pyproject["tool"]["pytest"]["ini_options"]["testpaths"] == ["tests"]


def test_fd1_noyau_de_tests_du_kit_est_le_temoin():
    config = uc().charger(ROOT / "factory.toml")
    assert config["noyau_tests"] == ("tests/produit/test_acceptance.py",)
    # Désactivés avec une raison dans le kit ; activés avec un dépôt dans un produit créé par amorcer.py.
    scenarios = config["scenarios"]
    assert scenarios["depot"].endswith("-scenarios-caches") if scenarios["actif"] else scenarios["raison"]


def test_fd1_temoin_codes_0_1_2(tmp_path):
    import os
    (tmp_path / "ok").mkdir()
    (tmp_path / "ok" / "a.csv").write_bytes(b"x\n")
    (tmp_path / "ko").mkdir()
    (tmp_path / "ko" / "a.zzz").write_bytes(b"x\n")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"}
    codes = [subprocess.run([sys.executable, "-m", "exemple", str(d), "--json"], env=env, capture_output=True).returncode
             for d in (tmp_path / "ok", tmp_path / "ko", tmp_path / "absent")]
    assert codes == [0, 1, 2]


# ---------- installation des dépendances par factory.toml ----------

def test_installer_lance_pip_puis_les_installations():
    appels = []

    class R:
        returncode = 0

    config = {"dependances_dev": ("pytest", "pytest-xdist"), "installations": ("echo a", "echo b")}
    assert uc().installer(config, executer=lambda cmd: appels.append(cmd) or R(), systeme="posix") == 0
    assert appels[0] == [sys.executable, "-m", "pip", "install", "pytest", "pytest-xdist"]
    assert appels[1:] == [["bash", "-eo", "pipefail", "-c", "echo a"], ["bash", "-eo", "pipefail", "-c", "echo b"]]


def test_installer_s_arrete_au_premier_echec():
    appels = []

    class R:
        def __init__(self, code):
            self.returncode = code

    config = {"dependances_dev": ("pytest",), "installations": ("echo a", "echo b")}
    code = uc().installer(config, executer=lambda cmd: appels.append(cmd) or R(1 if len(appels) == 2 else 0),
                         systeme="posix")
    assert code == 1 and len(appels) == 2


@pytest.mark.parametrize("workflow", ["verifier.yml", "factory.yml"])
def test_installation_par_factory_toml_dans_les_workflows(workflow):
    t = lire(f".github/workflows/{workflow}")
    assert "python scripts/usine_config.py installer" in t
    assert "pip install" not in t and "playwright" not in t.lower() and "pypdf" not in t.lower()


def test_etape_windows_desactivee_sous_bash(tmp_path):
    """Bloc run: de l'étape « Activé par factory.toml ? » de windows.yml, sous bash -eo pipefail, faux python."""
    binaires = tmp_path / "bin"
    faux_outil(binaires, "python", "import sys\nprint('non')\n")
    sortie_gh = tmp_path / "github_output"
    sortie_gh.write_bytes(b"")
    code, sortie = executer_sous_bash(bloc_run(etape_de("windows.yml", "Activé par factory.toml")),
                                      {"GITHUB_OUTPUT": str(sortie_gh)}, tmp_path, binaires)
    assert code == 0, sortie
    assert sortie_gh.read_text(encoding="utf-8") == "actif=non\n"
    assert "désactivé par factory.toml" in sortie


def test_etape_windows_configuration_invalide_rouge(tmp_path):
    binaires = tmp_path / "bin"
    faux_outil(binaires, "python", "import sys\nsys.stderr.write('erreur : factory.toml absent\\n')\nsys.exit(2)\n")
    sortie_gh = tmp_path / "github_output"
    sortie_gh.write_bytes(b"")
    code, sortie = executer_sous_bash(bloc_run(etape_de("windows.yml", "Activé par factory.toml")),
                                      {"GITHUB_OUTPUT": str(sortie_gh)}, tmp_path, binaires)
    assert code != 0, sortie
    assert sortie_gh.read_text(encoding="utf-8") == ""


def test_etape_scenarios_configuration_invalide_rouge(tmp_path):
    binaires = tmp_path / "bin"
    faux_outil(binaires, "python", "import sys\nsys.stderr.write('erreur : factory.toml absent\\n')\nsys.exit(2)\n")
    sortie_gh = tmp_path / "github_output"
    sortie_gh.write_bytes(b"")
    code, sortie = executer_sous_bash(bloc_run(etape_de("scenarios.yml", "Activés par factory.toml")),
                                      {"GITHUB_OUTPUT": str(sortie_gh)}, tmp_path, binaires)
    assert code != 0, sortie  # jamais vert par défaut sur une configuration absente
    assert sortie_gh.read_text(encoding="utf-8") == ""


# ---------- gabarits ----------

def test_gabarit_settings_deny_generique_des_scenarios_caches():
    s = json.loads(lire(".claude/settings.json"))
    deny = s["permissions"]["deny"]
    assert "Bash(*-scenarios-caches*)" in deny and "Read(**/*-scenarios-caches*/**)" in deny
    assert "Bash(git commit --no-verify:*)" in deny
    assert "Bash(python scripts/lire_page.py:*)" in s["permissions"]["allow"]


def test_gabarit_skill_ajouter_un_element():
    t = lire(".claude/skills/ajouter-un-element/SKILL.md")
    assert t.startswith("---\nname: ajouter-un-element\ndescription: ")
    for attendu in ("[recette].fichier", "lire_page.py", "tests rouges", "README", "bloqué"):
        assert attendu.lower() in t.lower(), attendu


def test_consignes_produit_lues_par_le_workflow():
    assert (ROOT / ".claude" / "consignes-factory.md").is_file()
    assert ".claude/consignes-factory.md" in lire(".github/workflows/factory.yml")


def test_gitattributes_lf():
    assert "* text=auto eol=lf" in lire(".gitattributes").splitlines()


# ---------- README ----------

CLES = ("proteges", "autorises", "pr_autorises", "interdits_pr", "noyau", "dependances_dev", "installations",
        "actif", "raison", "depot", "commande", "installation", "prefixe", "fichier")


def test_readme_factory_toml_cle_par_cle():
    s = section(lire("README.md"), "factory.toml")
    for cle in CLES:
        assert re.search(rf"`{cle}`", s), cle
    for titre in ("[chemins]", "[tests]", "[scenarios]", "[recette]", "[windows]"):
        assert titre in s, titre
    assert "obligatoire" in s and "facultati" in s


def test_readme_factory_lock_et_minimum():
    t = lire("README.md")
    s = section(t, "factory.lock")
    assert "SHA-256" in s and "noyau modifié" in s and "usine_config.py lock" in s
    for chemin in uc().MINIMUM:
        assert chemin in t, chemin


def test_readme_limites_connues():
    s = section(lire("README.md"), "Limites connues")
    for attendu in ("Python", "pytest", "amorcer.py", "audit_usine.py", "main", "première PR"):
        assert attendu in s, attendu
