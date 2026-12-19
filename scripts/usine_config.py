"""Lecture de factory.toml (paramètres du produit) et contrôle de factory.lock (noyau figé). Noyau du kit factory.

Usage :
  python scripts/usine_config.py valider                 configuration lisible et complète ? (code 0 / 2)
  python scripts/usine_config.py actif <windows|scenarios>   affiche « oui » ou « non »
  python scripts/usine_config.py installer               pip install des [tests].dependances_dev, puis [tests].installations
                                                         (sous Windows : [windows].installations, par cmd)
  python scripts/usine_config.py lock                    régénère factory.lock (mainteneur du kit, commit « tests: »)
  python scripts/usine_config.py controle-lock           compare le noyau commité (index git) à factory.lock
Option commune : --config <fichier> (défaut : factory.toml à la racine du dépôt courant).

Section facultative [kit] : modele = adresse git du dépôt modèle (factory-kit), lue par scripts/amorcer.py.
Une clé obligatoire absente ou mal typée n'a jamais de valeur par défaut : code 2 et message qui nomme la clé.
Le minimum protégé (MINIMUM) s'ajoute toujours aux chemins protégés et interdits en PR, et n'est jamais autorisé
hors commit « tests: » ni par la liste blanche d'une PR, quoi que dise factory.toml.
Codes : 0 ok ; 1 noyau modifié (controle-lock) ou installation en échec ; 2 configuration ou lock invalide, usage.
"""
import hashlib
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

FICHIER_CONFIG = "factory.toml"
FICHIER_LOCK = "factory.lock"
VERSION_KIT = "1.0.0"
DEBUT_NOYAU = "<!-- noyau:debut -->"
FIN_NOYAU = "<!-- noyau:fin -->"
SECTION_CLAUDE = "CLAUDE.md#noyau"
# Toujours protégés, toujours interdits dans une PR, jamais autorisés hors « tests: » : la configuration ne peut
# pas se déprotéger elle-même.
MINIMUM = ("factory.toml", "factory.lock", ".github/", "scripts/", ".claude/", "pyproject.toml")
# Fichiers du noyau figé, empreintes dans factory.lock.
FICHIERS_NOYAU = (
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
    SECTION_CLAUDE,
)
DEPOT = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


class ConfigInvalide(Exception):
    """Message lisible, qui nomme le fichier ou la clé fautive."""


def dans(chemin, liste):
    """Une entrée finissant par « / » est un préfixe de dossier, sinon un nom exact."""
    return any(chemin.startswith(e) if e.endswith("/") else chemin == e for e in liste)


def _section(data, nom, obligatoire=True):
    if nom not in data:
        if obligatoire:
            raise ConfigInvalide(f"{FICHIER_CONFIG} : section manquante [{nom}]")
        return None
    if not isinstance(data[nom], dict):
        raise ConfigInvalide(f"{FICHIER_CONFIG} : [{nom}] doit être une section")
    return data[nom]


def _cle(section, nom_section, cle, type_, obligatoire=True, defaut=None):
    if cle not in section:
        if obligatoire:
            raise ConfigInvalide(f"{FICHIER_CONFIG} : clé manquante [{nom_section}].{cle}")
        return defaut
    valeur = section[cle]
    if type_ == "liste":
        if not isinstance(valeur, list) or not all(isinstance(v, str) and v for v in valeur):
            raise ConfigInvalide(f"{FICHIER_CONFIG} : [{nom_section}].{cle} doit être une liste de chaînes non vides")
        return tuple(valeur)
    if type_ == "bool":
        if not isinstance(valeur, bool):
            raise ConfigInvalide(f"{FICHIER_CONFIG} : [{nom_section}].{cle} doit valoir true ou false")
        return valeur
    if not isinstance(valeur, str) or not valeur.strip():
        raise ConfigInvalide(f"{FICHIER_CONFIG} : [{nom_section}].{cle} doit être une chaîne non vide")
    return valeur


