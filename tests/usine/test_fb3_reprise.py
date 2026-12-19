"""FB3 et FB4 (échec au milieu) : nom pris, reprise d'un amorçage interrompu, sans rien dupliquer.

Étant donné un nom déjà pris, quand amorcer.py tourne, alors rien n'est créé ni modifié, code 2. Une étape qui
échoue au milieu donne ce qui est fait, ce qui reste et la commande de reprise, code 2 ; relancé avec --reprendre,
il complète sans rien dupliquer.
"""
import pytest

from aides_fb import PROPRIETAIRE, git

pytestmark = pytest.mark.lent

DEPOT = f"{PROPRIETAIRE}/produit"
DEPOT_SC = f"{PROPRIETAIRE}/produit-scenarios-caches"


def etat_final(gh):
    """Ce qui doit être identique après un amorçage direct ou repris."""
    etat = gh.etat()["depots"]
    clone = gh.produits / "produit"
    return {
        "depots": sorted(etat),
        "labels": etat[DEPOT]["labels"],
        "fusion": {k: etat[DEPOT][k] for k in ("allow_merge_commit", "allow_squash_merge", "allow_rebase_merge",
                                               "allow_auto_merge", "delete_branch_on_merge")},
        "protection": etat[DEPOT]["protection"],
        "historique": git("log", "--format=%s", cwd=clone).splitlines(),
        "distant": git("--git-dir", str(gh.nu("produit")), "log", "--format=%s", "main").splitlines(),
        "scenarios": len(git("--git-dir", str(gh.nu("produit-scenarios-caches")), "log", "--format=%H",
                             "main").splitlines()),
    }


@pytest.mark.parametrize("nom_pris", ["produit", "produit-scenarios-caches"])
def test_fb3_nom_pris_rien_cree_code_2(github, nom_pris):
    github.creer_depot(nom_pris)
    avant = github.etat()
    code, out, err = github.amorcer("produit")
    assert code == 2
    assert "déjà pris" in out and "rien n'a été fait" in out
    assert github.ecritures() == []
    assert github.etat()["depots"] == avant["depots"]
    assert not (github.produits / "produit").exists()


def test_fb3_dossier_local_present_code_2(github):
    (github.produits / "produit").mkdir(parents=True)
    code, out, err = github.amorcer("produit")
    assert code == 2 and "dossier local déjà présent" in out
    assert github.ecritures() == []


def test_fb3_reprendre_refuse_un_depot_qui_n_est_pas_du_kit(github):
    github.creer_depot("produit", fichiers={"LISEZMOI.md": "autre chose\n"})
    code, out, err = github.amorcer("produit", "--reprendre")
    assert code == 2 and "n'est pas un dépôt du kit" in out
    assert github.ecritures() == []


@pytest.mark.parametrize("rang", range(6), ids=["depot", "scenarios", "label-factory", "label-bloque", "fusion",
                                               "protection"])
def test_fb3_echec_au_milieu_puis_reprise_sans_doublon(github, tmp_path_factory, modele, rang):
    from aides_fb import Github
    temoin = Github(tmp_path_factory.mktemp("temoin"), modele)
    assert temoin.amorcer("produit")[0] == 0

    github.modifier(lambda e: e.update(echec_ecriture=rang))
    code, out, err = github.amorcer("produit")
    assert code == 2, out + err
    assert "✗ échec : " in out
    assert "fait : contrôles" in out
    assert "reste : " in out
    assert "reprise : python scripts/amorcer.py produit --reprendre" in out

    github.modifier(lambda e: e.pop("echec_ecriture"))
    code, out, err = github.amorcer("produit", "--reprendre")
    assert code == 0, out + err
    assert etat_final(github) == etat_final(temoin)


def test_fb3_reprendre_un_produit_complet_ne_cree_rien(amorce):
    amorce.vider_journal()
    code, out, err = amorce.amorcer("produit", "--reprendre")
    assert code == 0, out + err
    for etape in ("dépôt produit", "dépôt de scénarios", "clone local et hook", "commit d'amorçage et push",
                  "scénarios du témoin", "labels"):
        assert f"= déjà en place : {etape}" in out, etape
    assert [e for e in amorce.ecritures() if e[0] == "POST"] == []
    assert git("log", "--format=%s", cwd=amorce.produits / "produit").splitlines()[0] == "tests: amorçage produit"
    assert len(git("log", "--format=%s", cwd=amorce.produits / "produit").splitlines()) == 2
