"""Fixtures des tests FB : un modèle local du kit par session, un faux GitHub neuf par test."""
import pytest

from aides_fb import Github, creer_modele


@pytest.fixture(scope="session")
def modele(tmp_path_factory):
    return creer_modele(tmp_path_factory.mktemp("modele"))


@pytest.fixture
def github(tmp_path, modele):
    return Github(tmp_path, modele)


@pytest.fixture
def amorce(github):
    """Un produit « produit » amorcé avec succès (code 0)."""
    code, out, err = github.amorcer("produit")
    assert code == 0, out + err
    return github