def analyser(octets):
    """Configuration validée à partir des octets de factory.toml. Lève ConfigInvalide."""
    try:
        data = tomllib.loads(octets.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ConfigInvalide(f"{FICHIER_CONFIG} illisible : {e}") from None
    chemins = _section(data, "chemins")
    tests = _section(data, "tests")
    scen = _section(data, "scenarios")
    config = {
        "proteges": tuple(dict.fromkeys(_cle(chemins, "chemins", "proteges", "liste") + MINIMUM)),
        "autorises": _cle(chemins, "chemins", "autorises", "liste"),
        "pr_autorises": _cle(chemins, "chemins", "pr_autorises", "liste"),
        "interdits_pr": tuple(dict.fromkeys(_cle(chemins, "chemins", "interdits_pr", "liste") + MINIMUM)),
        "noyau_tests": _cle(tests, "tests", "noyau", "liste"),
        "dependances_dev": _cle(tests, "tests", "dependances_dev", "liste"),
        "installations": _cle(tests, "tests", "installations", "liste", obligatoire=False, defaut=()),
    }
    actif = _cle(scen, "scenarios", "actif", "bool")
    scenarios = {"actif": actif, "raison": None, "depot": None, "commande": None, "installation": None}
    if actif:
        scenarios["depot"] = _cle(scen, "scenarios", "depot", "str")
        if not DEPOT.fullmatch(scenarios["depot"]):
            raise ConfigInvalide(f"{FICHIER_CONFIG} : [scenarios].depot doit être de la forme propriétaire/dépôt")
        scenarios["commande"] = _cle(scen, "scenarios", "commande", "liste")
        if not any("{entree}" in m for m in scenarios["commande"]):
            raise ConfigInvalide(f"{FICHIER_CONFIG} : [scenarios].commande doit contenir {{entree}}")
        scenarios["installation"] = _cle(scen, "scenarios", "installation", "str", obligatoire=False)
    else:
        scenarios["raison"] = _cle(scen, "scenarios", "raison", "str")
    config["scenarios"] = scenarios
    recette = _section(data, "recette", obligatoire=False)
    if recette is not None:
        recette = {"prefixe": _cle(recette, "recette", "prefixe", "str"),
                   "fichier": _cle(recette, "recette", "fichier", "str")}
        if not recette["prefixe"].startswith("tests:"):
            raise ConfigInvalide(f"{FICHIER_CONFIG} : [recette].prefixe doit commencer par « tests: »")
        if "{slug}" not in recette["fichier"]:
            raise ConfigInvalide(f"{FICHIER_CONFIG} : [recette].fichier doit contenir {{slug}}")
    config["recette"] = recette
    windows = _section(data, "windows", obligatoire=False)
    config["windows"] = False if windows is None else _cle(windows, "windows", "actif", "bool")
    config["installations_windows"] = () if windows is None else _cle(
        windows, "windows", "installations", "liste", obligatoire=False, defaut=())
    kit = _section(data, "kit", obligatoire=False)
    config["modele"] = None if kit is None else _cle(kit, "kit", "modele", "str")
    return config


def charger(chemin):
    """Configuration validée lue dans le fichier `chemin`. Lève ConfigInvalide (absent, illisible, incomplet)."""
    try:
        octets = Path(chemin).read_bytes()
    except FileNotFoundError:
        raise ConfigInvalide(f"{FICHIER_CONFIG} absent ({chemin})") from None
    except OSError as e:
        raise ConfigInvalide(f"{FICHIER_CONFIG} illisible ({chemin}) : {e}") from None
    return analyser(octets)


def autorise_hors_tests(chemin, config):
    """Un commit non « tests: » peut-il toucher `chemin` ? Le minimum protégé n'est jamais autorisé."""
    return dans(chemin, config["autorises"]) and not dans(chemin, MINIMUM)


# ---------- factory.lock ----------

def section_noyau(octets):
    """Octets de la section Noyau de CLAUDE.md, marqueurs compris ; None si les marqueurs manquent."""
    debut = octets.find(DEBUT_NOYAU.encode("utf-8"))
    fin = octets.find(FIN_NOYAU.encode("utf-8"))
    if debut < 0 or fin < debut:
        return None
    return octets[debut:fin + len(FIN_NOYAU.encode("utf-8"))]


def _blob_index(root, chemin):
    """Contenu commité (index git) de `chemin`, None s'il n'y est pas."""
    p = subprocess.run(["git", "cat-file", "blob", f":{chemin}"], cwd=root, capture_output=True)
    return p.stdout if p.returncode == 0 else None


def _blob_disque(root, chemin):
    f = Path(root) / chemin
    return f.read_bytes() if f.is_file() else None


def contenu_noyau(root, entree, lire=_blob_index):
    if entree == SECTION_CLAUDE:
        octets = lire(root, "CLAUDE.md")
        return None if octets is None else section_noyau(octets)
    return lire(root, entree)


def empreinte(octets):
    return hashlib.sha256(octets).hexdigest()


def lire_lock(octets):
    """{entrée: sha256} lu dans factory.lock. Lève ConfigInvalide."""
    try:
        data = tomllib.loads(octets.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ConfigInvalide(f"{FICHIER_LOCK} illisible : {e}") from None
    if not isinstance(data.get("version"), str):
        raise ConfigInvalide(f"{FICHIER_LOCK} : clé manquante version")
    emp = data.get("empreintes")
    if not isinstance(emp, dict) or not all(isinstance(v, str) for v in emp.values()):
        raise ConfigInvalide(f"{FICHIER_LOCK} : section manquante [empreintes]")
    manquantes = sorted(set(FICHIERS_NOYAU) - set(emp))
    if manquantes:
        raise ConfigInvalide(f"{FICHIER_LOCK} incomplet : entrée manquante {', '.join(manquantes)}")
    return emp


def controle_lock(root):
    """Compare le noyau commité (index git) à factory.lock. Retourne (code, lignes) : 0 conforme, 1 noyau modifié,
    2 lock absent ou invalide. Le contenu commité, pas le dossier de travail : aucune fin de ligne d'extraction."""
    octets = _blob_index(root, FICHIER_LOCK)
    if octets is None:
        return 2, [f"{FICHIER_LOCK} absent (non commité) : noyau non contrôlable"]
    try:
        emp = lire_lock(octets)
    except ConfigInvalide as e:
        return 2, [str(e)]
    lignes = []
    for entree in FICHIERS_NOYAU:
        contenu = contenu_noyau(root, entree)
        if contenu is None or empreinte(contenu) != emp[entree]:
            lignes.append(f"noyau modifié : {entree}")
    return (1 if lignes else 0), lignes


def ecrire_lock(root):
    lignes = [f'version = "{VERSION_KIT}"', "", "[empreintes]"]
    for entree in FICHIERS_NOYAU:
        contenu = contenu_noyau(root, entree, lire=_blob_disque)
        if contenu is None:
            raise ConfigInvalide(f"fichier noyau absent : {entree}")
        lignes.append(f'"{entree}" = "{empreinte(contenu)}"')
    (Path(root) / FICHIER_LOCK).write_bytes(("\n".join(lignes) + "\n").encode("utf-8"))


# ---------- ligne de commande ----------

def _racine():
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else "."


def installer(config, executer=subprocess.run, systeme=None):
    """pip install des dépendances de dev, puis chaque commande de [tests].installations (bash), ou sous Windows
    de [windows].installations (cmd) : « bash » y serait celui de WSL. 0 ou 1."""
    print("dépendances de dev : " + " ".join(config["dependances_dev"]), flush=True)
    if executer([sys.executable, "-m", "pip", "install", *config["dependances_dev"]]).returncode != 0:
        print("installation des dépendances de dev en échec", file=sys.stderr)
        return 1
    windows = (systeme or os.name) == "nt"
    for commande in (config.get("installations_windows", ()) if windows else config["installations"]):
        print(f"installation : {commande}", flush=True)
        args = ["cmd", "/d", "/s", "/c", commande] if windows else ["bash", "-eo", "pipefail", "-c", commande]
        if executer(args).returncode != 0:
            print(f"installation en échec : {commande}", file=sys.stderr)
            return 1
    return 0


def main(argv):
    args = list(argv)
    chemin = None
    if "--config" in args:
        i = args.index("--config")
        if i + 1 >= len(args):
            print("usage : --config <fichier>", file=sys.stderr)
            return 2
        chemin = args[i + 1]
        del args[i:i + 2]
    racine = _racine()
    chemin = chemin or str(Path(racine) / FICHIER_CONFIG)
    if args == ["lock"]:
        try:
            ecrire_lock(racine)
        except ConfigInvalide as e:
            print(f"erreur : {e}", file=sys.stderr)
            return 2
        print(f"{FICHIER_LOCK} écrit")
        return 0
    if args == ["controle-lock"]:
        code, lignes = controle_lock(racine)
        for l in lignes:
            print(l, file=sys.stderr)
        return code
    try:
        config = charger(chemin)
    except ConfigInvalide as e:
        print(f"erreur : {e}", file=sys.stderr)
        return 2
    if args == ["valider"]:
        print(f"{FICHIER_CONFIG} valide")
        return 0
    if args == ["actif", "windows"]:
        print("oui" if config["windows"] else "non")
        return 0
    if args == ["actif", "scenarios"]:
        print("oui" if config["scenarios"]["actif"] else "non")
        return 0
    if args == ["installer"]:
        return installer(config)
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stderr.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main(sys.argv[1:]))
