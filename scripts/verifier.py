"""Vérifie le noyau (factory.lock) et le périmètre des commits depuis le dernier commit de tests, puis lance pytest.

Usage : python scripts/verifier.py [<commit_tests>] [--sans-reseau] [--rapide] [--pr BASE] [--hook]
Sans argument, la référence est le dernier commit dont le message commence par « tests: ».
--pr BASE : contrôle d'une pull request (commits de BASE..HEAD) avant le contrôle habituel : ni fusion,
des commits « tests: » puis des commits « feat: », aucun chemin de [chemins].interdits_pr.
--hook : mode du hook git commit-msg. Même contrôle de périmètre, puis pytest sur les seuls tests de la version
(tests/**/test_*.py ajoutés ou modifiés par la série de commits « tests: » qui se termine à la référence) et le noyau,
sans les tests « reseau » ni « lent » ; la suite complète tourne en CI. Affiche la durée totale.
Paramètres : listes de chemins et noyau de tests lus dans factory.toml (scripts/usine_config.py) ; avec --pr, le
factory.toml de BASE (une PR ne choisit pas ses propres règles). Le noyau commité est comparé à factory.lock.
Opère sur le dépôt git du dossier courant.
Codes : 0 pytest vert ; 1 noyau modifié, périmètre violé ou pytest rouge ;
2 usage / dépôt invalide / référence invalide ou introuvable / factory.toml ou factory.lock absent ou invalide.
"""
import argparse
import importlib.util
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usine_config  # noqa: E402
from usine_config import ConfigInvalide, dans  # noqa: E402

PREFIXE_REFERENCE = "tests:"
SORTIE = "resultat-tests.txt"


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def erreur(msg):
    print(f"erreur : {msg}", file=sys.stderr)
    return 2


def noms(proc):
    return [n for n in proc.stdout.split("\0") if n]


def dernier_commit_tests(root):
    log = git("log", "--format=%H%x09%s", cwd=root)
    if log.returncode != 0:
        return None
    for ligne in log.stdout.splitlines():
        h, _, sujet = ligne.partition("\t")
        if sujet.startswith(PREFIXE_REFERENCE):
            return h
    return None


FICHIER_TEST = re.compile(r"tests/(?:[^/]+/)*test_[^/]*\.py")


def fichiers_tests(root):
    """Les fichiers test_*.py présents sous tests/ (sous-dossiers compris), chemins relatifs avec « / »."""
    base = Path(root)
    return sorted(f.relative_to(base).as_posix() for f in (base / "tests").rglob("test_*.py") if f.is_file())


def serie_tests(root, ref):
    """Fichiers de tests (tests/**/test_*.py) ajoutés ou modifiés par les commits « tests: » consécutifs qui finissent à `ref`.

    On remonte depuis la référence tant que le sujet commence par « tests: » ; la série peut atteindre le premier
    commit. Un fichier supprimé depuis (absent du dépôt de travail) est ignoré. None si l'historique est illisible.
    """
    log = git("log", "--format=%H%x09%s", ref, cwd=root)
    if log.returncode != 0:
        return None
    trouves = set()
    for ligne in log.stdout.splitlines():
        h, _, sujet = ligne.partition("\t")
        if not sujet.startswith(PREFIXE_REFERENCE):
            break
        t = git("diff-tree", "-r", "--root", "-m", "--no-commit-id", "--name-only", "-z", h, cwd=root)
        if t.returncode != 0:
            return None
        trouves.update(f for f in noms(t) if FICHIER_TEST.fullmatch(f))
    return sorted(f for f in trouves if (Path(root) / f).is_file())


