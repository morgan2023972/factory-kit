"""Faux `gh` à états pour les tests FB (aucun réseau) : simule la petite partie de GitHub qu'utilisent
scripts/amorcer.py et scripts/audit_usine.py.

État : fichier JSON désigné par FAUX_GH_ETAT. Journal : une ligne JSON par appel dans FAUX_GH_JOURNAL
({"argv": [...], "entree": "<stdin brut décodé en UTF-8>", "entree_hex": "<octets en hexadécimal>"}).
Dépôts git : un dépôt nu par dépôt créé, sous FAUX_GH_GIT/<propriétaire>/<nom>.git (créé à POST user/repos).

Clés de l'état :
  connecte (bool), login (str), depots {"p/n": {...réglages, "labels": [...], "protection": {...}|null,
  "secrets": [...], "runs": {"garde-chemins.yml": [{"conclusion": ...}]}}},
  echecs [["METHODE", "chemin"], ...] : appels forcés en erreur HTTP 500,
  echec_ecriture (int) : l'écriture de ce rang (0 = première, compteur « ecritures ») échoue en HTTP 500,
  interdits [["METHODE", "chemin"], ...] : appels forcés en erreur HTTP 403.
Commandes : `gh --version`, `gh auth status`, `gh api [-X M] [-H en-tête] [--input -] <chemin>`.
"""
import json
import os
import subprocess
import sys
from pathlib import Path


def charger():
    return json.loads(Path(os.environ["FAUX_GH_ETAT"]).read_text(encoding="utf-8"))


def sauver(etat):
    Path(os.environ["FAUX_GH_ETAT"]).write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")


def journal(argv, brut):
    ligne = {"argv": argv, "entree": brut.decode("utf-8", errors="replace"), "entree_hex": brut.hex()}
    with open(os.environ["FAUX_GH_JOURNAL"], "a", encoding="utf-8") as f:
        f.write(json.dumps(ligne, ensure_ascii=False) + "\n")


def sortir(code, donnees=None, erreur=None):
    if donnees is not None:
        sys.stdout.buffer.write(json.dumps(donnees, ensure_ascii=False).encode("utf-8"))
    if erreur is not None:
        sys.stderr.buffer.write(erreur.encode("utf-8"))
    sys.exit(code)


def http(code, message):
    sortir(1, {"message": message, "status": str(code)}, f"gh: {message} (HTTP {code})\n")


def depot_nu(cle):
    return Path(os.environ["FAUX_GH_GIT"]) / f"{cle}.git"


def git_nu(cle, *args):
    return subprocess.run(["git", "--git-dir", str(depot_nu(cle)), *args], capture_output=True)


def depot_vide(cle):
    return git_nu(cle, "rev-parse", "--verify", "-q", "refs/heads/main").returncode != 0


def protection_lue(p):
    """Forme d'une réponse GET .../protection construite depuis le corps du PUT, comme l'API réelle."""
    lue = {"url": "faux://protection", "enforce_admins": {"enabled": bool(p.get("enforce_admins"))},
           "required_linear_history": {"enabled": bool(p.get("required_linear_history"))}}
    rsc = p.get("required_status_checks")
    if rsc:
        contexts = list(rsc.get("contexts") or [c["context"] for c in rsc.get("checks", [])])
        lue["required_status_checks"] = {"strict": bool(rsc.get("strict")), "contexts": contexts,
                                         "checks": [{"context": c, "app_id": None} for c in contexts]}
    if p.get("required_pull_request_reviews"):
        lue["required_pull_request_reviews"] = p["required_pull_request_reviews"]
    return lue


