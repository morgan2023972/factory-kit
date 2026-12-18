"""Critères V2.0 de l'analyseur portés dans le kit : BA1/BA2 (garde-chemins : workflow statique + logique de
filtrage exécutée, liste blanche lue dans le factory.toml de la base), BB1 (auto-merge de l'usine), BC1/BC2 (prompt
générique). Les tests de texte du README et du skill de l'analyseur ne sont pas repris."""
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows"
ISSUE = "${{ github.event.issue.number }}"
MERGE = f"gh pr merge --auto --rebase factory/issue-{ISSUE}"


def lire(chemin):
    f = chemin if isinstance(chemin, Path) else WF / chemin
    assert f.is_file(), f"{f.relative_to(ROOT)} absent"
    return f.read_bytes().decode("utf-8")


def section(texte, titre):
    assert f"\n## {titre}\n" in texte, f"section « {titre} » absente"
    return texte.split(f"\n## {titre}\n", 1)[1].split("\n## ", 1)[0]


def prompt_factory():
    t = lire("factory.yml")
    return t.split("prompt: |", 1)[1].split("claude_args:", 1)[0]


# ---------- BA1 : garde-chemins, workflow statique ----------

def test_BA1_garde_chemins_sur_pull_request_target_vers_main():
    t = lire("garde-chemins.yml")
    assert re.search(
        r"^on:\n  pull_request_target:\n    branches: \[main\]\n    types: \[opened, synchronize, reopened, edited\]\s*$",
        t, re.M)
    assert not re.search(r"^  (pull_request|push|workflow_run|issue_comment|workflow_dispatch|schedule):", t, re.M)


def test_BA1_garde_chemins_permissions_en_lecture_seule():
    t = lire("garde-chemins.yml")
    assert t.count("permissions:") == 1
    assert re.search(r"^permissions:\n  contents: read\n  pull-requests: read\s*$", t, re.M)
    assert "secrets." not in t  # le jeton est celui du workflow


def test_BA1_un_seul_job_garde_chemins():
    t = lire("garde-chemins.yml")
    m = re.search(r"^jobs:\n((?:  .*\n|\n)+)", t, re.M)
    assert m, "bloc jobs absent"
    assert re.findall(r"^  (\S+):\s*$", m.group(1), re.M) == ["garde-chemins"]


def test_BA1_aucun_checkout_ni_code_de_la_pr():
    t = lire("garde-chemins.yml")
    assert "uses:" not in t  # ni actions/checkout ni setup-python : aucune action tierce
    assert "checkout" not in t
    assert not re.search(r"\bgit\b", t)
    for interdit in ("pip ", "python scripts", "scripts/verifier", "pytest", "npm ", "make ", "bash ", "source "):
        assert interdit not in t, interdit
    assert "head.ref" not in t and "head.repo" not in t  # ni branche ni dépôt de la PR


def test_BA1_les_fichiers_viennent_de_l_api_par_l_environnement():
    t = lire("garde-chemins.yml")
    assert 'gh api --paginate "repos/$REPO/pulls/$PR/files"' in t
    assert "previous_filename" in t  # un renommage depuis un chemin interdit est vu
    assert "GH_TOKEN: ${{ github.token }}" in t
    assert "REPO: ${{ github.repository }}" in t
    assert "PR: ${{ github.event.pull_request.number }}" in t
    assert "HEAD_SHA: ${{ github.event.pull_request.head.sha }}" in t
    run = t.split("        run:", 1)[1]
    assert "${{" not in run  # aucune valeur de l'événement interpolée dans le script shell


def test_BA1_controles_de_coherence_head_et_nombre_de_fichiers():
    t = lire("garde-chemins.yml")
    assert "changed_files" in t  # troncature de l'API : nombre de lignes comparé à changed_files
    assert ".head.sha" in t and '"$HEAD_SHA"' in t  # la PR n'a pas bougé pendant le listage
    assert "ATTENDUS" in t
    assert t.count("<<'PY'") == 1
    assert re.search(r"python3 -I - \"\$RUNNER_TEMP/[^\"\s]+\" \"\$RUNNER_TEMP/factory-base\.toml\" <<'PY'", t)


