"""Exécute les scénarios cachés (dépôt privé séparé) contre le produit. Noyau du kit factory.

Usage :
  python scripts/scenarios.py --etat                     affiche « oui » ou « non » ([scenarios].actif)
  python scripts/scenarios.py --cloner <destination>     clone [scenarios].depot avec le secret SCENARIOS_TOKEN
  python scripts/scenarios.py --installer                lance [scenarios].installation (si présente)
  python scripts/scenarios.py <chemin_du_depot>          exécute les scénarios
Option commune : --config <fichier> (défaut : factory.toml du dossier courant).

Le dépôt contient scenarios/<nom>/entree/ et scenarios/<nom>/attendu.json :
  {"code_sortie": 0|1|2, "sortie": <JSON attendu sur la sortie standard>}
Pour chaque scénario, lance [scenarios].commande ({entree} remplacé par le chemin absolu de entree/ ; un premier
élément « python » désigne l'interpréteur courant) et compare le code de sortie et le JSON de la sortie standard
(égalité stricte : ordre des listes compris, 1 ≠ 1.0 ≠ true). Rien du contenu d'un scénario n'est jamais affiché :
seulement « <nom> OK » ou « <nom> ÉCHEC ».

Désactivé ([scenarios].actif = false) : affiche la raison, code 0, sans rien exécuter. Désactivation toujours
explicite : une configuration absente ou incomplète donne le code 2, jamais un vert par défaut.
Codes : 0 tous conformes (ou désactivé) ; 1 au moins un ÉCHEC ; 2 exécution impossible ou incomplète (le 2 prime
sur le 1) : configuration invalide, dépôt inaccessible, secret absent, aucun scénario, attendu.json manquant ou
invalide, entree/ manquant, commande introuvable.
"""
import base64
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usine_config  # noqa: E402

CLES_ATTENDU = {"code_sortie", "sortie"}


class AttenduInvalide(Exception):
    pass


class CommandeIntrouvable(Exception):
    pass


def canonique(valeur):
    """Forme comparable d'une valeur JSON : clés triées, types distingués (1, 1.0 et true diffèrent)."""
    return json.dumps(valeur, sort_keys=True, ensure_ascii=False)


def _charger_attendu(chemin):
    """Retourne (code, sortie canonique) ou lève AttenduInvalide. Aucun détail du contenu n'est conservé."""
    try:
        data = json.loads(chemin.read_bytes().decode("utf-8"))
    except (OSError, ValueError):  # UnicodeDecodeError et JSONDecodeError héritent de ValueError
        raise AttenduInvalide()
    if not isinstance(data, dict) or set(data) != CLES_ATTENDU:
        raise AttenduInvalide()
    code = data["code_sortie"]
    if isinstance(code, bool) or code not in (0, 1, 2):
        raise AttenduInvalide()
    return code, canonique(data["sortie"])


def _commande(config, entree):
    cmd = [m.replace("{entree}", str(entree)) for m in config["scenarios"]["commande"]]
    if cmd[0] == "python":
        cmd[0] = sys.executable
    return cmd


def _obtenu(config, entree):
    """Lance la commande ; (code, sortie canonique) ou None si la sortie n'est pas du JSON."""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(_commande(config, entree), capture_output=True, env=env)
    except OSError:
        raise CommandeIntrouvable()
    try:
        sortie = json.loads(proc.stdout.decode("utf-8"))
    except ValueError:
        return None
    return proc.returncode, canonique(sortie)


