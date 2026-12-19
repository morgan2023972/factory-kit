"""Audit en lecture seule des réglages GitHub d'un produit amorcé avec le kit factory.

Usage : python scripts/audit_usine.py [<propriétaire/dépôt>]
Sans argument : le dépôt du remote « origin » du dossier courant, et le contrôle du lock est fait sur ce clone.
Ne fait que des lectures (gh api GET). Contrôles :
  labels « factory » et « bloqué » ; fusion : rebase seul, auto-merge, suppression des branches fusionnées ;
  protection de main : checks requis verifier, scenarios-caches, garde-chemins, strict, historique linéaire,
  aucune approbation requise ; secrets CLAUDE_CODE_OAUTH_TOKEN et SCENARIOS_TOKEN (par leur nom) ;
  dépôt de scénarios existant et privé (si [scenarios].actif) ; dernier run de garde-chemins : un
  startup_failure (policy pull_request_target absente) ou aucun run compte comme un manque ;
  factory.lock (sans argument seulement).
Sortie : une ligne par contrôle, « OK : … » ou « MANQUE : … » avec le lien du réglage.
Codes : 0 tout en place ; 1 au moins un manque (chacun nommé) ; 2 contrôle impossible (gh absent ou non
connecté, dépôt introuvable, droits insuffisants). Le 2 prime sur le 1.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usine_config  # noqa: E402

LABELS = ("factory", "bloqué")
CHECKS_REQUIS = ("verifier", "scenarios-caches", "garde-chemins")
SECRETS = ("CLAUDE_CODE_OAUTH_TOKEN", "SCENARIOS_TOKEN")
ORIGINE = re.compile(r"github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$")


class Impossible(Exception):
    pass


class Introuvable(Exception):
    pass


def env_utf8():
    return {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


def lancer(args, cwd=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace", env=env_utf8())


def api(gh, chemin, brut=False):
    args = [gh, "api"] + (["-H", "Accept: application/vnd.github.raw"] if brut else []) + [chemin]
    r = lancer(args)
    if r.returncode != 0:
        message = (r.stderr or r.stdout).strip()
        if "(HTTP 404)" in message:
            raise Introuvable(message)
        raise Impossible(f"gh api {chemin} : {message}")
    return r.stdout if brut else json.loads(r.stdout)


def auditer(depot, gh, clone=None, sortie=print):
    manques = []

    def ok(texte):
        sortie(f"OK : {texte}")

    def manque(texte, lien):
        manques.append(texte)
        sortie(f"MANQUE : {texte} ({lien})")

    reglages = f"https://github.com/{depot}/settings"
    try:
        info = api(gh, f"repos/{depot}")
    except Introuvable:
        raise Impossible(f"dépôt introuvable : {depot}")

    presents = {l["name"] for l in api(gh, f"repos/{depot}/labels?per_page=100")}
    for label in LABELS:
        if label in presents:
            ok(f"label {label}")
        else:
            manque(f"label {label}", f"https://github.com/{depot}/labels")

    attendus = {"allow_rebase_merge": True, "allow_merge_commit": False, "allow_squash_merge": False,
                "allow_auto_merge": True, "delete_branch_on_merge": True}
    for cle, valeur in attendus.items():
        if info.get(cle) is valeur:
            ok(f"fusion : {cle} = {str(valeur).lower()}")
        else:
            manque(f"fusion : {cle} doit valoir {str(valeur).lower()}", reglages)

    try:
        prot = api(gh, f"repos/{depot}/branches/main/protection")
    except Introuvable:
        prot = None
        manque("protection de main absente", f"{reglages}/branches")
    if prot is not None:
        rsc = prot.get("required_status_checks") or {}
        contexts = set(rsc.get("contexts") or []) | {c.get("context") for c in rsc.get("checks") or []}
        for check in CHECKS_REQUIS:
            if check in contexts:
                ok(f"check requis {check}")
            else:
                manque(f"check requis {check}", f"{reglages}/branches")
        if rsc.get("strict") is True:
            ok("checks requis à jour avec main (strict)")
        else:
            manque("checks requis : « à jour avec main » (strict)", f"{reglages}/branches")
        if (prot.get("required_linear_history") or {}).get("enabled") is True:
            ok("historique linéaire")
        else:
            manque("historique linéaire", f"{reglages}/branches")
        if prot.get("required_pull_request_reviews"):
            manque("approbation requise : à retirer (l'agent fusionne seul)", f"{reglages}/branches")
        else:
            ok("aucune approbation requise")

    secrets = {s["name"] for s in api(gh, f"repos/{depot}/actions/secrets").get("secrets", [])}
    for secret in SECRETS:
        if secret in secrets:
            ok(f"secret {secret}")
        else:
            manque(f"secret {secret}", f"{reglages}/secrets/actions")

    try:
        config = usine_config.analyser(api(gh, f"repos/{depot}/contents/{usine_config.FICHIER_CONFIG}",
                                           brut=True).encode("utf-8"))
    except Introuvable:
        raise Impossible(f"{usine_config.FICHIER_CONFIG} absent de {depot}")
    except usine_config.ConfigInvalide as e:
        raise Impossible(str(e))
    if config["scenarios"]["actif"]:
        depot_sc = config["scenarios"]["depot"]
        try:
            sc = api(gh, f"repos/{depot_sc}")
            if sc.get("private") is True:
                ok(f"dépôt de scénarios {depot_sc} privé")
            else:
                manque(f"dépôt de scénarios {depot_sc} doit être privé", f"https://github.com/{depot_sc}/settings")
        except Introuvable:
            manque(f"dépôt de scénarios {depot_sc} introuvable", "https://github.com/new")
    else:
        ok("scénarios cachés désactivés par factory.toml")

    runs = api(gh, f"repos/{depot}/actions/workflows/garde-chemins.yml/runs?per_page=1").get("workflow_runs", [])
    lien_policy = f"{reglages}/actions"
    if not runs:
        manque("garde-chemins n'a jamais tourné : ouvrir une PR de contrôle", lien_policy)
    elif runs[0].get("conclusion") == "startup_failure":
        manque("garde-chemins en startup_failure : policy Actions pull_request_target absente ?", lien_policy)
    else:
        ok(f"garde-chemins démarre (dernier run : {runs[0].get('conclusion')})")

    if clone is not None:
        code, lignes = usine_config.controle_lock(str(clone))
        if code == 0:
            ok(f"{usine_config.FICHIER_LOCK} : noyau intact")
        elif code == 1:
            manques.append("noyau modifié")
            for l in lignes:
                sortie(f"MANQUE : {l}")
        else:
            raise Impossible("; ".join(lignes) or f"{usine_config.FICHIER_LOCK} illisible")
    return manques


def main(argv):
    if len(argv) > 1 or (argv and argv[0].startswith("-")):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    gh = shutil.which("gh")
    if gh is None:
        print("contrôle impossible : gh est introuvable (https://cli.github.com)", file=sys.stderr)
        return 2
    if lancer([gh, "auth", "status"]).returncode != 0:
        print("contrôle impossible : gh n'est pas connecté (gh auth login)", file=sys.stderr)
        return 2
    clone = None
    if argv:
        depot = argv[0]
        if not usine_config.DEPOT.fullmatch(depot):
            print(f"contrôle impossible : dépôt invalide {depot} (propriétaire/dépôt)", file=sys.stderr)
            return 2
    else:
        git = shutil.which("git")
        r = lancer([git, "remote", "get-url", "origin"]) if git else None
        m = ORIGINE.search(r.stdout.strip()) if r is not None and r.returncode == 0 else None
        if m is None:
            print("contrôle impossible : pas de remote origin GitHub ici ; donner propriétaire/dépôt",
                  file=sys.stderr)
            return 2
        depot = m.group(1)
        clone = lancer([git, "rev-parse", "--show-toplevel"]).stdout.strip()
    try:
        manques = auditer(depot, gh, clone, sortie=lambda l: print(l, flush=True))
    except Impossible as e:
        print(f"contrôle impossible : {e}", file=sys.stderr)
        return 2
    if manques:
        print(f"{len(manques)} manque(s) : {depot} n'est pas encore une usine complète")
        return 1
    print(f"tout est en place : {depot}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    sys.exit(main(sys.argv[1:]))
