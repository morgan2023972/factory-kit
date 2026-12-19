"""Critères Kit 1.0 FC1, FC2, FC3 : noyau figé par factory.lock.

factory.lock = version du kit + SHA-256 de chaque fichier noyau et de la section Noyau de CLAUDE.md, comparés au
contenu commité (index git, R4), jamais au dossier de travail. Dépôts temporaires munis du vrai noyau.
"""
import hashlib
import subprocess
import tomllib

import pytest

from aides import CONFIG_TEST, ROOT, ecrire, poser_noyau
from test_fa_config import VERIFIER, commit, depot, lancer, sortie
from test_verifier import git

ENTREES = (
    ".claude/settings.json",
    ".github/workflows/factory.yml",
    ".github/workflows/garde-chemins.yml",
    ".github/workflows/scenarios.yml",
    ".github/workflows/verifier.yml",
    ".github/workflows/windows.yml",
    "scripts/amorcer.py",
    "scripts/audit_usine.py",
    "scripts/controle_message.py",
    "scripts/hook_tests_ajouter.py",
    "scripts/installer_hook.py",
    "scripts/scenarios.py",
    "scripts/usine_config.py",
    "scripts/verifier.py",
    "CLAUDE.md#noyau",
)
DEBUT, FIN = "<!-- noyau:debut -->", "<!-- noyau:fin -->"


def lock():
    return tomllib.loads((ROOT / "factory.lock").read_bytes().decode("utf-8"))


def section_noyau(octets):
    texte = octets.decode("utf-8")
    i, j = texte.index(DEBUT), texte.index(FIN) + len(FIN)
    return texte[i:j].encode("utf-8")


def blob(chemin):
    """Contenu commité dans le dépôt du kit (git show HEAD:chemin), pas le dossier de travail."""
    return subprocess.run(["git", "show", f"HEAD:{chemin}"], cwd=ROOT, capture_output=True, check=True).stdout


# ---------- FC1 : le lock du kit correspond à son noyau ----------

def test_fc1_lock_format():
    data = lock()
    assert isinstance(data["version"], str) and data["version"].count(".") == 2
    assert set(data["empreintes"]) == set(ENTREES)
    assert all(len(v) == 64 and all(c in "0123456789abcdef" for c in v) for v in data["empreintes"].values())


@pytest.mark.parametrize("entree", ENTREES)
def test_fc1_lock_du_depot_correspond_aux_fichiers_commites(entree):
    if entree == "CLAUDE.md#noyau":
        contenu = section_noyau(blob("CLAUDE.md"))
    else:
        contenu = blob(entree)
    assert hashlib.sha256(contenu).hexdigest() == lock()["empreintes"][entree]


@pytest.mark.lent
def test_fc1_lock_conforme_verifier_continue(tmp_path):
    repo = depot(tmp_path, CONFIG_TEST)
    commit(repo, "feat: x", {"src/x.py": "X = 1\n"})
    p = lancer(VERIFIER, repo)
    assert p.returncode == 0, sortie(p)
    assert "noyau modifié" not in sortie(p)
    assert (repo / "resultat-tests.txt").exists()  # pytest a tourné


# ---------- FC2 : un fichier noyau modifié (même un espace) : code 1 « noyau modifié : <fichier> » ----------

def modifier(repo, entree):
    if entree == "CLAUDE.md#noyau":
        f = repo / "CLAUDE.md"
        texte = f.read_bytes().decode("utf-8")
        f.write_bytes(texte.replace("## Noyau, ne pas modifier", "## Noyau,  ne pas modifier").encode("utf-8"))
        assert f.read_bytes() != texte.encode("utf-8")
    else:
        f = repo / entree
        f.write_bytes(f.read_bytes() + b" ")