def api(argv, brut):
    methode, en_tetes, chemin = "GET", [], None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-X", "--method"):
            methode = argv[i + 1].upper()
            i += 2
        elif a in ("-H", "--header"):
            en_tetes.append(argv[i + 1])
            i += 2
        elif a == "--input":
            i += 2
        elif a.startswith("-"):
            sortir(1, erreur=f"faux gh : option non simulée {a}\n")
        else:
            chemin = a
            i += 1
    corps = json.loads(brut.decode("utf-8")) if brut.strip() else {}
    etat = charger()
    if [methode, chemin] in etat.get("interdits", []):
        http(403, "Resource not accessible by integration")
    if [methode, chemin] in etat.get("echecs", []):
        http(500, "Server Error")
    if methode != "GET":
        rang = etat.get("ecritures", 0)
        etat["ecritures"] = rang + 1
        sauver(etat)
        if etat.get("echec_ecriture") == rang:
            http(500, "Server Error")
    base = chemin.split("?", 1)[0]
    morceaux = base.split("/")
    depots = etat.setdefault("depots", {})

    if methode == "GET" and base == "user":
        sortir(0, {"login": etat["login"]})
    if methode == "POST" and base == "user/repos":
        cle = f"{etat['login']}/{corps['name']}"
        if cle in depots:
            sortir(1, {"message": "Repository creation failed.", "errors": [{"message": "name already exists"}]},
                   "gh: Repository creation failed. (HTTP 422)\n")
        depots[cle] = {"name": corps["name"], "full_name": cle, "private": bool(corps.get("private")),
                       "description": corps.get("description"), "allow_merge_commit": True,
                       "allow_squash_merge": True, "allow_rebase_merge": True, "allow_auto_merge": False,
                       "delete_branch_on_merge": False, "labels": [], "protection": None, "secrets": [],
                       "runs": {}}
        depot_nu(cle).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(depot_nu(cle))], check=True)
        sauver(etat)
        sortir(0, {k: v for k, v in depots[cle].items() if k not in ("labels", "protection", "secrets", "runs")})
    if morceaux[0] != "repos" or len(morceaux) < 3:
        http(404, "Not Found")
    cle = f"{morceaux[1]}/{morceaux[2]}"
    reste = morceaux[3:]
    if cle not in depots:
        http(404, "Not Found")
    d = depots[cle]
    if not reste:
        if methode == "GET":
            sortir(0, {k: v for k, v in d.items() if k not in ("labels", "protection", "secrets", "runs")})
        if methode == "PATCH":
            for k, v in corps.items():
                d[k] = v
            sauver(etat)
            sortir(0, {k: v for k, v in d.items() if k not in ("labels", "protection", "secrets", "runs")})
    if reste == ["labels"]:
        if methode == "GET":
            sortir(0, [{"name": n} for n in d["labels"]])
        if methode == "POST":
            if corps["name"] in d["labels"]:
                sortir(1, {"message": "Validation Failed", "errors": [{"code": "already_exists"}]},
                       "gh: Validation Failed (HTTP 422)\n")
            d["labels"].append(corps["name"])
            sauver(etat)
            sortir(0, {"name": corps["name"]})
    if reste == ["branches", "main", "protection"]:
        if methode == "PUT":
            d["protection"] = corps
            sauver(etat)
            sortir(0, protection_lue(corps))
        if methode == "GET":
            if d["protection"] is None:
                http(404, "Branch not protected")
            sortir(0, protection_lue(d["protection"]))
    if reste == ["actions", "secrets"] and methode == "GET":
        sortir(0, {"total_count": len(d["secrets"]), "secrets": [{"name": n} for n in d["secrets"]]})
    if len(reste) == 5 and reste[:2] == ["actions", "workflows"] and reste[3] == "runs" or (
            len(reste) == 4 and reste[:2] == ["actions", "workflows"] and reste[3] == "runs"):
        runs = d["runs"].get(reste[2], [])
        sortir(0, {"total_count": len(runs), "workflow_runs": runs[:1]})
    if reste == ["commits"] and methode == "GET":
        if depot_vide(cle):
            http(409, "Git Repository is empty.")
        sortir(0, [{"sha": git_nu(cle, "rev-parse", "main").stdout.decode().strip()}])
    if len(reste) >= 2 and reste[0] == "contents" and methode == "GET":
        if depot_vide(cle):
            http(404, "This repository is empty.")
        r = git_nu(cle, "show", f"main:{'/'.join(reste[1:])}")
        if r.returncode != 0:
            http(404, "Not Found")
        if any("raw" in h for h in en_tetes):
            sys.stdout.buffer.write(r.stdout)
            sys.exit(0)
        sortir(0, {"name": reste[-1], "path": "/".join(reste[1:])})
    http(404, "Not Found")


def main():
    argv = sys.argv[1:]
    brut = sys.stdin.buffer.read() if "--input" in argv else b""
    journal(argv, brut)
    if argv == ["--version"]:
        sortir(0, erreur="gh version 2.99.0 (faux)\n")
    if argv[:2] == ["auth", "status"]:
        if charger().get("connecte", True):
            sortir(0, erreur="github.com\n  ✓ Logged in to github.com\n")
        sortir(1, erreur="You are not logged into any GitHub hosts. To log in, run: gh auth login\n")
    if argv[:1] == ["api"]:
        api(argv[1:], brut)
    sortir(1, erreur=f"faux gh : commande non simulée {argv}\n")


if __name__ == "__main__":
    main()
