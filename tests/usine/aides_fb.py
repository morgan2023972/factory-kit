"""Aides des tests FB (amorçage et audit) : modèle local, faux GitHub, lancement des scripts.

Aucun réseau : le modèle est une copie locale du kit (un commit « tests: »), les dépôts « GitHub » sont des dépôts
nus locaux créés par le faux gh (tests/usine/faux_github.py), placé en tête du PATH (cale sh, et .cmd sous Windows).
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROPRIETAIRE = "proprio"
IDENTITE = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}


def git(*args, cwd=None, env=None):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, env=env)
    assert r.returncode == 0, (args, r.stderr.decode("utf-8", "replace"))
    return r.stdout.decode("utf-8").strip()


def creer_modele(dossier):
    """Copie des fichiers du kit (suivis ou nouveaux, hors ignorés) dans un dépôt neuf : un commit « tests: »."""
    dossier = Path(dossier)
    fichiers = git("ls-files", "--cached", "--others", "--exclude-standard", "-z", cwd=ROOT).split("\0")
    for rel in filter(None, fichiers):
        source = ROOT / rel
        if source.is_file():
            cible = dossier / rel
            cible.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, cible)
    env = {**os.environ, **IDENTITE}
    git("init", "-q", "-b", "main", cwd=dossier)
    git("config", "core.autocrlf", "false", cwd=dossier)
    git("add", "-A", cwd=dossier)
    git("commit", "-q", "--no-verify", "-m", "tests: modèle du kit", cwd=dossier, env=env)
    return dossier


def poser_cale(dossier, nom, script):
    """Commande `nom` qui lance `script` avec l'interpréteur courant (sh sous POSIX, .cmd sous Windows)."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    py = Path(sys.executable)
    if os.name == "nt":
        (dossier / f"{nom}.cmd").write_bytes(f'@"{py}" "{script}" %*\r\n'.encode("utf-8"))
    else:
        f = dossier / nom
        f.write_bytes(f'#!/bin/sh\nexec "{py.as_posix()}" "{Path(script).as_posix()}" "$@"\n'.encode("utf-8"))
        f.chmod(0o755)


def poser_vrai(dossier, nom):
    """Commande `nom` qui relaie vers le vrai programme (pour un PATH réduit à quelques outils)."""
    vrai = shutil.which(nom)
    assert vrai is not None, nom
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        (dossier / f"{nom}.cmd").write_bytes(f'@"{vrai}" %*\r\n'.encode("utf-8"))
    else:
        f = dossier / nom
        f.write_bytes(f'#!/bin/sh\nexec "{vrai}" "$@"\n'.encode("utf-8"))
        f.chmod(0o755)


