"""FB5 et relecture Kit 1.0b : amorcer.py et audit_usine.py dans le noyau, sans réseau, UTF-8 partout (B1),
modèle lu dans la configuration (R3), job Windows activé (B1), README « Créer un produit avec le kit »."""
import ast
import re
import sys
import tomllib

import pytest

from aides_fb import ROOT

SCRIPTS = ("amorcer.py", "audit_usine.py")


def uc():
    sys.path.insert(0, str(ROOT / "scripts"))
    import usine_config
    return usine_config


def module(nom):
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib
    return importlib.import_module(nom)


def lire(rel):
    return (ROOT / rel).read_bytes().decode("utf-8")


@pytest.mark.parametrize("script", SCRIPTS)
def test_scripts_dans_le_lock(script):
    emp = tomllib.loads(lire("factory.lock"))["empreintes"]
    assert f"scripts/{script}" in emp
    assert f"scripts/{script}" in uc().FICHIERS_NOYAU


def test_checks_requis_egaux_aux_noms_de_jobs():
    jobs = set()
    for wf in ("verifier.yml", "scenarios.yml", "garde-chemins.yml"):
        texte = lire(f".github/workflows/{wf}")
        bloc = texte[texte.index("\njobs:\n"):]
        jobs |= set(re.findall(r"^  ([a-z][a-z-]*):\s*$", bloc, re.M))
    assert set(module("amorcer").CHECKS_REQUIS) == {"verifier", "scenarios-caches", "garde-chemins"}
    assert set(module("amorcer").CHECKS_REQUIS) <= jobs
    assert module("amorcer").CHECKS_REQUIS == module("audit_usine").CHECKS_REQUIS


def test_labels_identiques_et_en_utf8():
    assert module("amorcer").LABELS == module("audit_usine").LABELS == ("factory", "bloqué")
    assert module("amorcer").LABELS[1].encode("utf-8") == b"bloqu\xc3\xa9"


@pytest.mark.parametrize("script", SCRIPTS)
def test_b1_chaque_sous_processus_en_utf8(script):
    arbre = ast.parse(lire(f"scripts/{script}"))
    appels = [n for n in ast.walk(arbre) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and n.func.attr == "run" and getattr(n.func.value, "id", None) == "subprocess"]
    assert appels
    for appel in appels:
        mots = {k.arg: k.value for k in appel.keywords}
        assert isinstance(mots.get("encoding"), ast.Constant) and mots["encoding"].value == "utf-8"
        assert "env" in mots
    texte = lire(f"scripts/{script}")
    assert '"PYTHONUTF8": "1"' in texte
    assert 'sys.stdout.reconfigure(encoding="utf-8"' in texte


@pytest.mark.parametrize("script", SCRIPTS)
def test_aucun_depot_ecrit_en_dur(script):
    texte = lire(f"scripts/{script}")
    assert "morgan2023972" not in texte
    assert "factory-kit.git" not in texte


def test_r3_modele_dans_factory_toml_du_kit():
    config = uc().charger(str(ROOT / "factory.toml"))
    assert config["modele"] == "https://github.com/morgan2023972/factory-kit.git"


def test_r3_section_kit_facultative_mais_modele_obligatoire_si_presente():
    base = lire("factory.toml")
    sans = base[:base.index("[kit]")]
    assert uc().analyser(sans.encode("utf-8"))["modele"] is None
    with pytest.raises(uc().ConfigInvalide, match=r"\[kit\]\.modele"):
        uc().analyser((sans + "\n[kit]\n").encode("utf-8"))


def test_b1_job_windows_active_par_le_kit():
    assert uc().charger(str(ROOT / "factory.toml"))["windows"] is True


def test_aucun_reseau_dans_les_tests_fb():
    for f in (ROOT / "tests" / "usine").glob("test_fb*.py"):
        t = f.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(import|from)\s+(urllib|requests|socket|http)\b", t, re.M), f.name
    assert "https://" not in lire("tests/usine/faux_github.py").split('"""', 2)[2]


# ---------- README ----------

def section(texte, titre):
    m = re.search(rf"^## {re.escape(titre)}\n(.*?)(?=^## |\Z)", texte, re.M | re.S)
    assert m, titre
    return m.group(1)


def test_readme_creer_un_produit_pas_a_pas():
    s = section(lire("README.md"), "Créer un produit avec le kit")
    for attendu in ("PowerShell", "gh auth login", "gh repo clone morgan2023972/factory-kit",
                    "python scripts/amorcer.py", "--reprendre", "SCENARIOS_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
                    "pull_request_target", "garde-chemins.yml", "python scripts/audit_usine.py",
                    "PR de contrôle", "Rebase and merge", "rouge attendu"):
        assert attendu in s, attendu


def test_readme_recette_jetable_avant_la_v3():
    s = section(lire("README.md"), "Créer un produit avec le kit")
    assert "kit-essai-1" in s
    assert "audit_usine.py" in s and "supprime" in s.lower()


def test_readme_limites_connues_kit_1_0b():
    s = section(lire("README.md"), "Limites connues")
    for attendu in ("faux gh", "kit-essai-1", "gh auth setup-git", "témoin"):
        assert attendu in s, attendu