def executer(racine, config):
    if not config["scenarios"]["actif"]:
        print(f"scénarios désactivés par factory.toml : {config['scenarios']['raison']}")
        return 0
    racine = Path(racine)
    if not racine.is_dir():
        print("dépôt de scénarios inaccessible", file=sys.stderr)
        return 2
    dossier = racine / "scenarios"
    noms = sorted(d.name for d in dossier.iterdir() if d.is_dir() and not d.name.startswith(".")) \
        if dossier.is_dir() else []
    if not noms:
        print("aucun scénario", file=sys.stderr)
        return 2
    echec = erreur = False
    for nom in noms:
        fichier = dossier / nom / "attendu.json"
        entree = dossier / nom / "entree"
        if not fichier.is_file():
            print(f"{nom} : attendu.json manquant", file=sys.stderr)
            erreur = True
            continue
        if not entree.is_dir():
            print(f"{nom} : entree/ manquant", file=sys.stderr)
            erreur = True
            continue
        try:
            attendu = _charger_attendu(fichier)
        except AttenduInvalide:
            print(f"{nom} : attendu.json invalide", file=sys.stderr)
            erreur = True
            continue
        try:
            obtenu = _obtenu(config, entree.resolve())
        except CommandeIntrouvable:
            print(f"{nom} : commande introuvable ([scenarios].commande)", file=sys.stderr)
            erreur = True
            continue
        if obtenu == attendu:
            print(f"{nom} OK")
        else:
            print(f"{nom} ÉCHEC")
            echec = True
    if erreur:
        return 2
    return 1 if echec else 0


def cloner(config, destination):
    if not config["scenarios"]["actif"]:
        print(f"scénarios désactivés par factory.toml : {config['scenarios']['raison']}")
        return 0
    token = os.environ.get("SCENARIOS_TOKEN", "")
    if not token:
        print("secret SCENARIOS_TOKEN absent", file=sys.stderr)
        return 2
    url = f"https://github.com/{config['scenarios']['depot']}.git"
    basic = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"  # jamais d'invite interactive
    # le jeton passe par l'environnement, jamais par la ligne de commande
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "http.extraHeader"
    env["GIT_CONFIG_VALUE_0"] = f"Authorization: Basic {basic}"
    try:
        proc = subprocess.run(["git", "clone", "--depth", "1", "--quiet", url, str(destination)],
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError:
        print("dépôt de scénarios inaccessible (git introuvable)", file=sys.stderr)
        return 2
    if proc.returncode != 0:  # la sortie de git n'est jamais affichée
        print("dépôt de scénarios inaccessible", file=sys.stderr)
        return 2
    return 0


def installer(config):
    commande = config["scenarios"]["installation"] if config["scenarios"]["actif"] else None
    if not commande:
        print("aucune installation ([scenarios].installation absente)")
        return 0
    print(f"installation : {commande}", flush=True)
    return 0 if subprocess.run(["bash", "-eo", "pipefail", "-c", commande]).returncode == 0 else 2


def main(argv):
    args = list(argv)
    chemin = usine_config.FICHIER_CONFIG
    if "--config" in args:
        i = args.index("--config")
        if i + 1 >= len(args):
            print("usage : --config <fichier>", file=sys.stderr)
            return 2
        chemin = args[i + 1]
        del args[i:i + 2]
    usage = len(args) not in (1, 2) or (len(args) == 2 and args[0] != "--cloner") \
        or (len(args) == 1 and args[0].startswith("--") and args[0] not in ("--etat", "--installer"))
    if usage:
        print("usage : scenarios.py [--config <fichier>] --etat | --cloner <destination> | --installer "
              "| <chemin_du_depot>", file=sys.stderr)
        return 2
    try:
        config = usine_config.charger(chemin)
    except usine_config.ConfigInvalide as e:
        print(f"erreur : {e}", file=sys.stderr)
        return 2
    if args == ["--etat"]:
        if config["scenarios"]["actif"]:
            print("oui")
        else:
            print("non")
            print(f"scénarios désactivés par factory.toml : {config['scenarios']['raison']}", file=sys.stderr)
        return 0
    if args == ["--installer"]:
        return installer(config)
    if args[0] == "--cloner":
        return cloner(config, args[1])
    return executer(args[0], config)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stderr.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main(sys.argv[1:]))