class Github:
    """Faux GitHub d'un test : état, journal, dépôts nus, environnement des scripts."""

    def __init__(self, tmp, modele, connecte=True):
        self.tmp = Path(tmp)
        self.modele = Path(modele)
        self.bin = self.tmp / "bin"
        self.nus = self.tmp / "github"
        self.nus.mkdir(parents=True, exist_ok=True)
        self.etat_f = self.tmp / "etat.json"
        self.journal_f = self.tmp / "journal.jsonl"
        self.journal_f.write_bytes(b"")
        self.ecrire_etat({"connecte": connecte, "login": PROPRIETAIRE, "depots": {}})
        poser_cale(self.bin, "gh", ROOT / "tests" / "usine" / "faux_github.py")
        # Dossier de lancement : un « clone du kit » réduit à son factory.toml, [kit].modele = modèle local.
        self.kit = self.tmp / "kit"
        self.kit.mkdir()
        texte = (self.modele / "factory.toml").read_bytes().decode("utf-8")
        ligne = next(l for l in texte.splitlines() if l.startswith("modele = "))
        texte = texte.replace(ligne, f"modele = {json.dumps(self.modele.as_posix())}")
        (self.kit / "factory.toml").write_bytes(texte.encode("utf-8"))
        self.produits = self.tmp / "produits"

    # ---------- état ----------
    def etat(self):
        return json.loads(self.etat_f.read_text(encoding="utf-8"))

    def ecrire_etat(self, etat):
        self.etat_f.write_text(json.dumps(etat, ensure_ascii=False), encoding="utf-8")

    def modifier(self, fonction):
        etat = self.etat()
        fonction(etat)
        self.ecrire_etat(etat)

    def journal(self):
        lignes = self.journal_f.read_text(encoding="utf-8").splitlines()
        return [json.loads(l) for l in lignes if l.strip()]

    def ecritures(self):
        """(méthode, chemin, corps JSON, octets bruts du corps) des appels non GET."""
        res = []
        for appel in self.journal():
            argv = appel["argv"]
            if argv[:1] == ["api"] and "-X" in argv:
                methode = argv[argv.index("-X") + 1]
                corps = json.loads(appel["entree"]) if appel["entree"].strip() else None
                res.append((methode, argv[-1], corps, bytes.fromhex(appel["entree_hex"])))
        return res

    def vider_journal(self):
        self.journal_f.write_bytes(b"")

    # ---------- dépôts nus ----------
    def nu(self, nom):
        return self.nus / PROPRIETAIRE / f"{nom}.git"

    def creer_depot(self, nom, prive=False, fichiers=None):
        """Dépôt existant côté GitHub (avec, si `fichiers`, un commit sur main)."""
        def f(etat):
            etat["depots"][f"{PROPRIETAIRE}/{nom}"] = {
                "name": nom, "full_name": f"{PROPRIETAIRE}/{nom}", "private": prive, "description": None,
                "allow_merge_commit": True, "allow_squash_merge": True, "allow_rebase_merge": True,
                "allow_auto_merge": False, "delete_branch_on_merge": False, "labels": [], "protection": None,
                "secrets": [], "runs": {}}
        self.modifier(f)
        self.nu(nom).parent.mkdir(parents=True, exist_ok=True)
        git("init", "-q", "--bare", "-b", "main", str(self.nu(nom)))
        if fichiers:
            src = self.tmp / f"src-{nom}"
            src.mkdir()
            for rel, texte in fichiers.items():
                (src / rel).write_text(texte, encoding="utf-8")
            env = {**os.environ, **IDENTITE}
            git("init", "-q", "-b", "main", cwd=src)
            git("add", "-A", cwd=src)
            git("commit", "-q", "--no-verify", "-m", "contenu", cwd=src, env=env)
            git("push", "-q", str(self.nu(nom)), "main", cwd=src)

    # ---------- environnement et lancement ----------
    def env(self, chemin=None, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(IDENTITE)
        env.update({"FAUX_GH_ETAT": str(self.etat_f), "FAUX_GH_JOURNAL": str(self.journal_f),
                    "FAUX_GH_GIT": str(self.nus), "FACTORY_GIT_BASE": self.nus.as_uri(),
                    "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
        env["PATH"] = chemin if chemin is not None else str(self.bin) + os.pathsep + env.get("PATH", "")
        env.update(extra)
        return env

    def lancer(self, script, *args, cwd=None, env=None):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / script), *map(str, args)],
                           cwd=cwd or self.kit, capture_output=True, env=env or self.env())
        return (r.returncode, r.stdout.decode("utf-8").replace("\r\n", "\n"),
                r.stderr.decode("utf-8").replace("\r\n", "\n"))

    def amorcer(self, nom="produit", *args, **kw):
        return self.lancer("amorcer.py", nom, "--dossier", self.produits, *args, **kw)

    def audit(self, *args, **kw):
        return self.lancer("audit_usine.py", *args, **kw)

    def completer(self, nom="produit"):
        """Pose ce qu'amorcer.py laisse à la main : secrets et un run de garde-chemins réussi."""
        def f(etat):
            d = etat["depots"][f"{PROPRIETAIRE}/{nom}"]
            d["secrets"] = ["CLAUDE_CODE_OAUTH_TOKEN", "SCENARIOS_TOKEN"]
            d["runs"] = {"garde-chemins.yml": [{"conclusion": "success"}]}
        self.modifier(f)
