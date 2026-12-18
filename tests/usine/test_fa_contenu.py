"""Critère Kit 1.0 FA1 : aucun mot propre à l'analyseur d'origine dans le noyau, les workflows et les gabarits.

Périmètre (lecture par défaut du plan, §7 point 6) : scripts/ (lire_page.py compris), .github/workflows/, .claude/
(réglages, consignes, gabarit de skill), section Noyau de CLAUDE.md, factory.toml et factory.lock. Le README et le
produit témoin ne sont pas contrôlés (le README raconte l'origine du kit). Les mots sont construits à l'exécution.
"""
import re

from aides import ROOT

MOTS = ("shop" + "ify", "tra" + "ceur", "con" + "sent")
MOTIF = re.compile("|".join(MOTS), re.I)


def fichiers_controles():
    fichiers = []
    for dossier in ("scripts", ".github/workflows", ".claude"):
        fichiers += [f for f in sorted((ROOT / dossier).rglob("*")) if f.is_file() and "__pycache__" not in f.parts]
    fichiers += [ROOT / "factory.toml", ROOT / "factory.lock"]
    return fichiers


def section_noyau():
    t = (ROOT / "CLAUDE.md").read_bytes().decode("utf-8")
    return t.split("<!-- noyau:debut -->", 1)[1].split("<!-- noyau:fin -->", 1)[0]


def test_fa1_liste_des_fichiers_controles_non_vide():
    noms = {f.relative_to(ROOT).as_posix() for f in fichiers_controles()}
    for attendu in ("scripts/verifier.py", "scripts/usine_config.py", "scripts/lire_page.py",
                    ".github/workflows/factory.yml", ".github/workflows/garde-chemins.yml",
                    ".claude/settings.json", ".claude/skills/ajouter-un-element/SKILL.md", "factory.toml"):
        assert attendu in noms, attendu


def test_fa1_aucun_mot_metier_dans_noyau():
    trouves = []
    for f in fichiers_controles():
        texte = f.read_bytes().decode("utf-8", "replace")
        for i, ligne in enumerate(texte.splitlines(), 1):
            if MOTIF.search(ligne):
                trouves.append(f"{f.relative_to(ROOT).as_posix()}:{i} : {ligne.strip()[:120]}")
    assert trouves == [], "\n".join(trouves)


def test_fa1_aucun_mot_metier_dans_la_section_noyau_de_claude_md():
    trouves = [l for l in section_noyau().splitlines() if MOTIF.search(l)]
    assert trouves == [], trouves


def test_fa1_le_motif_detecte_les_mots_casse_ignoree():
    for mot in MOTS:
        assert MOTIF.search(mot.upper()) and MOTIF.search(mot.capitalize())
