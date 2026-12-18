"""Configuration commune des tests du kit : marqueurs et tests ignorés hors CI (jamais de faux vert en CI)."""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# Les tests de l'usine partagent des aides (tests/usine/aides.py) : dossier importable depuis tous les tests.
sys.path.insert(0, str(ROOT / "tests" / "usine"))


def pytest_configure(config):
    config.addinivalue_line("markers", "reseau: test nécessitant un accès réseau")
    config.addinivalue_line("markers", "lent: test qui crée des dépôts git temporaires ou lance le hook (exclu par verifier.py --rapide)")
    config.addinivalue_line("markers", "scenarios: tests de scripts/scenarios.py contre un faux dépôt de scénarios")
    config.addinivalue_line("markers", "navigateur: test de scripts/lire_page.py --navigateur (Playwright + Chromium) ; ignoré sans Playwright hors CI")
    config.addinivalue_line("markers", "reseau_externe: test sur une vraie page web ; ignoré sauf RESEAU_EXTERNE=1")
    config.addinivalue_line("markers", "pdf: test de lecture d'un PDF par scripts/lire_page.py (pypdf) ; ignoré sans pypdf hors CI")


def pytest_collection_modifyitems(config, items):
    # pypdf et Playwright sont des dépendances de la couche adaptable (lire_page.py) : ignorées sur un poste qui ne
    # les a pas ; en CI (GITHUB_ACTIONS=true) leur absence fait échouer le test : jamais de faux vert.
    en_ci = os.environ.get("GITHUB_ACTIONS") == "true"
    if importlib.util.find_spec("pypdf") is None and not en_ci:
        sans = pytest.mark.skip(reason="pypdf absent : tests PDF lancés en CI")
        for item in items:
            if "pdf" in item.keywords:
                item.add_marker(sans)
    if importlib.util.find_spec("playwright") is None and not en_ci:
        sans = pytest.mark.skip(reason="Playwright absent : tests navigateur lancés en CI")
        for item in items:
            if "navigateur" in item.keywords:
                item.add_marker(sans)
    if os.environ.get("RESEAU_EXTERNE") == "1":
        return
    ignore = pytest.mark.skip(reason="page réelle : lancé seulement avec RESEAU_EXTERNE=1")
    for item in items:
        if "reseau_externe" in item.keywords:
            item.add_marker(ignore)
