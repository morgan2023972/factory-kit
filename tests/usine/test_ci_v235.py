"""Critères V2.3.5 de l'analyseur portés dans le kit : rejeu sans mémoire (JA, prompt générique), aucun vrai numéro
d'issue avec un mot-clé de fermeture (JB1, JB3, JB2 règle de méthode).

JB1 : aucun fichier de tests/ ne contient un mot-clé de fermeture GitHub suivi d'un numéro autre que 0 ou 99999.
JB3 : la PR de l'usine garde son « Closes #n » réel dans pr-body.md ; aucun message de commit n'en porte.
Les consignes de recherche de source propres à l'analyseur (JA2-JA4, skill ajouter-traceur) ne sont pas reprises :
elles appartiennent aux consignes métier d'un produit. Aucune chaîne « mot-clé + dièse + numéro » en clair dans ce
fichier : le dièse est une constante, pour que JB1 passe sur ce fichier lui-même.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tests"
FACTORY = ROOT / ".github" / "workflows" / "factory.yml"
DIESE = chr(35)
AUTORISES = {"0", "99999"}
FERMETURE = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b[ \t]*:?[ \t]*" + DIESE + r"[ \t]*(\d+)", re.I)


def lire(chemin):
    return Path(chemin).read_bytes().decode("utf-8")


def noyau_claude():
    t = lire(ROOT / "CLAUDE.md")
    return t.split("<!-- noyau:debut -->", 1)[1].split("<!-- noyau:fin -->", 1)[0]


def section_agent():
    return noyau_claude().split("### Agent dans la CI", 1)[1]


def prompt():
    return lire(FACTORY).split("prompt: |", 1)[1].split("claude_args:", 1)[0]


def textes_usine():
    return {"prompt": prompt(), "CLAUDE.md": section_agent()}


OU = ["prompt", "CLAUDE.md"]


# ---------- JA1 : rejeu sans mémoire (mécanique générique) ----------

def test_JA1_le_prompt_dit_qu_un_commentaire_bloque_precedent_n_est_pas_une_preuve():
    p = prompt()
    assert "Rejeu" in p and "n'est pas une preuve" in p


# ---------- JB1 ----------

def test_JB1_aucun_mot_cle_de_fermeture_avec_un_vrai_numero_dans_tests():
    fautes = []
    n_fichiers = 0
    for f in sorted(TESTS.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts or f.suffix == ".pyc":
            continue
        try:
            texte = f.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue  # fichier binaire
        n_fichiers += 1
        for i, ligne in enumerate(texte.splitlines(), 1):
            for m in FERMETURE.finditer(ligne):
                if m.group(1) not in AUTORISES:
                    fautes.append(f"{f.relative_to(ROOT).as_posix()}:{i} : {m.group(0)}")
    assert n_fichiers > 25, n_fichiers  # le parcours a bien lu tests/
    assert fautes == [], "\n".join(fautes)


@pytest.mark.parametrize("texte,faute", [
    ("Closes " + DIESE + "18", True), ("closes" + DIESE + "7", True), ("FIXED: " + DIESE + "3", True),
    ("Resolves  " + DIESE + " 4", True), ("fix " + DIESE + "99998", True),
    ("Closes " + DIESE + "99999", False), ("close " + DIESE + "0", False),
    ("issue " + DIESE + "18", False), ("prefix " + DIESE + "5", False), ("closes " + DIESE + "${{ n }}", False),
])
def test_JB1_le_motif_du_controle(texte, faute):
    trouve = [m for m in FERMETURE.finditer(texte) if m.group(1) not in AUTORISES]
    assert bool(trouve) is faute, texte


# ---------- JB3 : « Closes #n » seulement dans pr-body.md ----------

@pytest.mark.parametrize("ou", OU)
def test_JB3_closes_seulement_dans_pr_body_aucun_message_de_commit(ou):
    t = textes_usine()[ou]
    assert "message de commit" in t
    assert "mot-clé de fermeture" in t
    assert "pr-body.md" in t
    assert re.search(r"(?:Aucun|aucun|jamais)[^.\n]{0,80}message de commit[^.\n]{0,160}mot-clé de fermeture|"
                     r"message de commit[^.\n]{0,160}(?:jamais|aucun)[^.\n]{0,80}mot-clé de fermeture", t), t


def test_JB3_le_prompt_garde_closes_n_dans_le_corps_de_la_pr():
    p = prompt()
    assert "Closes " + DIESE + "${{ github.event.issue.number }}" in p
    assert p.index("pr-body.md") < p.index("Closes " + DIESE + "${{")
    assert p.index("gh pr create") < p.index("Closes " + DIESE + "${{") < p.index("gh pr merge")


# ---------- règle de méthode (section Noyau de CLAUDE.md, hors agent) ----------

def test_JB2_claude_md_regle_de_methode_messages_de_commit():
    avant_agent = noyau_claude().split("### Agent dans la CI", 1)[0]
    assert "mot-clé de fermeture" in avant_agent
    assert "message de commit" in avant_agent
    assert "fermerait l'issue" in avant_agent
    assert "hook" in avant_agent and "refuse" in avant_agent
    assert "99999" in avant_agent  # numéro de test autorisé