@pytest.mark.lent
@pytest.mark.parametrize("entree", ENTREES)
def test_fc2_espace_ajoute_code_1_nomme_fichier(tmp_path, entree):
    """Même dans un commit « tests: » (périmètre respecté), le lock refuse le noyau modifié."""
    repo = depot(tmp_path, CONFIG_TEST)
    modifier(repo, entree)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tests: noyau retouché")
    p = lancer(VERIFIER, repo)
    assert p.returncode == 1, sortie(p)
    assert f"noyau modifié : {entree}" in p.stderr
    assert not (repo / "resultat-tests.txt").exists()


@pytest.mark.lent
def test_fc2_fichier_noyau_absent_code_1(tmp_path):
    repo = depot(tmp_path, CONFIG_TEST)
    git(repo, "rm", "-q", "scripts/hook_tests_ajouter.py")
    git(repo, "commit", "-q", "-m", "tests: retire un fichier noyau")
    p = lancer(VERIFIER, repo)
    assert p.returncode == 1, sortie(p)
    assert "noyau modifié : scripts/hook_tests_ajouter.py" in p.stderr


@pytest.mark.lent
@pytest.mark.parametrize("cas", ["absent", "illisible", "incomplet", "sans version"])
def test_fc2_lock_absent_ou_illisible_code_2(tmp_path, cas):
    repo = depot(tmp_path, CONFIG_TEST)
    f = repo / "factory.lock"
    if cas == "absent":
        git(repo, "rm", "-q", "factory.lock")
    else:
        texte = f.read_bytes().decode("utf-8")
        if cas == "illisible":
            texte = "pas = du = toml\n"
        elif cas == "incomplet":
            texte = "\n".join(l for l in texte.splitlines() if not l.startswith('"scripts/scenarios.py"')) + "\n"
        else:
            texte = "\n".join(l for l in texte.splitlines() if not l.startswith("version")) + "\n"
        f.write_bytes(texte.encode("utf-8"))
        git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tests: lock retouché")
    p = lancer(VERIFIER, repo)
    assert p.returncode == 2, sortie(p)
    assert "factory.lock" in p.stderr


@pytest.mark.lent
@pytest.mark.parametrize("chemin", ["factory.toml", "factory.lock", ".claude/consignes.md", "pyproject.toml",
                                    "scripts/outil.py", ".github/workflows/x.yml"])
