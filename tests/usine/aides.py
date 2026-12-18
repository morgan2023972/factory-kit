"""Aides partagées des tests de l'usine : dépôts temporaires munis du vrai noyau du kit.

poser_noyau(repo) copie dans un dépôt temporaire tous les fichiers du noyau figé (scripts/, workflows,
.claude/settings.json, CLAUDE.md), le vrai factory.lock et un factory.toml de test : le contrôle du lock passe,
seul le comportement testé varie.
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Configuration de test : les listes historiques de l'usine, noyau de tests à la racine de tests/.
CONFIG_TEST = """[chemins]
proteges = ["tests/", "scripts/", "pyproject.toml", ".claude/", ".github/"]
autorises = ["src/", "README.md", "CLAUDE.md"]
pr_autorises = ["tests/", "src/", "README.md"]
interdits_pr = [".github/", "scripts/", ".claude/", "pyproject.toml"]

[tests]
noyau = ["tests/test_acceptance.py"]
dependances_dev = ["pytest"]

[scenarios]
actif = false
raison = "dépôt de test"

[recette]
prefixe = "tests: ajouter "
fichier = "tests/test_element_{slug}.py"
"""

FICHIERS_NOYAU = (
    ".claude/settings.json",
    ".github/workflows/factory.yml",
    ".github/workflows/garde-chemins.yml",
    ".github/workflows/scenarios.yml",
    ".github/workflows/verifier.yml",
    ".github/workflows/windows.yml",
    "scripts/controle_message.py",
    "scripts/hook_tests_ajouter.py",
    "scripts/installer_hook.py",
    "scripts/scenarios.py",
    "scripts/usine_config.py",
    "scripts/verifier.py",
    "CLAUDE.md",
    "factory.lock",
)


def ecrire(repo, rel, texte):
    f = Path(repo) / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(texte.encode("utf-8"))


def poser_noyau(repo, config=CONFIG_TEST):
    """Copie le noyau réel du kit et écrit factory.toml (None : pas de factory.toml)."""
    for rel in FICHIERS_NOYAU:
        cible = Path(repo) / rel
        cible.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, cible)
    if config is not None:
        ecrire(repo, "factory.toml", config)


# ---------- workflows : extraction d'un bloc run: et exécution sous le shell de GitHub ----------

def etape_de(workflow, debut_nom):
    """L'étape dont le nom commence par `debut_nom` (une seule)."""
    import re
    texte = (ROOT / ".github" / "workflows" / workflow).read_bytes().decode("utf-8")
    trouvees = [e for e in re.split(r"\n(?=      - )", texte)[1:] if e.startswith(f"      - name: {debut_nom}")]
    assert len(trouvees) == 1, (workflow, debut_nom, len(trouvees))
    return trouvees[0]


def bloc_run(etape):
    import textwrap
    assert etape.count("        run: |\n") == 1
    return textwrap.dedent(etape.split("        run: |\n", 1)[1])


def trouver_bash():
    import os
    import subprocess
    if os.name == "nt":
        r = subprocess.run(["git", "--exec-path"], capture_output=True, text=True)
        racine = Path(r.stdout.strip()).parents[2]
        bash = racine / "usr" / "bin" / "bash.exe"
        assert bash.is_file(), f"bash de Git introuvable : {bash}"
        return str(bash), str(bash.parent)
    bash = shutil.which("bash")
    assert bash is not None, "bash introuvable"
    return bash, None


def faux_outil(dossier, nom, code_python):
    """Écrit dans `dossier` un faux outil `nom` (script Python lancé par /bin/sh) placé en tête du PATH."""
    import sys
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / f"faux_{nom}.py").write_bytes(code_python.encode("utf-8"))
    py = Path(sys.executable).as_posix()
    f = dossier / nom
    f.write_bytes(f'#!/bin/sh\nexec "{py}" "{(dossier / f"faux_{nom}.py").as_posix()}" "$@"\n'.encode("utf-8"))
    f.chmod(0o755)


def executer_sous_bash(script, env, cwd, binaires):
    """bash --noprofile --norc -eo pipefail <script>, faux outils de `binaires` en tête du PATH."""
    import os
    import subprocess
    import sys
    bash, outils = trouver_bash()
    py = Path(sys.executable).as_posix()
    if not (Path(binaires) / "python3").exists():
        f = Path(binaires) / "python3"
        f.write_bytes(f'#!/bin/sh\nexec "{py}" "$@"\n'.encode("utf-8"))
        f.chmod(0o755)
    chemins = [str(binaires)] + ([outils] if outils else []) + [os.environ.get("PATH", "")]
    tout = {**os.environ, **env, "PATH": os.pathsep.join(chemins)}
    fichier = Path(cwd) / "etape.sh"
    fichier.write_bytes(script.encode("utf-8"))
    r = subprocess.run([bash, "--noprofile", "--norc", "-eo", "pipefail", fichier.as_posix()],
                       env=tout, cwd=str(cwd), capture_output=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace").replace("\r\n", "\n")
