"""Contrôle d'un commit de recette « <prefixe><Nom> » (appelé par le hook commit-msg).

Usage : python scripts/hook_tests_ajouter.py <fichier_message>
Le préfixe et le fichier de tests viennent de [recette] dans factory.toml (prefixe = "tests: ajouter ",
fichier = "tests/produit/test_element_{slug}.py", slug = nom en minuscules, sans espaces). Sans section [recette],
ou si le sujet ne commence pas par le préfixe, rien n'est contrôlé.
Le commit n'est accepté que si le fichier existe et qu'aucun test n'est vert (pytest code 1, aucun « passed »).
Sinon, la sortie brute de pytest est ajoutée à la fin du message de commit, avec les mots-clés de fermeture
GitHub neutralisés (« Closes #18 » devient « Closes ＃18 », voir controle_message.py).
factory.toml est lu dans l'index (tel qu'il sera commité) pour tout sujet « tests: ».
Codes : 0 accepté ; 1 refusé (dont factory.toml absent ou invalide).
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usine_config  # noqa: E402
from controle_message import neutraliser  # noqa: E402

PASSED = re.compile(r"\b\d+ passed\b")


def refuse(msg):
    print(f"commit refusé : {msg}", file=sys.stderr)
    return 1


def main(argv):
    fichier_msg = Path(argv[1])
    message = fichier_msg.read_text(encoding="utf-8", errors="replace")
    lignes = [l for l in message.splitlines() if l.strip() and not l.startswith("#")]
    sujet = lignes[0] if lignes else ""
    if not sujet.startswith("tests:"):
        return 0
    # factory.toml tel qu'il sera commité (index) : un commit qui répare la configuration n'est pas bloqué par
    # l'ancienne, et une configuration cassée dans le commit est refusée.
    brut = subprocess.run(["git", "cat-file", "blob", f":{usine_config.FICHIER_CONFIG}"], capture_output=True)
    try:
        if brut.returncode != 0:
            raise usine_config.ConfigInvalide(f"{usine_config.FICHIER_CONFIG} absent de l'index")
        config = usine_config.analyser(brut.stdout)
    except usine_config.ConfigInvalide as e:
        return refuse(str(e))
    recette = config["recette"]
    if recette is None or not sujet.startswith(recette["prefixe"]):
        return 0
    prefixe = recette["prefixe"]
    slug = re.sub(r"\s+", "", sujet[len(prefixe):]).lower()
    if not slug:
        return refuse(f"nom de l'élément manquant après « {prefixe.strip()} »")
    rel = recette["fichier"].replace("{slug}", slug)
    if not Path(rel).is_file():
        return refuse(f"{rel} introuvable : « {sujet} » exige ce fichier de tests")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    proc = subprocess.run([sys.executable, "-m", "pytest", rel, "-v", "-p", "no:cacheprovider"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    sortie = proc.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
    derniere = next((l for l in reversed(sortie.splitlines()) if l.strip()), "")
    vert = proc.returncode == 0 or PASSED.search(derniere) is not None
    if vert or proc.returncode != 1:
        sys.stderr.write(sortie)
        if vert:
            return refuse(f"au moins un test de {rel} est vert : les tests doivent être rouges avant l'implémentation")
        return refuse(f"{rel} ne produit pas d'échec d'assertion (pytest code {proc.returncode}) : "
                      "erreur d'import, de fixture ou aucun test collecté")
    fichier_msg.write_bytes((message.rstrip("\n") + "\n\n" + neutraliser(sortie)).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