def test_fc2_toml_et_lock_proteges_meme_si_config_les_oublie(tmp_path, chemin):
    """La configuration ne peut pas se déprotéger : `autorises` qui cite le minimum n'y change rien (R1)."""
    config = CONFIG_TEST.replace(
        'proteges = ["tests/", "scripts/", "pyproject.toml", ".claude/", ".github/"]', 'proteges = ["tests/"]').replace(
        'autorises = ["src/", "README.md", "CLAUDE.md"]',
        'autorises = ["src/", "README.md", "CLAUDE.md", "factory.toml", "factory.lock", ".claude/", '
        '"pyproject.toml", "scripts/", ".github/"]')
    repo = depot(tmp_path, config)
    f = repo / chemin
    if f.exists() and chemin == "factory.toml":
        commit(repo, "feat: retouche", {chemin: f.read_bytes().decode("utf-8") + "\n# retouche\n"})
    elif f.exists():
        f.write_bytes(f.read_bytes() + b"\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "feat: retouche")
    else:
        commit(repo, "feat: ajout", {chemin: "x\n"})
    p = lancer(VERIFIER, repo)
    assert p.returncode == 1, sortie(p)
    assert chemin in p.stdout.splitlines()


@pytest.mark.lent
@pytest.mark.parametrize("chemin", ["factory.toml", "factory.lock", ".claude/consignes.md", "pyproject.toml"])
def test_fc2_toml_et_lock_interdits_en_pr(tmp_path, chemin):
    config = CONFIG_TEST.replace('interdits_pr = [".github/", "scripts/", ".claude/", "pyproject.toml"]',
                                 'interdits_pr = ["docs/"]')
    repo = depot(tmp_path, config)
    base = git(repo, "rev-parse", "HEAD")
    f = repo / chemin
    contenu = (f.read_bytes().decode("utf-8") if f.exists() else "") + "\n# retouche\n"
    commit(repo, "tests: retouche", {chemin: contenu, "tests/test_n.py": "def test_n():\n    pass\n"})
    commit(repo, "feat: x", {"src/x.py": "X = 1\n"})
    p = lancer(VERIFIER, repo, "--pr", base)
    assert p.returncode == 1, sortie(p)
    assert chemin in p.stdout.splitlines()


@pytest.mark.lent
def test_fc2_lock_compare_le_contenu_commite_pas_le_dossier_de_travail(tmp_path):
    """R4 : une copie de travail en CRLF (extraction Windows) d'un fichier noyau commité en LF n'est pas une
    modification du noyau."""
    repo = tmp_path / "depot"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    ecrire(repo, ".gitattributes", "* text=auto eol=lf\n")
    ecrire(repo, ".gitignore", "__pycache__/\n.pytest_cache/\nresultat-tests.txt\n")
    poser_noyau(repo)
    ecrire(repo, "tests/test_ok.py", "def test_ok():\n    pass\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tests: base")
    commit(repo, "feat: x", {"src/x.py": "X = 1\n"})
    f = repo / "scripts" / "controle_message.py"
    f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    p = lancer(VERIFIER, repo)
    assert p.returncode == 0, sortie(p)
    assert "noyau modifié" not in sortie(p)


# ---------- FC3 : la section Noyau de CLAUDE.md est figée ----------

def test_fc3_section_noyau_claude_md_conforme_au_lock():
    texte = (ROOT / "CLAUDE.md").read_bytes().decode("utf-8")
    assert texte.count(DEBUT) == 1 and texte.count(FIN) == 1 and texte.index(DEBUT) < texte.index(FIN)
    assert "## Noyau, ne pas modifier" in texte.split(DEBUT, 1)[1].split(FIN, 1)[0]
    assert "## Produit" in texte.split(FIN, 1)[1]
    contenu = section_noyau((ROOT / "CLAUDE.md").read_bytes().replace(b"\r\n", b"\n"))
    assert hashlib.sha256(contenu).hexdigest() == lock()["empreintes"]["CLAUDE.md#noyau"]


@pytest.mark.lent
def test_fc3_section_noyau_modifiee_code_1(tmp_path):
    repo = depot(tmp_path, CONFIG_TEST)
    texte = (repo / "CLAUDE.md").read_bytes().decode("utf-8")
    nouveau = texte.replace("- Plan d'abord : rien n'est codé avant validation.\n", "")
    assert nouveau != texte
    commit(repo, "feat: allège le noyau", {"CLAUDE.md": nouveau})
    p = lancer(VERIFIER, repo)
    assert p.returncode == 1, sortie(p)
    assert "noyau modifié : CLAUDE.md#noyau" in p.stderr


@pytest.mark.lent
def test_fc3_marqueurs_retires_code_1(tmp_path):
    repo = depot(tmp_path, CONFIG_TEST)
    texte = (repo / "CLAUDE.md").read_bytes().decode("utf-8")
    commit(repo, "feat: sans marqueurs", {"CLAUDE.md": texte.replace(DEBUT, "").replace(FIN, "")})
    p = lancer(VERIFIER, repo)
    assert p.returncode == 1, sortie(p)
    assert "noyau modifié : CLAUDE.md#noyau" in p.stderr


@pytest.mark.lent
def test_fc3_section_produit_modifiable(tmp_path):
    repo = depot(tmp_path, CONFIG_TEST)
    texte = (repo / "CLAUDE.md").read_bytes().decode("utf-8")
    commit(repo, "feat: produit", {"CLAUDE.md": texte + "\n- Nouvelle règle du produit.\n"})
    p = lancer(VERIFIER, repo)
    assert p.returncode == 0, sortie(p)
