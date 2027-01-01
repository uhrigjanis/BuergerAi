"""HTTP lokal und ein gemeinsamer Fake-Speicher, ohne Cloud-Paket oder Zugangsdaten."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPConnection
from threading import Lock, Thread
from types import SimpleNamespace

import pytest

from buergerai.llm import FakeLLM, LLMKonfigurationsfehler, LLMKostendeckel
from buergerai.llm.schutz import RateLimit, schuetzen
from buergerai.web.server import _adresse, erstellen
from test_web import STICHTAG
from test_web_freitext import TEXT, fake_llm


@pytest.mark.anforderung("ANF-GR-02")
def test_proxy_je_client(kb):
    server = erstellen(kb, "127.0.0.1", 0, fake_llm(), RateLimit(pro_minute=1), proxy_hops=2)
    Thread(target=server.serve_forever, daemon=True).start()

    def senden(kette):
        verbindung = HTTPConnection(*server.server_address, timeout=5)
        try:
            verbindung.request("POST", "/api/intake", json.dumps({"text": TEXT, "stichtag": STICHTAG}),
                               {"Content-Type": "application/json", "X-Forwarded-For": kette})
            antwort = verbindung.getresponse()
            antwort.read()
            return antwort.status
        finally:
            verbindung.close()

    try:
        assert senden("192.0.2.1, 192.0.2.2, 192.0.2.3") == 200
        assert senden("192.0.2.4, 192.0.2.2, 192.0.2.3") == 429
        assert senden("192.0.2.4, 192.0.2.5, 192.0.2.3") == 200
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.anforderung("ANF-GR-02")
def test_direkt_und_unvollstaendige_kette():
    assert _adresse("lokal", "192.0.2.1", 0) == "lokal"
    assert _adresse("lokal", "192.0.2.1", 2) == "lokal"
    assert _adresse("lokal", "unbekannt", 1) == "lokal"
    assert _adresse("lokal", "2001:db8::01", 1) == "2001:db8::1"


class Speicher:
    def __init__(self):
        self.zeit = datetime(2026, 12, 30, tzinfo=timezone.utc)
        self.daten = {"tag": "2026-12-30", "heute": 0, "monat": 0}
        self.sperre = Lock()

    def document(self, pfad):
        assert pfad == "grenzen/llm"
        return self

    def transaction(self, max_attempts):
        return self

    def transactional(self, funktion):
        def atomar(*args):
            with self.sperre:
                funktion(*args)
        return atomar

    def get(self, transaction, timeout, retry):
        assert transaction is self
        return SimpleNamespace(to_dict=lambda: self.daten, read_time=self.zeit)

    def update(self, dokument, daten):
        assert dokument is self
        self.daten = daten


@pytest.fixture
def speicher(monkeypatch):
    db = Speicher()
    cloud = SimpleNamespace(firestore=SimpleNamespace(Client=lambda: db, transactional=db.transactional))
    monkeypatch.setitem(sys.modules, "google.cloud", cloud)
    return db


def instanz():
    return schuetzen(FakeLLM(), {"BUERGERAI_LLM_DECKEL_DOKUMENT": "grenzen/llm",
                                 "BUERGERAI_LLM_MAX_AUFRUFE_TAG": "2",
                                 "BUERGERAI_LLM_MAX_AUFRUFE_MONAT": "3"})


@pytest.mark.anforderung("ANF-GR-03")
def test_neustart_und_parallele_instanzen(speicher):
    def buchen(_):
        try:
            instanz().deckel.belasten()
            return 1
        except LLMKostendeckel:
            return 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(buchen, range(16))) == 2
    assert speicher.daten == {"tag": "2026-12-30", "heute": 2, "monat": 2}
    speicher.zeit = datetime(2026, 12, 31, tzinfo=timezone.utc)
    assert buchen(0) == 1
    assert buchen(0) == 0
    speicher.zeit = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert buchen(0) == 1
    assert speicher.daten == {"tag": "2027-01-01", "heute": 1, "monat": 1}


@pytest.mark.anforderung("ANF-GR-03")
def test_ohne_bestaetigte_buchung_kein_modellaufruf(speicher, monkeypatch):
    def fehler(*args):
        raise TimeoutError()

    monkeypatch.setattr(speicher, "update", fehler)
    with pytest.raises(LLMKostendeckel):
        instanz().text("System", "Frage", aufgabe="formulierung")
    speicher.daten = None
    with pytest.raises(LLMKostendeckel, match="nicht eingerichtet"):
        instanz().deckel.belasten()
    with pytest.raises(LLMKonfigurationsfehler):
        schuetzen(FakeLLM(), {"BUERGERAI_BETRIEB": "1"})
