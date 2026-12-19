"""FB2 et FB4bis : audit en lecture seule d'un produit amorcé (scripts/audit_usine.py, faux gh).

Étant donné un dépôt amorcé et ses secrets posés (et un run de garde-chemins), quand audit_usine.py tourne, alors
code 0. Il manque un réglage, alors code 1 et le manque est nommé. Un garde-chemins en startup_failure, ou qui n'a
jamais tourné, est un manque, jamais un conforme. Contrôle impossible : code 2.
"""
import pytest

from aides_fb import PROPRIETAIRE, git

pytestmark = pytest.mark.lent

DEPOT = f"{PROPRIETAIRE}/produit"
DEPOT_SC = f"{PROPRIETAIRE}/produit-scenarios-caches"


@pytest.fixture
def complet(amorce):
    amorce.completer()
    return amorce


def depot(etat, cle=DEPOT):
    return etat["depots"][cle]


def test_fb2_tout_en_place_code_0(complet):
    code, out, err = complet.audit(DEPOT)
    assert code == 0, out + err
    assert "MANQUE" not in out
    assert f"tout est en place : {DEPOT}" in out


def test_fb2_audit_ne_fait_que_des_lectures(complet):
    complet.vider_journal()
    complet.audit(DEPOT)
    appels = complet.journal()
    assert appels
    for appel in appels:
        assert "-X" not in appel["argv"] and "--method" not in appel["argv"] and "--input" not in appel["argv"]


MANQUES = [
    ("label bloqué", lambda e: depot(e)["labels"].remove("bloqué"), "label bloqué"),
    ("label factory", lambda e: depot(e)["labels"].remove("factory"), "label factory"),
    ("squash permis", lambda e: depot(e).update(allow_squash_merge=True), "allow_squash_merge"),
    ("merge permis", lambda e: depot(e).update(allow_merge_commit=True), "allow_merge_commit"),
    ("rebase interdit", lambda e: depot(e).update(allow_rebase_merge=False), "allow_rebase_merge"),
    ("auto-merge off", lambda e: depot(e).update(allow_auto_merge=False), "allow_auto_merge"),
    ("branches gardées", lambda e: depot(e).update(delete_branch_on_merge=False), "delete_branch_on_merge"),
    ("sans protection", lambda e: depot(e).update(protection=None), "protection de main absente"),
    ("check garde retiré", lambda e: depot(e)["protection"]["required_status_checks"]["contexts"].remove(
        "garde-chemins"), "check requis garde-chemins"),
    ("check verifier retiré", lambda e: depot(e)["protection"]["required_status_checks"]["contexts"].remove(
        "verifier"), "check requis verifier"),
    ("check scénarios retiré", lambda e: depot(e)["protection"]["required_status_checks"]["contexts"].remove(
        "scenarios-caches"), "check requis scenarios-caches"),
    ("non strict", lambda e: depot(e)["protection"]["required_status_checks"].update(strict=False), "strict"),
    ("historique non linéaire", lambda e: depot(e)["protection"].update(required_linear_history=False),
     "historique linéaire"),
    ("approbation requise", lambda e: depot(e)["protection"].update(
        required_pull_request_reviews={"required_approving_review_count": 1}), "approbation requise"),
    ("secret agent", lambda e: depot(e)["secrets"].remove("CLAUDE_CODE_OAUTH_TOKEN"),
     "secret CLAUDE_CODE_OAUTH_TOKEN"),
    ("secret scénarios", lambda e: depot(e)["secrets"].remove("SCENARIOS_TOKEN"), "secret SCENARIOS_TOKEN"),
    ("scénarios publics", lambda e: depot(e, DEPOT_SC).update(private=False),
     f"dépôt de scénarios {DEPOT_SC} doit être privé"),
    ("scénarios absents", lambda e: e["depots"].pop(DEPOT_SC), f"dépôt de scénarios {DEPOT_SC} introuvable"),
    ("garde startup_failure", lambda e: depot(e).update(runs={"garde-chemins.yml": [
        {"conclusion": "startup_failure"}]}), "startup_failure"),
    ("garde jamais lancé", lambda e: depot(e).update(runs={}), "garde-chemins n'a jamais tourné"),
]


@pytest.mark.parametrize("retrait,attendu", [(m[1], m[2]) for m in MANQUES], ids=[m[0] for m in MANQUES])
def test_fb2_un_reglage_manquant_code_1_et_nomme(complet, retrait, attendu):
    complet.modifier(retrait)
    code, out, err = complet.audit(DEPOT)
    assert code == 1, out + err
    lignes = [l for l in out.splitlines() if l.startswith("MANQUE : ")]
    assert len(lignes) == 1, lignes
    assert attendu in lignes[0]
    assert "https://github.com/" in lignes[0]


def test_fb4bis_garde_rouge_mais_demarre_reste_conforme(complet):
    complet.modifier(lambda e: depot(e).update(runs={"garde-chemins.yml": [{"conclusion": "failure"}]}))
    code, out, err = complet.audit(DEPOT)
    assert code == 0, out + err


def test_fb2_sans_argument_lit_origin_et_controle_le_lock(complet):
    clone = complet.produits / "produit"
    git("remote", "set-url", "origin", f"https://github.com/{DEPOT}.git", cwd=clone)
    code, out, err = complet.audit(cwd=clone)
    assert code == 0, out + err
    assert "factory.lock : noyau intact" in out


def test_fb2_noyau_modifie_dans_le_clone_code_1(complet):
    clone = complet.produits / "produit"
    git("remote", "set-url", "origin", f"https://github.com/{DEPOT}.git", cwd=clone)
    f = clone / "scripts" / "verifier.py"
    f.write_bytes(f.read_bytes() + b"\n# modif\n")
    git("add", "scripts/verifier.py", cwd=clone)
    code, out, err = complet.audit(cwd=clone)
    assert code == 1, out + err
    assert "MANQUE : noyau modifié : scripts/verifier.py" in out


def test_fb2_droits_insuffisants_code_2(complet):
    complet.modifier(lambda e: e.update(interdits=[["GET", f"repos/{DEPOT}/actions/secrets"]]))
    code, out, err = complet.audit(DEPOT)
    assert code == 2
    assert "contrôle impossible" in err and "403" in err


def test_fb2_deux_prime_sur_un(complet):
    complet.modifier(lambda e: (depot(e)["labels"].remove("bloqué"),
                                e.update(interdits=[["GET", f"repos/{DEPOT}/actions/secrets"]])))
    code, _, _ = complet.audit(DEPOT)
    assert code == 2


def test_fb2_depot_introuvable_code_2(complet):
    code, out, err = complet.audit(f"{PROPRIETAIRE}/inexistant")
    assert code == 2 and "dépôt introuvable" in err


def test_fb2_gh_non_connecte_code_2(complet):
    complet.modifier(lambda e: e.update(connecte=False))
    complet.vider_journal()
    code, out, err = complet.audit(DEPOT)
    assert code == 2 and "pas connecté" in err
    assert all(a["argv"][:1] != ["api"] for a in complet.journal())


def test_fb2_sans_argument_hors_depot_github_code_2(complet, tmp_path):
    code, out, err = complet.audit(cwd=tmp_path)
    assert code == 2 and "propriétaire/dépôt" in err
