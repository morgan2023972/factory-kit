"""Critères Kit 1.0 FA2, FA3, FA4 pour scripts/verifier.py et scripts/scenarios.py : paramétrage par factory.toml.

Dépôts git temporaires munis du vrai noyau du kit (aides.poser_noyau) ; seul factory.toml varie.
"""
import os
import re
import subprocess
import sys

import pytest

from aides import CONFIG_TEST, ROOT, ecrire, poser_noyau
from test_verifier import GIT_ENV, git

pytestmark = pytest.mark.lent

VERIFIER = ROOT / "scripts" / "verifier.py"
SCENARIOS = ROOT / "scripts" / "scenarios.py"

CONFIG_A = CONFIG_TEST
CONFIG_B = CONFIG_TEST.replace('autorises = ["src/", "README.md", "CLAUDE.md"]', 'autorises = ["app/", "docs/"]') \
    .replace('pr_autorises = ["tests/", "src/", "README.md"]', 'pr_autorises = ["tests/", "app/", "docs/"]')


def lancer(script, cwd, *args):
    env = {**os.environ, **GIT_ENV, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    env.pop("PYTHONPATH", None)
    return subprocess.run([sys.executable, str(script), *args], cwd=str(cwd), capture_output=True, text=True,
                          encoding="utf-8", env=env)


def sortie(p):
    return p.stdout + p.stderr


def depot(tmp_path, config):
    """« tests: base » avec le noyau et `config` (None : sans factory.toml)."""
    repo = tmp_path / "depot"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    ecrire(repo, ".gitignore", "__pycache__/\n.pytest_cache/\nresultat-tests.txt\n")
    poser_noyau(repo, config)
    ecrire(repo, "tests/test_ok.py", "def test_ok():\n    pass\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tests: base")
    return repo


def commit(repo, sujet, fichiers):
    for chemin, texte in fichiers.items():
        ecrire(repo, chemin, texte)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", sujet)


# ---------- FA2 : listes de chemins lues dans factory.toml ----------

def test_fa2_verifier_accepte_app_avec_config_b(tmp_path):
    repo = depot(tmp_path, CONFIG_B)
    commit(repo, "feat: app", {"app/x.py": "X = 1\n"})
    p = lancer(VERIFIER, repo)
    assert p.returncode == 0, sortie(p)


def test_fa2_verifier_refuse_app_avec_config_a(tmp_path):
    repo = depot(tmp_path, CONFIG_A)
    commit(repo, "feat: app", {"app/x.py": "X = 1\n"})
    p = lancer(VERIFIER, repo)
    assert p.returncode == 1, sortie(p)
    assert "app/x.py" in p.stdout.splitlines()
    assert not (repo / "resultat-tests.txt").exists()  # pytest non lancé


def test_fa2_verifier_pr_interdits_lus_dans_config(tmp_path):
    config = CONFIG_A.replace('interdits_pr = [".github/", "scripts/", ".claude/", "pyproject.toml"]',
                              'interdits_pr = ["docs/"]')
    repo = depot(tmp_path, config)
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "tests: doc", {"docs/a.md": "# a\n", "tests/test_n.py": "def test_n():\n    pass\n"})
    commit(repo, "feat: x", {"src/x.py": "X = 1\n"})
    p = lancer(VERIFIER, repo, "--pr", base)
    assert p.returncode == 1, sortie(p)
    assert "docs/a.md" in p.stdout.splitlines()


def test_fa2_verifier_hook_lance_le_noyau_de_tests_de_la_config(tmp_path):
    config = CONFIG_A.replace('noyau = ["tests/test_acceptance.py"]', 'noyau = ["tests/produit/test_coeur.py"]')
    repo = depot(tmp_path, config)
    commit(repo, "feat: x", {"src/x.py": "X = 1\n"})
    commit(repo, "tests: coeur", {"tests/produit/test_coeur.py": "def test_c():\n    pass\n"})
    p = lancer(VERIFIER, repo, "--hook")
    assert p.returncode == 0, sortie(p)
    assert "tests/produit/test_coeur.py" in p.stderr


