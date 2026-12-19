"""Critère Kit 1.0 FD2 : scénarios cachés génériques (scripts/scenarios.py).

Un scénario = scenarios/<nom>/entree/ + attendu.json ({"code_sortie": 0|1|2, "sortie": <JSON>}) ; la commande vient
de [scenarios].commande de factory.toml ; seul « <nom> OK / ÉCHEC » est affiché. Le faux dépôt
tests/usine/fixtures/scenarios/ ne contient que des scénarios inventés pour le produit témoin. Aucun réseau.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from aides import CONFIG_TEST, ROOT, faux_outil

pytestmark = pytest.mark.scenarios

SCENARIOS = ROOT / "scripts" / "scenarios.py"
FAUX_DEPOT = ROOT / "tests" / "usine" / "fixtures" / "scenarios"
ACTIF = CONFIG_TEST.replace(
    'actif = false\nraison = "dépôt de test"',
    'actif = true\ndepot = "o/produit-scenarios-caches"\ncommande = ["python", "-m", "exemple", "{entree}", "--json"]')
LIGNE = re.compile(r"^\S+ (OK|ÉCHEC)$")


def lancer(cwd, *args, config=ACTIF, env_sup=None):
    (Path(cwd) / "factory.toml").write_bytes(config.encode("utf-8"))
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("SCENARIOS_TOKEN", None)
    env.update(env_sup or {})
    p = subprocess.run([sys.executable, str(SCENARIOS), *args], cwd=str(cwd), capture_output=True, env=env)
    return p.returncode, p.stdout.decode("utf-8").replace("\r\n", "\n"), p.stderr.decode("utf-8").replace("\r\n", "\n")


def copie(tmp_path):
    depot = tmp_path / "sc"
    shutil.copytree(FAUX_DEPOT, depot)
    return depot


def attendu(depot, nom):
    return depot / "scenarios" / nom / "attendu.json"


def reecrire(depot, nom, transformer):
    f = attendu(depot, nom)
    data = json.loads(f.read_bytes().decode("utf-8"))
    f.write_bytes(json.dumps(transformer(data), ensure_ascii=False).encode("utf-8"))


# ---------- nominal ----------

def test_fd2_tous_ok_code_0(tmp_path):
    code, out, err = lancer(tmp_path, str(FAUX_DEPOT))
    assert code == 0, (out, err)
    assert set(out.splitlines()) == {"tous-reconnus OK", "inconnu OK"}


def test_fd2_commande_prise_dans_config(tmp_path):
    """Une autre commande (script de test) remplace le produit : {entree} = chemin absolu du dossier entree/."""
    script = tmp_path / "faux_produit.py"
    script.write_bytes(b"import json, sys\nfrom pathlib import Path\n"
                       b"e = Path(sys.argv[1])\nassert e.is_absolute() and e.name == 'entree'\n"
                       b"print(json.dumps({'n': len([p for p in e.rglob('*') if p.is_file()])}))\n")
    depot = copie(tmp_path)
    reecrire(depot, "tous-reconnus", lambda d: {"code_sortie": 0, "sortie": {"n": 2}})
    reecrire(depot, "inconnu", lambda d: {"code_sortie": 0, "sortie": {"n": 2}})
    config = ACTIF.replace('commande = ["python", "-m", "exemple", "{entree}", "--json"]',
                           f'commande = ["python", "{script.as_posix()}", "{{entree}}"]')
    code, out, err = lancer(tmp_path, str(depot), config=config)
    assert code == 0, (out, err)
    assert set(out.splitlines()) == {"tous-reconnus OK", "inconnu OK"}


# ---------- négatif : ÉCHEC, rien du contenu affiché ----------

def verifier_echec(tmp_path, depot, nom):
    code, out, err = lancer(tmp_path, str(depot))
    assert code == 1, (out, err)
    assert f"{nom} ÉCHEC" in out.splitlines()
    assert all(LIGNE.match(l) for l in out.splitlines()), out
    for secret in ("donnees.csv", "notes.md", "image.xyz", "config.json", "Markdown", "CSV"):
        assert secret not in out and secret not in err
    return out


def test_fd2_sortie_differente_echec_code_1(tmp_path):
    depot = copie(tmp_path)
    reecrire(depot, "tous-reconnus", lambda d: {**d, "sortie": {**d["sortie"], "fichiers": d["sortie"]["fichiers"][:1]}})
    out = verifier_echec(tmp_path, depot, "tous-reconnus")
    assert "inconnu OK" in out.splitlines()


def test_fd2_code_different_echec_code_1(tmp_path):
    depot = copie(tmp_path)
    reecrire(depot, "inconnu", lambda d: {**d, "code_sortie": 0})
    verifier_echec(tmp_path, depot, "inconnu")


def test_fd2_ordre_des_listes_compte(tmp_path):
    depot = copie(tmp_path)
    reecrire(depot, "tous-reconnus",
             lambda d: {**d, "sortie": {**d["sortie"], "fichiers": list(reversed(d["sortie"]["fichiers"]))}})
    verifier_echec(tmp_path, depot, "tous-reconnus")


def test_fd2_types_json_distingues(tmp_path):
    depot = copie(tmp_path)
    reecrire(depot, "tous-reconnus", lambda d: {**d, "sortie": {**d["sortie"], "code_sortie": 0.0}})
    verifier_echec(tmp_path, depot, "tous-reconnus")


def test_fd2_ordre_des_cles_indifferent(tmp_path):
    depot = copie(tmp_path)
    reecrire(depot, "tous-reconnus", lambda d: {"sortie": {"fichiers": d["sortie"]["fichiers"], "code_sortie": 0},
                                                "code_sortie": 0})
    code, out, err = lancer(tmp_path, str(depot))
    assert code == 0, (out, err)


def test_fd2_sortie_non_json_echec(tmp_path):
    script = tmp_path / "bavard.py"
    script.write_bytes(b"print('pas du json')\n")
    config = ACTIF.replace('commande = ["python", "-m", "exemple", "{entree}", "--json"]',
                           f'commande = ["python", "{script.as_posix()}", "{{entree}}"]')
    code, out, err = lancer(tmp_path, str(FAUX_DEPOT), config=config)
    assert code == 1, (out, err)
    assert set(out.splitlines()) == {"tous-reconnus ÉCHEC", "inconnu ÉCHEC"}
    assert "pas du json" not in out + err


# ---------- échec : code 2 ----------

@pytest.mark.parametrize("contenu", [
    b"pas du json", b"\xff\xfe", b"[]", b'{"code_sortie": 0}', b'{"sortie": {}}',
    b'{"code_sortie": 0, "sortie": {}, "trouvailles": []}', b'{"code_sortie": 3, "sortie": {}}',
    b'{"code_sortie": true, "sortie": {}}', b'{"code_sortie": "0", "sortie": {}}',
])
def test_fd2_attendu_invalide_code_2(tmp_path, contenu):
    depot = copie(tmp_path)
    attendu(depot, "inconnu").write_bytes(contenu)
    code, out, err = lancer(tmp_path, str(depot))
    assert code == 2, (out, err)
    assert "inconnu : attendu.json invalide" in err
    assert "tous-reconnus OK" in out.splitlines()  # les autres scénarios tournent quand même


def test_fd2_attendu_manquant_code_2(tmp_path):
    depot = copie(tmp_path)
    attendu(depot, "inconnu").unlink()
    code, out, err = lancer(tmp_path, str(depot))
    assert code == 2 and "inconnu : attendu.json manquant" in err, (out, err)


def test_fd2_entree_absente_code_2(tmp_path):
    depot = copie(tmp_path)
    shutil.rmtree(depot / "scenarios" / "inconnu" / "entree")
    code, out, err = lancer(tmp_path, str(depot))
    assert code == 2 and "inconnu : entree/ manquant" in err, (out, err)


def test_fd2_le_2_prime_sur_le_1(tmp_path):
    depot = copie(tmp_path)
    reecrire(depot, "tous-reconnus", lambda d: {**d, "code_sortie": 1})
    attendu(depot, "inconnu").write_bytes(b"{}")
    code, out, err = lancer(tmp_path, str(depot))
    assert code == 2, (out, err)
    assert "tous-reconnus ÉCHEC" in out.splitlines()


def test_fd2_aucun_scenario_code_2(tmp_path):
    vide = tmp_path / "vide"
    (vide / "scenarios").mkdir(parents=True)
    code, out, err = lancer(tmp_path, str(vide))
    assert code == 2 and "aucun scénario" in err


def test_fd2_depot_absent_code_2(tmp_path):
    code, out, err = lancer(tmp_path, str(tmp_path / "absent"))
    assert code == 2 and "inaccessible" in err


def test_fd2_commande_introuvable_code_2(tmp_path):
    config = ACTIF.replace('commande = ["python", "-m", "exemple", "{entree}", "--json"]',
                           'commande = ["commande-qui-n-existe-pas-42", "{entree}"]')
    code, out, err = lancer(tmp_path, str(FAUX_DEPOT), config=config)
    assert code == 2 and "commande introuvable" in err, (out, err)


# ---------- désactivation, état, installation ----------

def test_fd2_desactive_rien_n_est_execute(tmp_path):
    code, out, err = lancer(tmp_path, str(tmp_path / "absent"), config=CONFIG_TEST)
    assert code == 0, (out, err)
    assert out == "scénarios désactivés par factory.toml : dépôt de test\n"


def test_fd2_etat(tmp_path):
    assert lancer(tmp_path, "--etat")[:2] == (0, "oui\n")
    assert lancer(tmp_path, "--etat", config=CONFIG_TEST)[:2] == (0, "non\n")


# L'installation des scénarios passe par bash : le job scenarios-caches tourne sous Ubuntu seulement. Sous Windows,
# « bash » désigne celui de WSL, absent du runner : ces deux tests n'y ont pas de sens.
SOUS_LINUX = pytest.mark.skipif(os.name == "nt", reason="installation des scénarios par bash : job Ubuntu seulement")


@SOUS_LINUX
def test_fd2_installer_lance_la_commande_de_la_config(tmp_path):
    config = ACTIF.replace('commande = ["python"', 'installation = "touch installe.txt"\ncommande = ["python"')
    code, out, err = lancer(tmp_path, "--installer", config=config)
    assert code == 0, (out, err)
    assert (tmp_path / "installe.txt").exists()
    autre = tmp_path / "autre"
    autre.mkdir()
    assert lancer(autre, "--installer")[0] == 0  # sans installation : rien à faire, code 0


@SOUS_LINUX
def test_fd2_installer_en_echec_code_2(tmp_path):
    config = ACTIF.replace('commande = ["python"', 'installation = "exit 3"\ncommande = ["python"')
    assert lancer(tmp_path, "--installer", config=config)[0] == 2


# ---------- clonage : secret par l'environnement seulement ----------

FAUX_GIT = r'''
import json
import os
import sys
with open(os.environ["FAUX_GIT_JOURNAL"], "w", encoding="utf-8") as f:
    json.dump({"argv": sys.argv[1:], "env": {k: v for k, v in os.environ.items() if k.startswith("GIT_")}}, f)
sys.exit(int(os.environ.get("FAUX_GIT_CODE", "0")))
'''


def cloner(tmp_path, jeton="jeton-secret-42", code_git="0", config=ACTIF):
    binaires = tmp_path / "bin"
    faux_outil(binaires, "git", FAUX_GIT)
    journal = tmp_path / "git.json"
    env = {"PATH": os.pathsep.join([str(binaires), os.environ.get("PATH", "")]),
           "FAUX_GIT_JOURNAL": str(journal), "FAUX_GIT_CODE": code_git}
    if jeton is not None:
        env["SCENARIOS_TOKEN"] = jeton
    resultat = lancer(tmp_path, "--cloner", str(tmp_path / "dest"), config=config, env_sup=env)
    appel = json.loads(journal.read_text(encoding="utf-8")) if journal.exists() else None
    return resultat, appel


@pytest.mark.skipif(os.name == "nt", reason="faux git en script shell")
def test_fd2_jeton_jamais_en_ligne_de_commande(tmp_path):
    (code, out, err), appel = cloner(tmp_path)
    assert code == 0, (out, err)
    assert "https://github.com/o/produit-scenarios-caches.git" in appel["argv"]  # dépôt de [scenarios].depot
    assert not any("jeton-secret-42" in a for a in appel["argv"])
    assert appel["env"]["GIT_CONFIG_KEY_0"] == "http.extraHeader"
    assert appel["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert "jeton-secret-42" not in out + err


def test_fd2_cloner_sans_secret_code_2(tmp_path):
    (code, out, err), appel = cloner(tmp_path, jeton=None)
    assert code == 2 and "SCENARIOS_TOKEN absent" in err
    assert appel is None


@pytest.mark.skipif(os.name == "nt", reason="faux git en script shell")
def test_fd2_clonage_en_echec_code_2_sans_sortie_de_git(tmp_path):
    (code, out, err), _ = cloner(tmp_path, code_git="128")
    assert code == 2 and "inaccessible" in err


def test_fd2_cloner_desactive_sans_git(tmp_path):
    (code, out, err), appel = cloner(tmp_path, config=CONFIG_TEST)
    assert code == 0 and appel is None
    assert "désactivés" in out


# ---------- workflow ----------

def test_fd2_workflow_etapes_conditionnees_par_l_etat():
    t = (ROOT / ".github" / "workflows" / "scenarios.yml").read_bytes().decode("utf-8")
    assert "python scripts/scenarios.py --etat" in t
    for morceau in ("--cloner", "--installer", 'scripts/scenarios.py "$RUNNER_TEMP/sc"'):
        etape = next(e for e in re.split(r"\n(?=      - )", t) if morceau in e)
        assert "if: steps.config.outputs.actif == 'oui'" in etape, morceau
    assert "scenarios-caches:" in t  # nom du check requis inchangé
    assert "github.com/" not in t  # le dépôt vient de factory.toml
