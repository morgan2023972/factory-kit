"""Amorce un nouveau produit avec le kit factory : dépôts GitHub, scénarios cachés, réglages, clone local.

Usage : python scripts/amorcer.py <nom> [--description <texte>] [--reprendre] [--modele <url ou chemin>]
                                  [--dossier <dossier parent>]
Lancé depuis un clone du kit (factory-kit). Stdlib + `git` + `gh` (connecté). Étapes, dans cet ordre :
  0. contrôles avant toute action : git et gh présents, gh connecté, nom valide, dépôts <nom> et
     <nom>-scenarios-caches libres, dossier local <dossier>/<nom> absent (avec --reprendre : déjà là acceptés)
  1. dépôt public <nom>, vide            2. dépôt privé <nom>-scenarios-caches
  3. clone du modèle (historique conservé : la référence « tests: » du vérificateur existe), remote « kit » =
     modèle, « origin » = nouveau dépôt, hook installé
  4. factory.toml : [scenarios] actif avec le dépôt de scénarios, commit « tests: amorçage <nom> », push de main
  5. dépôt de scénarios rempli avec les scénarios du témoin (tests/usine/fixtures/scenarios), push
  6. labels « factory » et « bloqué »    7. fusion : rebase seul, auto-merge, suppression des branches fusionnées
  8. protection de main : checks requis verifier, scenarios-caches, garde-chemins (strict), historique linéaire
  9. étapes manuelles restantes, avec leurs liens
Le modèle vient de --modele, sinon de [kit].modele du factory.toml du dossier courant (code 2 si absent).
Échec au milieu : ce qui est fait, l'étape en échec, ce qui reste, et la commande de reprise (--reprendre
complète sans rien dupliquer). Variable réservée aux tests : FACTORY_GIT_BASE (adresse git des dépôts créés,
défaut https://github.com).
Codes : 0 amorcé (des étapes manuelles restent) ; 2 rien fait (contrôles) ou amorçage incomplet.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usine_config  # noqa: E402

NOM = re.compile(r"[A-Za-z0-9_.-]{1,90}")
LABELS = ("factory", "bloqué")
CHECKS_REQUIS = ("verifier", "scenarios-caches", "garde-chemins")
# Commande du produit témoin pour les scénarios cachés (à adapter dans factory.toml quand le produit change).
COMMANDE_TEMOIN = ["python", "-m", "exemple", "{entree}", "--json"]
INSTALLATION_TEMOIN = "pip install ."
SCENARIOS_TEMOIN = Path("tests") / "usine" / "fixtures" / "scenarios"
ETAPES = (
    "contrôles",
    "dépôt produit",
    "dépôt de scénarios",
    "clone local et hook",
    "commit d'amorçage et push",
    "scénarios du témoin",
    "labels",
    "réglages de fusion",
    "protection de main",
)


class Echec(Exception):
    pass


class Introuvable(Exception):
    pass


def env_utf8():
    return {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


class Outils:
    def __init__(self, gh, git):
        self.gh, self.git_bin = gh, git

    def lancer(self, args, cwd=None, entree=None):
        return subprocess.run(args, cwd=cwd, input=entree, capture_output=True, encoding="utf-8",
                              errors="replace", env=env_utf8())

    def api(self, chemin, methode="GET", corps=None, brut=False):
        args = [self.gh, "api"]
        if methode != "GET":
            args += ["-X", methode]
        if brut:
            args += ["-H", "Accept: application/vnd.github.raw"]
        entree = None
        if corps is not None:
            args += ["--input", "-"]
            entree = json.dumps(corps, ensure_ascii=False)
        args.append(chemin)
        r = self.lancer(args, entree=entree)
        if r.returncode != 0:
            message = (r.stderr or r.stdout).strip()
            if "(HTTP 404)" in message:
                raise Introuvable(message)
            raise Echec(f"gh api {methode} {chemin} : {message}")
        if brut:
            return r.stdout
        return json.loads(r.stdout) if r.stdout.strip() else None

    def git(self, *args, cwd=None):
        r = self.lancer([self.git_bin, *args], cwd=cwd)
        if r.returncode != 0:
            raise Echec(f"git {' '.join(args)} : {(r.stderr or r.stdout).strip()}")
        return r.stdout


def existe(outils, depot):
    try:
        outils.api(f"repos/{depot}")
        return True
    except Introuvable:
        return False


def depot_du_kit_ou_vide(outils, depot):
    """--reprendre n'accepte un dépôt produit existant que s'il est vide ou contient factory.lock."""
    try:
        outils.api(f"repos/{depot}/contents/{usine_config.FICHIER_LOCK}")
        return True
    except Introuvable as e:
        return "empty" in str(e)
    except Echec as e:
        return "empty" in str(e)


def url_git(proprietaire, nom):
    base = os.environ.get("FACTORY_GIT_BASE", "https://github.com").rstrip("/")
    return f"{base}/{proprietaire}/{nom}.git"


def section_scenarios(depot):
    commande = ", ".join(json.dumps(m, ensure_ascii=False) for m in COMMANDE_TEMOIN)
    return ("[scenarios]\n"
            "actif = true\n"
            f'depot = "{depot}"\n'
            f"commande = [{commande}]\n"
            f'installation = "{INSTALLATION_TEMOIN}"\n')


def remplacer_section_scenarios(texte, depot):
    lignes = texte.splitlines(keepends=True)
    debut = next((i for i, l in enumerate(lignes) if l.strip() == "[scenarios]"), None)
    if debut is None:
        raise Echec("factory.toml du modèle sans section [scenarios]")
    fin = next((i for i in range(debut + 1, len(lignes)) if lignes[i].lstrip().startswith("[")), len(lignes))
    while fin > debut + 1 and not lignes[fin - 1].strip():
        fin -= 1
    return "".join(lignes[:debut]) + section_scenarios(depot) + "".join(lignes[fin:])


def etapes_manuelles(proprietaire, nom):
    depot = f"{proprietaire}/{nom}"
    return [
        "Étapes manuelles restantes :",
        f"  1. Secret SCENARIOS_TOKEN : jeton à accès fin, lecture seule (Contents: read) sur {nom}-scenarios-caches,",
        "     créé ici : https://github.com/settings/personal-access-tokens/new",
        f"     puis posé ici : https://github.com/{depot}/settings/secrets/actions/new",
        "     (le check scenarios-caches restera rouge sur main jusqu'au secret SCENARIOS_TOKEN : rouge attendu)",
        f"  2. Secret CLAUDE_CODE_OAUTH_TOKEN : https://github.com/{depot}/settings/secrets/actions/new",
        "  3. Policy Actions qui autorise pull_request_target pour .github/workflows/garde-chemins.yml",
        f"     (bloqué par défaut sur les dépôts publics) : https://github.com/{depot}/settings/actions",
        "  4. App Claude GitHub sur le nouveau dépôt : https://github.com/apps/claude/installations/select_target",
        f"  5. Contrôle : python scripts/audit_usine.py {depot} (dans le clone {nom}), puis une PR de contrôle",
        "     (garde-chemins doit avoir tourné au moins une fois pour que l'audit réponde 0).",
    ]


def modele_par_defaut():
    chemin = Path.cwd() / usine_config.FICHIER_CONFIG
    try:
        return usine_config.charger(str(chemin))["modele"]
    except usine_config.ConfigInvalide as e:
        raise Echec(f"modèle introuvable : {e}")


def amorcer(nom, description, reprendre, modele, parent, sortie=print):
    fait = []

    def ok(etape, deja=False):
        fait.append(etape)
        sortie(f"{'= déjà en place' if deja else '✓ fait'} : {etape}")

    # ---------- 0. contrôles, avant toute action ----------
    gh, git = shutil.which("gh"), shutil.which("git")
    if git is None:
        sortie("✗ git est introuvable : rien n'a été fait")
        return 2
    if gh is None:
        sortie("✗ gh est introuvable (https://cli.github.com) : rien n'a été fait")
        return 2
    outils = Outils(gh, git)
    if outils.lancer([gh, "auth", "status"]).returncode != 0:
        sortie("✗ gh n'est pas connecté (gh auth login) : rien n'a été fait")
        return 2
    if not NOM.fullmatch(nom) or nom.endswith(".git") or nom in (".", ".."):
        sortie(f"✗ nom de dépôt invalide : {nom} : rien n'a été fait")
        return 2
    try:
        modele = modele or modele_par_defaut()
        proprietaire = outils.api("user")["login"]
        depot, depot_sc = f"{proprietaire}/{nom}", f"{proprietaire}/{nom}-scenarios-caches"
        pris = [d for d in (depot, depot_sc) if existe(outils, d)]
        dossier = Path(parent) / nom
        if not reprendre:
            if pris:
                sortie(f"✗ nom déjà pris : {', '.join(pris)} : rien n'a été fait (reprise : --reprendre)")
                return 2
            if dossier.exists():
                sortie(f"✗ dossier local déjà présent : {dossier} : rien n'a été fait")
                return 2
        elif depot in pris and not depot_du_kit_ou_vide(outils, depot):
            sortie(f"✗ {depot} existe et n'est pas un dépôt du kit (pas de {usine_config.FICHIER_LOCK}) : "
                   "rien n'a été fait")
            return 2
    except Echec as e:
        sortie(f"✗ contrôles impossibles : {e} : rien n'a été fait")
        return 2
    ok(ETAPES[0])

    url, url_sc = url_git(proprietaire, nom), url_git(proprietaire, f"{nom}-scenarios-caches")
    etape = ETAPES[1]
    try:
        # ---------- 1. et 2. dépôts ----------
        for etape, d, nom_d, prive, desc in (
                (ETAPES[1], depot, nom, False, description),
                (ETAPES[2], depot_sc, f"{nom}-scenarios-caches", True, f"Scénarios cachés de {nom}")):
            if d in pris:
                ok(etape, deja=True)
                continue
            corps = {"name": nom_d, "private": prive, "auto_init": False}
            if desc:
                corps["description"] = desc
            outils.api("user/repos", "POST", corps)
            ok(etape)

        # ---------- 3. clone local, remotes, hook ----------
        etape = ETAPES[3]
        if dossier.exists():
            if not (dossier / ".git").exists() or outils.git("remote", "get-url", "origin", cwd=dossier).strip() != url:
                raise Echec(f"{dossier} existe mais n'est pas le clone de {depot}")
            deja = True
        else:
            dossier.parent.mkdir(parents=True, exist_ok=True)
            outils.git("clone", "-q", "--origin", "kit", "--branch", "main", modele, str(dossier))
            outils.git("remote", "add", "origin", url, cwd=dossier)
            deja = False
        r = outils.lancer([sys.executable, "scripts/installer_hook.py"], cwd=dossier)
        if r.returncode != 0:
            raise Echec(f"installation du hook : {(r.stderr or r.stdout).strip()}")
        ok(etape, deja=deja)

        # ---------- 4. factory.toml, commit d'amorçage, push ----------
        etape = ETAPES[4]
        sujet = f"tests: amorçage {nom}"
        dernier = outils.git("log", "-1", "--format=%s", cwd=dossier).strip()
        deja = dernier == sujet
        if not deja:
            config = dossier / usine_config.FICHIER_CONFIG
            texte = config.read_bytes().decode("utf-8")
            config.write_bytes(remplacer_section_scenarios(texte, depot_sc).encode("utf-8"))
            r = outils.lancer([sys.executable, "scripts/usine_config.py", "valider"], cwd=dossier)
            if r.returncode != 0:
                raise Echec(f"factory.toml amorcé invalide : {(r.stderr or r.stdout).strip()}")
            outils.git("add", usine_config.FICHIER_CONFIG, cwd=dossier)
            outils.git("commit", "-q", "-m", sujet, "-m",
                       f"Amorçage par scripts/amorcer.py : scénarios cachés dans {depot_sc}.", cwd=dossier)
        local = outils.git("rev-parse", "HEAD", cwd=dossier).strip()
        distant = outils.git("ls-remote", "origin", "refs/heads/main", cwd=dossier).split()
        if not distant or distant[0] != local:
            outils.git("push", "-q", "-u", "origin", "main", cwd=dossier)
            deja = False
        ok(etape, deja=deja)

        # ---------- 5. scénarios du témoin ----------
        etape = ETAPES[5]
        if outils.git("ls-remote", url_sc, "refs/heads/main").strip():
            ok(etape, deja=True)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                sc = Path(tmp) / "sc"
                shutil.copytree(dossier / SCENARIOS_TEMOIN, sc)
                outils.git("init", "-q", "-b", "main", cwd=sc)
                outils.git("add", ".", cwd=sc)
                outils.git("commit", "-q", "-m", f"Scénarios cachés de {nom} (témoin du kit)", cwd=sc)
                outils.git("push", "-q", url_sc, "main", cwd=sc)
            ok(etape)

        # ---------- 6. labels ----------
        etape = ETAPES[6]
        presents = {l["name"] for l in outils.api(f"repos/{depot}/labels?per_page=100")}
        manquants = [l for l in LABELS if l not in presents]
        for label in manquants:
            outils.api(f"repos/{depot}/labels", "POST", {"name": label})
        ok(etape, deja=not manquants)

        # ---------- 7. réglages de fusion ----------
        etape = ETAPES[7]
        outils.api(f"repos/{depot}", "PATCH", {
            "allow_merge_commit": False, "allow_squash_merge": False, "allow_rebase_merge": True,
            "allow_auto_merge": True, "delete_branch_on_merge": True})
        ok(etape)

        # ---------- 8. protection de main (en dernier : main a déjà reçu son premier push) ----------
        etape = ETAPES[8]
        outils.api(f"repos/{depot}/branches/main/protection", "PUT", {
            "required_status_checks": {"strict": True, "contexts": list(CHECKS_REQUIS)},
            "enforce_admins": False,
            "required_pull_request_reviews": None,
            "restrictions": None,
            "required_linear_history": True,
        })
        ok(etape)
    except (Echec, Introuvable) as e:
        sortie(f"✗ échec : {etape} : {e}")
        restent = [x for x in ETAPES if x not in fait]
        sortie("fait : " + (", ".join(fait) or "rien"))
        sortie("reste : " + ", ".join(restent))
        sortie(f"reprise : python scripts/amorcer.py {nom} --reprendre")
        return 2

    sortie(f"Produit amorcé : https://github.com/{depot} (clone local : {dossier})")
    for ligne in etapes_manuelles(proprietaire, nom):
        sortie(ligne)
    return 0


def main(argv):
    args = list(argv)
    options = {"--description": None, "--modele": None, "--dossier": "."}
    reprendre = "--reprendre" in args
    if reprendre:
        args.remove("--reprendre")
    for opt in options:
        if opt in args:
            i = args.index(opt)
            if i + 1 >= len(args):
                print(__doc__.split("\n\n")[1], file=sys.stderr)
                return 2
            options[opt] = args[i + 1]
            del args[i:i + 2]
    if len(args) != 1 or args[0].startswith("-"):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    return amorcer(args[0], options["--description"], reprendre, options["--modele"], options["--dossier"],
                   sortie=lambda l: print(l, flush=True))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    sys.exit(main(sys.argv[1:]))