# ---------- FA3 : configuration absente, illisible ou incomplète : code 2, message qui nomme la clé ----------

def sans_ligne(config, debut):
    lignes = [l for l in config.splitlines(keepends=True) if not l.startswith(debut)]
    assert len(lignes) == len(config.splitlines()) - 1, debut
    return "".join(lignes)


def sans_section(config, nom):
    """Retire la section [nom] : sa ligne de titre et ses lignes jusqu'au titre suivant (ligne qui commence par « [ »)."""
    resultat = re.sub(r"^\[" + nom + r"\]\n(?:(?!\[).*\n?)*", "", config, flags=re.M)
    assert f"[{nom}]" not in resultat and resultat != config
    return resultat


CAS_FA3 = [
    ("absent", None, "factory.toml absent"),
    ("illisible", "ceci = n'est = pas du toml\n", "factory.toml illisible"),
    ("non utf-8", b"\xff\xfe[chemins]\n", "factory.toml illisible"),
    ("sans [chemins]", sans_section(CONFIG_A, "chemins"), "[chemins]"),
    ("sans [tests]", sans_section(CONFIG_A, "tests"), "[tests]"),
    ("sans [scenarios]", sans_section(CONFIG_A, "scenarios"), "[scenarios]"),
    ("proteges", sans_ligne(CONFIG_A, "proteges ="), "[chemins].proteges"),
    ("autorises", sans_ligne(CONFIG_A, "autorises ="), "[chemins].autorises"),
    ("pr_autorises", sans_ligne(CONFIG_A, "pr_autorises ="), "[chemins].pr_autorises"),
    ("interdits_pr", sans_ligne(CONFIG_A, "interdits_pr ="), "[chemins].interdits_pr"),
    ("noyau", sans_ligne(CONFIG_A, "noyau ="), "[tests].noyau"),
    ("dependances_dev", sans_ligne(CONFIG_A, "dependances_dev ="), "[tests].dependances_dev"),
    ("actif", sans_ligne(CONFIG_A, "actif ="), "[scenarios].actif"),
    ("raison", sans_ligne(CONFIG_A, "raison ="), "[scenarios].raison"),
    ("type liste", CONFIG_A.replace('autorises = ["src/", "README.md", "CLAUDE.md"]', 'autorises = "src/"'),
     "[chemins].autorises"),
    ("type bool", CONFIG_A.replace("actif = false", 'actif = "non"'), "[scenarios].actif"),
    ("actif sans depot", CONFIG_A.replace('actif = false\nraison = "dépôt de test"',
                                          'actif = true\ncommande = ["python", "{entree}"]'), "[scenarios].depot"),
    ("actif sans commande", CONFIG_A.replace('actif = false\nraison = "dépôt de test"',
                                             'actif = true\ndepot = "o/r-scenarios-caches"'), "[scenarios].commande"),
    ("commande sans entree", CONFIG_A.replace('actif = false\nraison = "dépôt de test"',
                                              'actif = true\ndepot = "o/r"\ncommande = ["python", "x"]'), "{entree}"),
    ("recette sans slug", CONFIG_A.replace('fichier = "tests/test_element_{slug}.py"', 'fichier = "tests/t.py"'),
     "[recette].fichier"),
]
IDS = [c[0] for c in CAS_FA3]


def config_de_cas(repo, contenu):
    f = repo / "factory.toml"
    if contenu is None:
        if f.exists():
            f.unlink()
    else:
        f.write_bytes(contenu if isinstance(contenu, bytes) else contenu.encode("utf-8"))


@pytest.mark.parametrize("nom,contenu,attendu", CAS_FA3, ids=IDS)
def test_fa3_verifier_code_2_nomme_cle(tmp_path, nom, contenu, attendu):
    repo = depot(tmp_path, CONFIG_A)
    config_de_cas(repo, contenu)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tests: configuration du cas")
    p = lancer(VERIFIER, repo)
    assert p.returncode == 2, sortie(p)
    assert attendu in sortie(p), sortie(p)
    assert not (repo / "resultat-tests.txt").exists()


