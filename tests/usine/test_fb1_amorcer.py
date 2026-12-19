"""FB1 : amorçage nominal d'un produit par scripts/amorcer.py (faux gh, dépôts git locaux, aucun réseau).

Étant donné gh connecté et un nom libre, quand on lance amorcer.py <nom>, alors : dépôt public créé avec
l'historique du modèle, dépôt privé <nom>-scenarios-caches rempli, labels, fusion par rebase seule avec
auto-merge, protection de main, clone local avec hook, et la fin de sortie liste les étapes manuelles.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aides_fb import PROPRIETAIRE, ROOT, git

pytestmark = pytest.mark.lent

DEPOT = f"{PROPRIETAIRE}/produit"
DEPOT_SC = f"{PROPRIETAIRE}/produit-scenarios-caches"


def uc():
    sys.path.insert(0, str(ROOT / "scripts"))
    import usine_config
    return usine_config


def test_fb1_code_0_et_chaque_etape_faite(github):
    code, out, err = github.amorcer("produit")
    assert code == 0, out + err
    for etape in ("contrôles", "dépôt produit", "dépôt de scénarios", "clone local et hook",
                  "commit d'amorçage et push", "scénarios du témoin", "labels", "réglages de fusion",
                  "protection de main"):
        assert f"✓ fait : {etape}" in out, etape
    assert f"https://github.com/{DEPOT}" in out


def test_fb1_depots_public_et_prive(amorce):
    depots = amorce.etat()["depots"]
    assert set(depots) == {DEPOT, DEPOT_SC}
    assert depots[DEPOT]["private"] is False
    assert depots[DEPOT_SC]["private"] is True


def test_fb1_description_transmise(github):
    code, out, err = github.amorcer("produit", "--description", "Scanner de boutique")
    assert code == 0, out + err
    assert github.etat()["depots"][DEPOT]["description"] == "Scanner de boutique"


def test_fb1_historique_du_modele_conserve_et_commit_d_amorcage(amorce):
    clone = amorce.produits / "produit"
    sujets = git("log", "--format=%s", cwd=clone).splitlines()
    assert sujets == ["tests: amorçage produit", "tests: modèle du kit"]
    assert git("rev-parse", "HEAD", cwd=clone) == git("--git-dir", str(amorce.nu("produit")), "rev-parse", "main")
    assert Path(git("remote", "get-url", "kit", cwd=clone)).resolve() == amorce.modele.resolve()
    assert git("remote", "get-url", "origin", cwd=clone) == f"{amorce.nus.as_uri()}/{DEPOT}.git"
    # le commit d'amorçage ne touche que factory.toml
    assert git("show", "--name-only", "--format=", "HEAD", cwd=clone).splitlines() == ["factory.toml"]


def test_fb1_factory_toml_amorce_valide_et_lock_intact(amorce):
    clone = amorce.produits / "produit"
    config = uc().charger(str(clone / "factory.toml"))
    assert config["scenarios"]["actif"] is True
    assert config["scenarios"]["depot"] == DEPOT_SC
    assert any("{entree}" in m for m in config["scenarios"]["commande"])
    assert config["modele"]
    assert uc().controle_lock(str(clone)) == (0, [])


def test_fb1_hook_installe(amorce):
    hook = amorce.produits / "produit" / ".git" / "hooks" / "commit-msg"
    assert hook.is_file()
    assert "installer_hook.py" in hook.read_text(encoding="utf-8")


def test_fb1_scenarios_du_temoin_pousses_et_conformes(amorce, tmp_path):
    sc = tmp_path / "sc"
    git("clone", "-q", str(amorce.nu("produit-scenarios-caches")), str(sc))
    fixture = ROOT / "tests" / "usine" / "fixtures" / "scenarios"
    for nom in ("tous-reconnus", "inconnu"):
        # contenu commité (pas le fichier extrait, en CRLF sous Windows avec core.autocrlf)
        rel = f"scenarios/{nom}/attendu.json"
        commite = subprocess.run(["git", "show", f"main:{rel}"], cwd=sc, capture_output=True, check=True).stdout
        source = subprocess.run(["git", "show", f"HEAD:tests/usine/fixtures/scenarios/{rel}"],
                                cwd=amorce.produits / "produit", capture_output=True, check=True).stdout
        assert commite == source == (fixture / rel).read_bytes().replace(b"\r\n", b"\n")
    clone = amorce.produits / "produit"
    env = {**os.environ, "PYTHONPATH": str(clone / "src"), "PYTHONUTF8": "1"}
    r = subprocess.run([sys.executable, "scripts/scenarios.py", str(sc)], cwd=clone, capture_output=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr


def test_fb1_labels_en_utf8_octet_par_octet(amorce):
    assert amorce.etat()["depots"][DEPOT]["labels"] == ["factory", "bloqué"]
    corps = [brut for m, chemin, _, brut in amorce.ecritures() if chemin == f"repos/{DEPOT}/labels"]
    assert len(corps) == 2
    assert "bloqué".encode("utf-8") in corps[1]
    assert b"\\u00e9" not in corps[1]


def test_fb1_fusion_rebase_seule_auto_merge(amorce):
    d = amorce.etat()["depots"][DEPOT]
    assert d["allow_rebase_merge"] is True
    assert d["allow_merge_commit"] is False and d["allow_squash_merge"] is False
    assert d["allow_auto_merge"] is True and d["delete_branch_on_merge"] is True


def test_fb1_protection_de_main(amorce):
    p = amorce.etat()["depots"][DEPOT]["protection"]
    assert sorted(p["required_status_checks"]["contexts"]) == ["garde-chemins", "scenarios-caches", "verifier"]
    assert p["required_status_checks"]["strict"] is True
    assert p["required_linear_history"] is True
    assert p["required_pull_request_reviews"] is None
    assert p["enforce_admins"] is False


def test_fb1_ordre_des_ecritures_protection_en_dernier(amorce):
    ecr = [(m, c, (corps or {}).get("name")) for m, c, corps, _ in amorce.ecritures()]
    assert ecr == [
        ("POST", "user/repos", "produit"),
        ("POST", "user/repos", "produit-scenarios-caches"),
        ("POST", f"repos/{DEPOT}/labels", "factory"),
        ("POST", f"repos/{DEPOT}/labels", "bloqué"),
        ("PATCH", f"repos/{DEPOT}", None),
        ("PUT", f"repos/{DEPOT}/branches/main/protection", None),
    ]


def test_fb1_depots_crees_vides_sans_auto_init(amorce):
    for m, c, corps, _ in amorce.ecritures():
        if c == "user/repos":
            assert corps["auto_init"] is False


def test_fb1_etapes_manuelles_avec_liens(amorce):
    code, out, err = amorce.amorcer("autre")
    assert code == 0, out + err
    fin = out[out.index("Étapes manuelles restantes"):]
    depot = f"{PROPRIETAIRE}/autre"
    for attendu in (
        "SCENARIOS_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "Contents: read", "autre-scenarios-caches",
        "https://github.com/settings/personal-access-tokens/new",
        f"https://github.com/{depot}/settings/secrets/actions/new",
        "pull_request_target", ".github/workflows/garde-chemins.yml", f"https://github.com/{depot}/settings/actions",
        "https://github.com/apps/claude/installations/select_target",
        "audit_usine.py", "PR de contrôle",
    ):
        assert attendu in fin, attendu


def test_fb1_rouge_scenarios_annonce_jusqu_au_secret(amorce):
    code, out, err = amorce.amorcer("autre")
    assert code == 0
    assert "scenarios-caches restera rouge sur main jusqu'au secret SCENARIOS_TOKEN" in out
    assert "rouge attendu" in out


def test_fb1_sortie_utf8_meme_sous_une_console_cp1252(github):
    env = github.env(PYTHONIOENCODING="cp1252")
    env.pop("PYTHONUTF8")
    code, out, err = github.amorcer("produit", env=env)
    assert code == 0, out + err
    assert "✓ fait : contrôles" in out and "Étapes manuelles restantes" in out


def test_fb1_hook_du_commit_d_amorcage_ne_lance_aucun_test():
    """R1 : un commit « tests: » ne passe que par hook_tests_ajouter et controle_message, jamais par verifier.py."""
    texte = (ROOT / "scripts" / "installer_hook.py").read_text(encoding="utf-8")
    branche = texte[texte.index("  tests:*)"):texte.index("esac")]
    assert "verifier.py" not in branche
    assert "exit $?" in branche
