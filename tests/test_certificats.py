"""Certificats : magasin système vieilli, racines de secours, échec distinct de « à jour »."""
import os
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6.QtWidgets")
import backfocus as module  # noqa: E402

PEM = Path(module.RACINES_TLS).read_text(encoding="utf-8")


def _racines(n):
    fin = "-----END CERTIFICATE-----"
    return [ssl.PEM_cert_to_DER_cert("-----BEGIN" + b.split("-----BEGIN", 1)[1] + fin)
            for b in PEM.split(fin)[:n] if "-----BEGIN" in b]


def test_racines_livrees_que_des_certificats():
    blocs = [ligne for ligne in PEM.splitlines() if ligne.startswith("-----BEGIN")]
    assert len(blocs) > 80 and set(blocs) == {"-----BEGIN CERTIFICATE-----"}
    assert "PRIVATE" not in PEM and "ISRG Root X1" in PEM and "ISRG Root X2" in PEM


class _Magasin:
    def __init__(self, der, perimes):
        self.der, self.perimes = der, perimes

    def get_ca_certs(self, binary_form=False):
        if binary_form:
            return self.der
        return [{"notAfter": "Sep 15 16:00:00 2025 GMT" if i < self.perimes else "Sep 15 16:00:00 2099 GMT"}
                for i in range(len(self.der))]


def test_certificats_perimes_ecartes_verification_gardee():
    der = _racines(3)
    propre = module._sans_perimes(_Magasin(der, 1))
    assert propre.get_ca_certs(binary_form=True) == der[1:]
    assert propre.verify_mode == ssl.CERT_REQUIRED and propre.check_hostname


@pytest.mark.parametrize("perimes", [0, 3])
def test_magasin_sain_ou_tout_perime_laisse_tel_quel(perimes):
    m = _Magasin(_racines(3), perimes)
    assert module._sans_perimes(m) is m


def test_secours_apres_certificat_refuse(monkeypatch):
    vus = []

    def urlopen(requete, timeout=None, context=None):
        vus.append(context)
        if len(vus) == 1:
            raise urllib.error.URLError(ssl.SSLCertVerificationError("certificate has expired"))
        return "réponse"

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert module._ouvrir_url("https://exemple.invalid", 5) == "réponse"
    assert len(vus) == 2 and all(c.verify_mode == ssl.CERT_REQUIRED and c.check_hostname for c in vus)


def test_racines_dans_la_mise_a_jour():
    assert "racines_tls.crt" in module._UPDATE_FILE_WHITELIST


def _panne(requete, delai):
    raise urllib.error.URLError("certificate has expired")


@pytest.mark.parametrize("silencieux", [False, True])
def test_echec_de_verification(monkeypatch, silencieux):
    """Recherche demandée : « impossible de vérifier » et la page ; au démarrage : silence."""
    import queue
    import webbrowser

    from PyQt6 import QtWidgets
    appli = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(module, "_ouvrir_url", _panne)
    assert module._check_for_update() is None
    textes, pages = [], []
    boite = QtWidgets.QMessageBox
    monkeypatch.setattr(boite, "exec", lambda b: textes.append(b.text()))
    monkeypatch.setattr(boite, "information", lambda *a: textes.append("information"))
    monkeypatch.setattr(boite, "clickedButton", lambda b: next(
        x for x in b.buttons() if b.buttonRole(x) == boite.ButtonRole.AcceptRole))
    monkeypatch.setattr(webbrowser, "open", pages.append)

    class Hote(QtWidgets.QMainWindow):
        _poll_update_check = module.App._poll_update_check

        def t(self, cle, **k):
            return module.TR[cle]["fr"].format(**k)

    hote = Hote()
    hote._update_queue = queue.Queue()
    hote._update_queue.put(module._check_for_update())
    hote._poll_update_check(silencieux)
    if silencieux:
        assert not textes and not pages
    else:
        assert len(textes) == 1 and textes[0].startswith("Impossible de vérifier")
        assert pages == ["https://github.com/ARP273-ROSE/backfocus/releases/latest"]
    assert appli is not None