@pytest.mark.parametrize("nom,contenu,attendu", CAS_FA3, ids=IDS)
@pytest.mark.parametrize("mode", [["--etat"], ["--installer"], ["depot-quelconque"]])
def test_fa3_scenarios_code_2_nomme_cle(tmp_path, nom, contenu, attendu, mode):
    config_de_cas(tmp_path, contenu)
    p = lancer(SCENARIOS, tmp_path, *mode)
    assert p.returncode == 2, sortie(p)
    assert attendu in sortie(p), sortie(p)


def test_fa3_scenarios_desactive_sans_raison_code_2(tmp_path):
    config_de_cas(tmp_path, sans_ligne(CONFIG_A, "raison ="))
    p = lancer(SCENARIOS, tmp_path, "--etat")
    assert p.returncode == 2 and "[scenarios].raison" in sortie(p), sortie(p)


def test_fa3_scenarios_desactive_explicite_affiche_raison(tmp_path):
    config_de_cas(tmp_path, CONFIG_A.replace('raison = "dépôt de test"', 'raison = "pas encore de scénarios"'))
    p = lancer(SCENARIOS, tmp_path, "--etat")
    assert p.returncode == 0, sortie(p)
    assert p.stdout == "non\n"
    assert "pas encore de scénarios" in p.stderr
    p = lancer(SCENARIOS, tmp_path, str(tmp_path / "inexistant"))
    assert p.returncode == 0, sortie(p)
    assert "désactivés" in p.stdout and "pas encore de scénarios" in p.stdout


def test_fa3_option_config_lit_un_autre_fichier(tmp_path):
    (tmp_path / "ailleurs.toml").write_bytes(CONFIG_A.encode("utf-8"))
    p = lancer(SCENARIOS, tmp_path, "--etat", "--config", str(tmp_path / "ailleurs.toml"))
    assert p.returncode == 0 and p.stdout == "non\n", sortie(p)
    p = lancer(SCENARIOS, tmp_path, "--etat")  # pas de factory.toml dans le dossier courant
    assert p.returncode == 2 and "factory.toml absent" in sortie(p)


# ---------- FA4 : verifier --pr lit la configuration de la base ----------

def test_fa4_verifier_pr_lit_la_config_de_la_base(tmp_path):
    """La PR élargit `autorises` dans son factory.toml (commit tests:) : la base (A) seule compte."""
    repo = depot(tmp_path, CONFIG_A)
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "tests: élargit", {"factory.toml": CONFIG_B, "tests/test_n.py": "def test_n():\n    pass\n"})
    commit(repo, "feat: app", {"app/x.py": "X = 1\n"})
    p = lancer(VERIFIER, repo, "--pr", base)
    assert p.returncode == 1, sortie(p)
    assert "factory.toml" in p.stdout.splitlines()  # interdit en PR, même dans un commit tests:


def test_fa4_verifier_pr_perimetre_selon_la_base(tmp_path):
    """Même sans toucher factory.toml dans la PR : la base B autorise app/, la base A non."""
    for nom, config, code in (("a", CONFIG_A, 1), ("b", CONFIG_B, 0)):
        repo = depot(tmp_path / nom, config)
        base = git(repo, "rev-parse", "HEAD")
        commit(repo, "tests: t", {"tests/test_n.py": "def test_n():\n    pass\n"})
        commit(repo, "feat: app", {"app/x.py": "X = 1\n"})
        p = lancer(VERIFIER, repo, "--pr", base)
        assert p.returncode == code, (nom, sortie(p))


def test_fa4_verifier_pr_base_sans_factory_toml_code_2(tmp_path):
    repo = depot(tmp_path, None)
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "tests: config", {"factory.toml": CONFIG_A})
    commit(repo, "feat: x", {"src/x.py": "X = 1\n"})
    p = lancer(VERIFIER, repo, "--pr", base)
    assert p.returncode == 2, sortie(p)
    assert "factory.toml absent de la base" in p.stderr
