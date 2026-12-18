"""Critère V1.6 de l'analyseur, T2 (hook « tests: ajouter <X> »), porté dans le kit et généralisé à [recette].

Le préfixe et le fichier de tests viennent de [recette] dans factory.toml (configuration de test :
prefixe = "tests: ajouter ", fichier = "tests/test_element_{slug}.py"). Dépôts temporaires, vrai hook installé.
"""
import re

import pytest

from aides import CONFIG_TEST, poser_noyau
from test_verifier import git, write
from test_verifier_v14 import git_raw, installer, sortie

# ---------- T2 ----------

ROUGE = "def test_ko():\n    assert 1 == 2\n"
VERT = "def test_ok():\n    pass\n"


def make_t2_repo(tmp_path, config=CONFIG_TEST):
    repo = tmp_path / "depot"
    repo.mkdir()
    git(repo, "init", "-q")
    write(repo, ".gitignore", "__pycache__/\n.pytest_cache/\nresultat-tests.txt\n")
    write(repo, "pyproject.toml", "[project]\nname = 'x'\n")
    write(repo, "README.md", "# x\n")
    write(repo, "src/x.py", "X = 1\n")
    write(repo, "tests/test_base.py", VERT)
    poser_noyau(repo, config)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tests: base")
    p = installer(repo)
    assert p.returncode == 0, sortie(p)
    return repo


def message(repo):
    return git(repo, "log", "-1", "--format=%B")


@pytest.mark.lent
def test_T2_test_rouge_accepte_et_sortie_ajoutee(tmp_path):
    repo = make_t2_repo(tmp_path)
    write(repo, "tests/test_element_foo.py", ROUGE)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: ajouter Foo")
    assert p.returncode == 0, sortie(p)
    m = message(repo)
    assert m.startswith("tests: ajouter Foo")
    assert "test_element_foo.py" in m and "assert 1 == 2" in m and "1 failed" in m


@pytest.mark.lent
def test_T2_slug_minuscules_sans_espace(tmp_path):
    repo = make_t2_repo(tmp_path)
    write(repo, "tests/test_element_metapixel.py", ROUGE)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: ajouter Meta Pixel")
    assert p.returncode == 0, sortie(p)
    assert "1 failed" in message(repo)


@pytest.mark.lent
def test_T2_test_vert_refuse(tmp_path):
    repo = make_t2_repo(tmp_path)
    avant = git(repo, "rev-parse", "HEAD")
    write(repo, "tests/test_element_foo.py", VERT)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: ajouter Foo")
    assert p.returncode != 0, sortie(p)
    assert "refusé" in sortie(p)
    assert git(repo, "rev-parse", "HEAD") == avant


@pytest.mark.lent
def test_T2_un_seul_test_vert_suffit_a_refuser(tmp_path):
    repo = make_t2_repo(tmp_path)
    avant = git(repo, "rev-parse", "HEAD")
    write(repo, "tests/test_element_foo.py", ROUGE + "\n" + VERT)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: ajouter Foo")
    assert p.returncode != 0, sortie(p)
    assert git(repo, "rev-parse", "HEAD") == avant


@pytest.mark.lent
def test_T2_fichier_absent_refuse(tmp_path):
    repo = make_t2_repo(tmp_path)
    avant = git(repo, "rev-parse", "HEAD")
    write(repo, "tests/test_autre.py", ROUGE)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: ajouter Foo")
    assert p.returncode != 0, sortie(p)
    assert "tests/test_element_foo.py" in sortie(p)
    assert git(repo, "rev-parse", "HEAD") == avant


@pytest.mark.lent
def test_T2_erreur_d_import_refusee(tmp_path):
    repo = make_t2_repo(tmp_path)
    avant = git(repo, "rev-parse", "HEAD")
    write(repo, "tests/test_element_foo.py", "import module_inexistant\n\ndef test_x():\n    assert False\n")
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: ajouter Foo")
    assert p.returncode != 0, sortie(p)
    assert git(repo, "rev-parse", "HEAD") == avant


@pytest.mark.lent
def test_T2_autres_commits_tests_inchanges(tmp_path):
    repo = make_t2_repo(tmp_path)
    write(repo, "tests/test_element_foo.py", VERT)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: outillage")
    assert p.returncode == 0, sortie(p)
    assert message(repo) == "tests: outillage"


# ---------- généralisation : [recette] de factory.toml ----------

@pytest.mark.lent
def test_T2_prefixe_et_fichier_pris_dans_la_recette(tmp_path):
    config = CONFIG_TEST.replace('prefixe = "tests: ajouter "', 'prefixe = "tests: nouvel élément "').replace(
        'fichier = "tests/test_element_{slug}.py"', 'fichier = "tests/recette/test_regle_{slug}.py"')
    repo = make_t2_repo(tmp_path, config)
    avant = git(repo, "rev-parse", "HEAD")
    write(repo, "tests/recette/test_regle_foo.py", VERT)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: nouvel élément Foo")
    assert p.returncode != 0, sortie(p)  # test vert : refusé
    assert "tests/recette/test_regle_foo.py" in sortie(p)
    assert git(repo, "rev-parse", "HEAD") == avant
    write(repo, "tests/recette/test_regle_foo.py", ROUGE)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: nouvel élément Foo")
    assert p.returncode == 0, sortie(p)
    assert "1 failed" in message(repo)


@pytest.mark.lent
def test_T2_sans_section_recette_aucun_controle(tmp_path):
    config = re.sub(r"\[recette\][^\[]*", "", CONFIG_TEST)
    assert "[recette]" not in config
    repo = make_t2_repo(tmp_path, config)
    write(repo, "tests/test_element_foo.py", VERT)
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: ajouter Foo")
    assert p.returncode == 0, sortie(p)
    assert message(repo) == "tests: ajouter Foo"


@pytest.mark.lent
def test_T2_factory_toml_invalide_dans_l_index_refuse_un_commit_tests(tmp_path):
    repo = make_t2_repo(tmp_path)
    avant = git(repo, "rev-parse", "HEAD")
    write(repo, "factory.toml", CONFIG_TEST.replace("[tests]", "[tests_absent]"))
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: outillage")
    assert p.returncode != 0, sortie(p)
    assert "[tests]" in sortie(p)
    assert git(repo, "rev-parse", "HEAD") == avant


@pytest.mark.lent
def test_T2_le_commit_qui_repare_factory_toml_passe(tmp_path):
    """Le hook lit factory.toml dans l'index : la configuration réparée du commit compte, pas l'ancienne."""
    repo = make_t2_repo(tmp_path)
    (repo / "factory.toml").write_bytes(b"ceci n'est pas du toml = = \n")
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: casse")
    assert p.returncode != 0, sortie(p)
    git(repo, "reset", "-q", "--hard")
    write(repo, "factory.toml", CONFIG_TEST + "\n# commentaire\n")
    git(repo, "add", "-A")
    p = git_raw(repo, "commit", "-m", "tests: répare")
    assert p.returncode == 0, sortie(p)