# ---------- BA2 : logique de filtrage, le script du workflow est exécuté ----------

def script_garde():
    t = lire("garde-chemins.yml")
    assert t.count("<<'PY'") == 1
    lignes = t.split("<<'PY'\n", 1)[1].split("\n")
    corps = []
    for l in lignes:
        if l.strip() == "PY":
            break
        corps.append(l)
    else:
        raise AssertionError("fin du heredoc PY absente")
    return textwrap.dedent("\n".join(corps) + "\n")


CONFIG_BASE = """[chemins]
proteges = ["tests/"]
autorises = ["src/"]
pr_autorises = ["tests/", "src/", "README.md"]
interdits_pr = [".github/"]
"""


def garde(tmp_path, fichiers, attendus="auto", config=CONFIG_BASE):
    """Le script Python du workflow, avec le factory.toml de la base (`config`) en second argument."""
    base = tmp_path / "factory-base.toml"
    base.write_bytes(config.encode("utf-8"))
    tsv = tmp_path / "fichiers.tsv"
    tsv.write_bytes("".join(f"{n}\t{p}\n" for n, p in fichiers).encode("utf-8"))
    env = os.environ.copy()
    env.pop("ATTENDUS", None)
    if attendus == "auto":
        env["ATTENDUS"] = str(len(fichiers))
    elif attendus is not None:
        env["ATTENDUS"] = attendus
    r = subprocess.run([sys.executable, "-I", "-", str(tsv), str(base)], input=script_garde().encode("utf-8"),
                       env=env, capture_output=True, timeout=60)
    return r.returncode, r.stdout.decode("utf-8").replace("\r\n", "\n"), r.stderr.decode("utf-8", "replace")


VERTS = [
    [("tests/test_x.py", "")],
    [("src/exemple/formats.py", ""), ("README.md", ""), ("tests/fixtures/a/b.txt", "")],
    [("tests/é.py", "")],
    [("src/b.py", "src/a.py")],
    [("tests/new.py", "tests/old.py")],
]


@pytest.mark.parametrize("fichiers", VERTS)
def test_BA1_pr_limitee_a_tests_src_readme_est_verte(tmp_path, fichiers):
    code, out, err = garde(tmp_path, fichiers)
    assert code == 0, (out, err)


ROUGES = [
    (".github/workflows/verifier.yml", ""),
    (".github/workflows/garde-chemins.yml", ""),
    ("scripts/verifier.py", ""),
    (".claude/settings.json", ""),
    (".claude/skills/ajouter-un-element/SKILL.md", ""),
    ("factory.toml", ""),
    ("factory.lock", ""),
    ("pyproject.toml", ""),
    ("CLAUDE.md", ""),
    (".gitignore", ""),
    ("docs/README.md", ""),
    ("docs/é.md", ""),
    ("README.md.bak", ""),
    ("readme.md", ""),
    ("srcx/a.py", ""),
    ("testsx/a.py", ""),
    ("tests", ""),
    ("src", ""),
    ("tests/../.github/workflows/x.yml", ""),
    ("src/a.py", ".github/workflows/x.yml"),  # renommage depuis un chemin interdit
    ("README.md", "scripts/verifier.py"),
    (".github/workflows/x.yml", "src/a.py"),  # renommage vers un chemin interdit
]



@pytest.mark.parametrize("nom,avant", ROUGES)
def test_BA2_chemin_hors_liste_blanche_rend_la_pr_rouge(tmp_path, nom, avant):
    code, out, err = garde(tmp_path, [("src/ok.py", ""), (nom, avant)])
    assert code == 1, (out, err)
    fautif = nom if not avant or avant.startswith(("src/", "tests/")) else avant
    assert fautif in out  # le fichier fautif est listé sur stdout


