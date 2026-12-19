"""Correctif du job Windows (Kit 1.0b, B1) : sous Windows, `usine_config.py installer` lance [windows].installations
(facultatif, par cmd) à la place de [tests].installations (commandes bash Linux, ex. playwright --with-deps).

Constaté sur main (dc5a0c0) : le job windows échouait dès l'installation, car « bash » y désigne le bash de WSL,
absent du runner. Étant donné le système « nt », quand on installe, alors pip, puis seulement [windows].installations.
"""
import sys

import pytest

from aides_fb import ROOT


def uc():
    sys.path.insert(0, str(ROOT / "scripts"))
    import usine_config
    return usine_config


class R:
    def __init__(self, code=0):
        self.returncode = code


BASE = """[chemins]
proteges = []
autorises = ["src/"]
pr_autorises = ["src/"]
interdits_pr = []

[tests]
noyau = []
dependances_dev = ["pytest"]
installations = ["python -m playwright install --with-deps chromium"]

[scenarios]
actif = false
raison = "test"
"""


def test_sous_windows_les_installations_linux_ne_tournent_pas():
    appels = []
    config = uc().analyser((BASE + "\n[windows]\nactif = true\n").encode("utf-8"))
    assert config["installations_windows"] == ()
    assert uc().installer(config, executer=lambda cmd: appels.append(cmd) or R(), systeme="nt") == 0
    assert appels == [[sys.executable, "-m", "pip", "install", "pytest"]]


def test_sous_windows_les_installations_windows_tournent_par_cmd():
    appels = []
    config = uc().analyser((BASE + '\n[windows]\nactif = true\ninstallations = ["echo a", "echo b"]\n').encode())
    assert config["installations_windows"] == ("echo a", "echo b")
    assert uc().installer(config, executer=lambda cmd: appels.append(cmd) or R(), systeme="nt") == 0
    assert appels[1:] == [["cmd", "/d", "/s", "/c", "echo a"], ["cmd", "/d", "/s", "/c", "echo b"]]


def test_sous_windows_premier_echec_code_1():
    appels = []
    config = uc().analyser((BASE + '\n[windows]\nactif = true\ninstallations = ["a", "b"]\n').encode())
    code = uc().installer(config, executer=lambda cmd: appels.append(cmd) or R(1 if len(appels) == 2 else 0),
                          systeme="nt")
    assert code == 1 and len(appels) == 2


def test_sous_linux_rien_ne_change():
    appels = []
    config = uc().analyser((BASE + '\n[windows]\nactif = true\ninstallations = ["echo w"]\n').encode())
    assert uc().installer(config, executer=lambda cmd: appels.append(cmd) or R(), systeme="posix") == 0
    assert appels[1:] == [["bash", "-eo", "pipefail", "-c", "python -m playwright install --with-deps chromium"]]


def test_installations_windows_mal_typees_code_2():
    with pytest.raises(uc().ConfigInvalide, match=r"\[windows\]\.installations"):
        uc().analyser((BASE + '\n[windows]\nactif = true\ninstallations = "echo"\n').encode())


def test_systeme_par_defaut_celui_de_la_machine():
    import inspect
    import os
    assert inspect.signature(uc().installer).parameters["systeme"].default is None
    appels = []
    config = uc().analyser(BASE.encode())
    uc().installer(config, executer=lambda cmd: appels.append(cmd) or R())
    attendu = 1 if os.name == "nt" else 2
    assert len(appels) == attendu


def test_le_kit_n_installe_rien_de_plus_sous_windows():
    config = uc().charger(str(ROOT / "factory.toml"))
    assert config["windows"] is True and config["installations_windows"] == ()


def test_readme_installations_windows():
    t = (ROOT / "README.md").read_text(encoding="utf-8")
    s = t[t.index("### `[windows]`"):t.index("### `[kit]`")]
    assert "`installations`" in s and "cmd" in s and "WSL" in s
