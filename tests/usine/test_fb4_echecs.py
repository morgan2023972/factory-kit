"""FB4 : gh absent ou non connecté, git absent, nom invalide, modèle inconnu : code 2 avant toute action."""
import os

import pytest

from aides_fb import poser_vrai

pytestmark = pytest.mark.lent


def test_fb4_gh_absent_code_2(github, tmp_path):
    seul_git = tmp_path / "seul_git"
    poser_vrai(seul_git, "git")
    code, out, err = github.amorcer("produit", env=github.env(chemin=str(seul_git)))
    assert code == 2
    assert "gh est introuvable" in out and "rien n'a été fait" in out
    assert github.journal() == []
    assert not github.produits.exists()


def test_fb4_git_absent_code_2(github):
    code, out, err = github.amorcer("produit", env=github.env(chemin=str(github.bin)))
    assert code == 2
    assert "git est introuvable" in out
    assert github.journal() == []


def test_fb4_gh_non_connecte_code_2_avant_tout_appel_api(github):
    github.modifier(lambda e: e.update(connecte=False))
    code, out, err = github.amorcer("produit")
    assert code == 2
    assert "pas connecté" in out and "gh auth login" in out
    assert [a["argv"][:2] for a in github.journal()] == [["auth", "status"]]
    assert github.etat()["depots"] == {}


@pytest.mark.parametrize("nom", ["a/b", "avec espace", "x.git", "..", "é"])
def test_fb4_nom_invalide_code_2(github, nom):
    code, out, err = github.amorcer(nom)
    assert code == 2 and "nom de dépôt invalide" in out
    assert github.ecritures() == []


def test_fb4_modele_inconnu_code_2(github, tmp_path):
    vide = tmp_path / "vide"
    vide.mkdir()
    code, out, err = github.amorcer("produit", cwd=vide)
    assert code == 2 and "modèle introuvable" in out
    assert github.ecritures() == []


def test_fb4_modele_donne_en_option(github, tmp_path, modele):
    vide = tmp_path / "vide"
    vide.mkdir()
    code, out, err = github.amorcer("produit", "--modele", modele, cwd=vide)
    assert code == 0, out + err


def test_fb4_usage_code_2(github):
    code, out, err = github.lancer("amorcer.py")
    assert code == 2 and "Usage" in err
    code, out, err = github.lancer("amorcer.py", "a", "b")
    assert code == 2


def test_fb4_audit_gh_absent_code_2(github, tmp_path):
    seul_git = tmp_path / "seul_git"
    poser_vrai(seul_git, "git")
    code, out, err = github.audit("proprio/produit", env=github.env(chemin=str(seul_git)))
    assert code == 2 and "gh est introuvable" in err