def test_BA2_modifier_verifier_yml_avec_le_reste_de_la_pr_valide_reste_rouge(tmp_path):
    fichiers = [("tests/test_a.py", ""), ("src/a.py", ""), ("README.md", ""), (".github/workflows/verifier.yml", "")]
    code, out, _ = garde(tmp_path, fichiers)
    assert code == 1
    assert ".github/workflows/verifier.yml" in out


def test_BA2_liste_vide_est_rouge(tmp_path):
    assert garde(tmp_path, [])[0] == 1


@pytest.mark.parametrize("attendus", ["2", "0", "abc", "", None])
def test_BA2_nombre_de_fichiers_different_de_changed_files_est_rouge(tmp_path, attendus):
    code, out, err = garde(tmp_path, [("tests/a.py", "")], attendus=attendus)
    assert code == 1, (out, err)


# ---------- BB1 : factory.yml active l'auto-merge, commande exacte ----------

def test_BB1_prompt_active_l_auto_merge_apres_la_creation_de_la_pr():
    p = prompt_factory()
    assert MERGE in p
    assert p.index("gh pr create") < p.index(MERGE)
    assert "Ne fusionne pas" not in lire("factory.yml")


def test_BB1_commande_de_fusion_exacte_et_unique_dans_les_outils():
    t = lire("factory.yml")
    allowed = t.split("--allowedTools", 1)[1].split("--disallowedTools", 1)[0]
    assert f"Bash({MERGE})" in allowed
    assert allowed.count("gh pr merge") == 1
    assert "Bash(gh pr merge:*)" not in t and "Bash(gh pr merge *" not in t
    for interdit in ("--admin", "--squash", "--merge", "gh api", "gh workflow", "gh run"):
        assert interdit not in allowed, interdit


def test_BB1_permissions_et_branche_inchangees():
    t = lire("factory.yml")
    bloc = re.search(r"^    permissions:\n((?:      .*\n)+)", t, re.M)
    perms = dict(l.strip().split(": ") for l in bloc.group(1).splitlines())
    assert perms == {"contents": "write", "issues": "write", "pull-requests": "write", "id-token": "write"}
    assert "Bash(git push origin factory/issue-" + ISSUE + ")" in t


# ---------- BC1 : pas d'installer_hook en CI ----------

def test_BC1_prompt_ne_relance_pas_installer_hook():
    t = lire("factory.yml")
    assert "python scripts/installer_hook.py" in t.split("prompt: |", 1)[0]  # fait par le workflow
    p = prompt_factory()
    assert "installer_hook" in p and "déjà" in p
    assert "Bash(python" not in t.split("--allowedTools", 1)[1].split("--disallowedTools", 1)[0].replace("Bash(python -m pytest:*)", "").replace("Bash(python scripts/lire_page.py:*)", "")


# ---------- BC2 : recherche autonome de la source officielle ----------

def test_BC2_les_commits_feat_de_l_agent_restent_dans_la_liste_blanche():
    p = prompt_factory()
    assert "[chemins].pr_autorises" in p  # la liste blanche de garde-chemins, lue dans factory.toml
    ligne = p.split("Ne touche jamais", 1)[1].split("\n", 1)[0]
    for protege in (".github/", "scripts/", ".claude/", "pyproject.toml", "factory.toml", "factory.lock", "CLAUDE.md"):
        assert protege in ligne, protege


# ---------- BB2 / correction d'AC3 : README et CLAUDE.md ----------

def test_V20_claude_md_agent_active_l_auto_merge():
    s = lire(ROOT / "CLAUDE.md").split("### Agent dans la CI", 1)[1].split("<!-- noyau:fin -->", 1)[0]
    assert "gh pr merge --auto --rebase factory/issue-<n>" in s
    assert "installer_hook" in s
    assert "garde-chemins" in s