def duree(secondes):
    s = int(round(secondes))
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def controle_pr(root, base, config):
    """Règles d'une PR sur BASE..HEAD. 0 : règles respectées ; 1 : violation ; 2 : base introuvable."""
    ok = git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}", cwd=root)
    if ok.returncode != 0:
        return erreur(f"commit de base introuvable : {base}")
    log = git("log", "--reverse", "--format=%H%x09%P%x09%s", f"{ok.stdout.strip()}..HEAD", cwd=root)
    if log.returncode != 0:
        return erreur("lecture de l'historique impossible : " + log.stderr.strip())
    commits = [tuple(l.split("\t", 2)) for l in log.stdout.splitlines()]
    if not commits:
        print(f"aucun commit dans la PR depuis {base[:7]}", file=sys.stderr)
        return 1
    violations = False
    for h, parents, s in commits:
        if len(parents.split()) > 1:
            print(f"commit de fusion interdit dans la PR : {h[:7]} « {s} »", file=sys.stderr)
            violations = True
    types = "".join("t" if s.startswith(PREFIXE_REFERENCE) else "f" if s.startswith("feat:") else "?"
                    for _, _, s in commits)
    if not re.fullmatch(r"t+f+", types):
        print("ordre invalide : la PR doit contenir des commits « tests: » puis des commits « feat: » "
              f"(tests: puis feat:), vu : {' '.join(s.split(':')[0] + ':' for _, _, s in commits)}", file=sys.stderr)
        violations = True
    interdits = set()
    for h, _, s in commits:
        t = git("diff-tree", "-r", "--root", "-m", "--no-commit-id", "--name-only", "-z", h, cwd=root)
        if t.returncode != 0:
            return erreur("lecture du commit impossible : " + t.stderr.strip())
        fautifs = [f for f in noms(t) if dans(f, config["interdits_pr"])]
        if fautifs:
            print(f"commit {h[:7]} « {s} » touche des chemins interdits à une PR {config['interdits_pr']} : "
                  f"{', '.join(sorted(set(fautifs)))}", file=sys.stderr)
            interdits.update(fautifs)
    if interdits:
        print("\n".join(sorted(interdits)))
        violations = True
    return 1 if violations else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="verifier.py", description=__doc__.splitlines()[0])
    ap.add_argument("commit_tests", nargs="?",
                    help="commit où les tests ont été figés (défaut : dernier commit « tests: »)")
    ap.add_argument("--sans-reseau", action="store_true", help='exclut les tests marqués « reseau » (-m "not reseau")')
    ap.add_argument("--rapide", action="store_true", help='exclut les tests marqués « lent » (dépôts git, hook) ; se combine avec --sans-reseau')
    ap.add_argument("--pr", metavar="BASE", help="contrôle d'une pull request : commits de BASE..HEAD "
                    "(« tests: » puis « feat: », sans fusion, sans chemin interdit en PR), puis contrôle habituel ; "
                    "factory.toml lu dans BASE")
    ap.add_argument("--hook", action="store_true", help="mode du hook git : implique --sans-reseau --rapide, "
                    "ne lance que les tests de la version et le noyau, affiche la durée totale")
    args = ap.parse_args(argv)
    debut = time.monotonic()
    if args.hook and args.pr is not None:
        return erreur("--hook ne se combine pas avec --pr")
    if args.hook:
        args.sans_reseau = args.rapide = True
    if args.pr is not None and args.commit_tests is not None:
        return erreur("--pr ne se combine pas avec un commit de référence : la référence est le dernier « tests: » de la PR")

    try:
        top = git("rev-parse", "--show-toplevel", cwd=".")
    except FileNotFoundError:
        return erreur("git est introuvable")
    if top.returncode != 0:
        return erreur("le dossier courant n'est pas un dépôt git")
    root = top.stdout.strip()

    # --- configuration : celle de la base pour une PR, celle du dépôt sinon
    if args.pr is not None:
        base = git("rev-parse", "--verify", "--quiet", f"{args.pr}^{{commit}}", cwd=root)
        if base.returncode != 0:
            return erreur(f"commit de base introuvable : {args.pr}")
        brut = subprocess.run(["git", "show", f"{base.stdout.strip()}:{usine_config.FICHIER_CONFIG}"], cwd=root,
                              capture_output=True)
        try:
            if brut.returncode != 0:
                raise ConfigInvalide(f"{usine_config.FICHIER_CONFIG} absent de la base {args.pr[:7]}")
            config = usine_config.analyser(brut.stdout)
        except ConfigInvalide as e:
            return erreur(str(e))
    else:
        try:
            config = usine_config.charger(Path(root) / usine_config.FICHIER_CONFIG)
        except ConfigInvalide as e:
            return erreur(str(e))

    # --- noyau figé : contenu commité comparé à factory.lock
    code_lock, lignes_lock = usine_config.controle_lock(root)
    for ligne in lignes_lock:
        print(ligne, file=sys.stderr)
    if code_lock == 2:
        return 2

    # --- règles propres à une PR (avant tout le reste : pytest ne tourne pas si elles échouent)
    if args.pr is not None:
        code = controle_pr(root, args.pr, config)
        if code != 0:
            return code
        if code_lock:
            return 1

    # --- référence
    if args.commit_tests is None:
        commit = dernier_commit_tests(root)
        if commit is None:
            return erreur(f"aucun commit « {PREFIXE_REFERENCE} » dans ce dépôt : pas de référence possible")
    else:
        ok = git("rev-parse", "--verify", "--quiet", f"{args.commit_tests}^{{commit}}", cwd=root)
        if ok.returncode != 0:
            return erreur(f"commit introuvable : {args.commit_tests}")
        commit = ok.stdout.strip()
    sujet = git("log", "-1", "--format=%s", commit, cwd=root).stdout.strip()
    if not sujet.startswith(PREFIXE_REFERENCE):
        return erreur(f"la référence {commit[:7]} (« {sujet} ») n'est pas un commit « {PREFIXE_REFERENCE} » : "
                      "la référence doit être le dernier commit de tests de la version, pas un commit d'implémentation")
    print(f"référence : {commit[:7]} « {sujet} »", file=sys.stderr)

    # --- commits après la référence
    log = git("log", "--format=%H%x09%s", f"{commit}..HEAD", cwd=root)
    if log.returncode != 0:
        return erreur("lecture de l'historique impossible : " + log.stderr.strip())
    apres = [tuple(l.split("\t", 1)) for l in log.stdout.splitlines()]
    for h, s in apres:
        if s.startswith(PREFIXE_REFERENCE):
            return erreur(f"la référence n'est pas le dernier commit tests: ({h[:7]} « {s} » est postérieur)")

    hors = set()
    for h, s in apres:
        t = git("diff-tree", "-r", "--root", "-m", "--no-commit-id", "--name-only", "-z", h, cwd=root)
        if t.returncode != 0:
            return erreur("lecture du commit impossible : " + t.stderr.strip())
        fautifs = [f for f in noms(t) if not usine_config.autorise_hors_tests(f, config)]
        if fautifs:
            print(f"commit {h[:7]} « {s} » touche des fichiers hors {config['autorises']} : "
                  f"{', '.join(sorted(set(fautifs)))}", file=sys.stderr)
            hors.update(fautifs)

    # --- modifications non commitées (indexées ou non) et fichiers non suivis protégés
    diff = git("diff", "--name-only", "-z", "HEAD", cwd=root)
    new = git("ls-files", "--others", "--exclude-standard", "-z", cwd=root)
    if diff.returncode != 0 or new.returncode != 0:
        return erreur("lecture du dépôt impossible : " + (diff.stderr + new.stderr).strip())
    fautifs = [f for f in noms(diff) if not usine_config.autorise_hors_tests(f, config)]
    fautifs += [f for f in noms(new) if dans(f, config["proteges"])]
    if fautifs:
        print(f"modifications non commitées hors {config['autorises']} : {', '.join(sorted(set(fautifs)))}",
              file=sys.stderr)
        hors.update(fautifs)

    if hors:
        print(f"Périmètre violé depuis {commit[:7]} (chemins autorisés : {config['autorises']}) :", file=sys.stderr)
        print("\n".join(sorted(hors)))
        return 1
    if code_lock:
        return 1

    # --- pytest, sans variables GIT_* : dans un hook, git exporte GIT_INDEX_FILE, que les
    # dépôts temporaires des tests ne doivent pas hériter (ils toucheraient l'index réel).
    cmd = [sys.executable, "-m", "pytest", "-v"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    if args.hook:
        # Peu de tests : pas de xdist (démarrer des workers coûte plus qu'il ne rapporte, surtout sous Windows).
        serie = serie_tests(root, commit)
        if serie is None:
            return erreur("lecture de l'historique impossible")
        tous = fichiers_tests(root)
        noyau = [n for n in config["noyau_tests"] if n in tous]
        choisis = sorted(set(serie) | set(noyau))
        if not serie:
            print("aucun fichier de tests de la version : noyau seul", file=sys.stderr)
        if choisis:
            print("fichiers lancés : " + ", ".join(choisis), file=sys.stderr)
            print(f"{len(choisis)} fichiers de tests sur {len(tous)} ; la suite complète tourne en CI", file=sys.stderr)
            cmd += choisis
        else:
            print("ni test de la version ni noyau : tout tests/ est lancé", file=sys.stderr)
            cmd.append("tests")
    # En parallèle, sauf si on tourne déjà dans un worker xdist (pas de workers imbriqués) ou sans xdist.
    elif "PYTEST_XDIST_WORKER" not in env and importlib.util.find_spec("xdist") is not None:
        cmd += ["-n", "auto"]
    exclus = (["not reseau"] if args.sans_reseau else []) + (["not lent"] if args.rapide else [])
    if exclus:
        cmd += ["-m", " and ".join(exclus)]
    # Sortie affichée en direct ET écrite telle quelle (mêmes octets) dans SORTIE.
    sys.stdout.flush()
    proc = subprocess.Popen(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    fd = proc.stdout.fileno()
    with open(Path(root) / SORTIE, "wb") as fichier:
        while True:
            bloc = os.read(fd, 65536)
            if not bloc:
                break
            fichier.write(bloc)
            sys.stdout.buffer.write(bloc)
            sys.stdout.buffer.flush()
    proc.stdout.close()
    code = 0 if proc.wait() == 0 else 1
    if args.hook:
        print(f"durée totale du hook : {duree(time.monotonic() - debut)}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
