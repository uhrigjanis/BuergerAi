"""Ein gemeinsamer Aufrufdeckel für alle Instanzen, ohne Nutzerdaten."""

from __future__ import annotations

from datetime import date, timezone
from typing import Any

from .basis import LLMKonfigurationsfehler, LLMKostendeckel


def _verbuchen(transaktion: Any, dokument: Any, pro_tag: int, pro_monat: int) -> None:
    # Das SDK kann die Funktion wiederholen. Im Transaktionskörper nie das Modell aufrufen.
    stand = dokument.get(transaction=transaktion, timeout=3, retry=None)
    daten = stand.to_dict()
    if not daten:
        raise LLMKostendeckel("Zähler nicht eingerichtet")
    heute = stand.read_time.astimezone(timezone.utc).date()
    tag = date.fromisoformat(daten["tag"])
    n_tag, n_monat = daten["heute"], daten["monat"]
    if (type(n_tag) is not int or type(n_monat) is not int
            or not 0 <= n_tag <= n_monat or tag > heute):
        raise LLMKostendeckel("Zähler ungültig")
    if tag != heute:
        n_tag = 0
    if (tag.year, tag.month) != (heute.year, heute.month):
        n_monat = 0
    if n_tag >= pro_tag or n_monat >= pro_monat:
        raise LLMKostendeckel("Kostendeckel erreicht")
    transaktion.update(dokument, {"tag": heute.isoformat(), "heute": n_tag + 1, "monat": n_monat + 1})


class FirestoreDeckel:
    """Ein fehlender oder nicht lesbarer Zähler gibt kein neues Kontingent frei."""

    def __init__(self, pfad: str, pro_tag: int, pro_monat: int):
        if len(pfad.split("/")) != 2 or not all(pfad.split("/")):
            raise LLMKonfigurationsfehler("Zählerpfad: Sammlung/Dokument erwartet")
        try:
            from google.cloud import firestore

            self.db = firestore.Client()
            self.dokument = self.db.document(pfad)
            self.transaktion = firestore.transactional
        except Exception:
            raise LLMKonfigurationsfehler("Firestore-Zähler nicht verfügbar") from None
        self.pro_tag, self.pro_monat = pro_tag, pro_monat

    def belasten(self) -> None:
        try:
            buchen = self.transaktion(_verbuchen)
            buchen(self.db.transaction(max_attempts=3), self.dokument, self.pro_tag, self.pro_monat)
        except LLMKostendeckel:
            raise
        except Exception:
            # Auch bei unklarem Commit-Status nicht auf den lokalen Zähler wechseln.
            raise LLMKostendeckel("Zähler nicht verfügbar") from None
