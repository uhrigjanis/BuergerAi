# Grenzen für die Freitext-Eingabe

Ohne Konfiguration zählt der Webserver pro direkter Verbindung (IP) und führt
den Aufrufzähler im Arbeitsspeicher. Das reicht zum lokalen Testen. Beim
Neustart beginnt dieser Zähler von vorn.

## IP-Adresse hinter einem Proxy

`BUERGERAI_PROXY_HOPS=0` ignoriert `X-Forwarded-For`. Nur wenn der Server
ausschließlich über eine bekannte, feste Proxy-Kette erreichbar ist, die
Anzahl der von ihr angehängten Adressen eintragen. Von rechts zählen:
Hängt der Proxy nur die Client-IP an, ist der Wert 1. Hängt er Client-IP
und anschließend die Adresse des Lastverteilers an, ist er 2. Den Wert
am tatsächlichen Zugang prüfen, nicht pauschal für Cloud Run übernehmen.

Fehlt der erwartete Eintrag oder ist er keine IP, zählt die Adresse der
Verbindung. Die IP bleibt nur im Speicher der jeweiligen Instanz.
Mehrere Instanzen teilen sich dieses kurzfristige Limit nicht.

## Gemeinsames Tages- und Monatslimit

Für mehrere Instanzen verwenden wir ein Firestore-Dokument. Beide Zähler
werden **vor** dem Modellaufruf in einer Transaktion geprüft und erhöht.
Das verhindert, dass mehrere Instanzen den letzten freien Aufruf vergeben.
Ein Cache-Treffer verbraucht keinen Aufruf. Fehler nach der Buchung geben
den Platz nicht zurück. Gezählt werden Aufrufe der Modell-Schnittstelle,
keine Euro, Token oder einzelnen HTTP-Versuche innerhalb eines Adapters.

1. Das optionale Paket mit `python -m pip install '.[llm]'` installieren.
   Alle Instanzen brauchen dasselbe Projekt, dieselbe Standarddatenbank und
   dieselben Grenzen. Die Laufzeitidentität nutzt Application Default Credentials.
2. Vor dem ersten Start einmalig ein Dokument, etwa `grenzen/llm`, mit den
   Feldern `tag` (aktuelles UTC-Datum als Text im Format JJJJ-MM-TT),
   `heute` und `monat` (Ganzzahlen) anlegen. Bei einem neuen Zeitraum ohne
   Verbrauch sind beide Zähler null. Sonst den bisherigen Verbrauch übernehmen.
   Kein automatisches Löschen oder Zurücksetzen konfigurieren.
3. `BUERGERAI_LLM_DECKEL_DOKUMENT=grenzen/llm` setzen. Die Standardgrenzen
   sind `BUERGERAI_LLM_MAX_AUFRUFE_TAG=1000` und
   `BUERGERAI_LLM_MAX_AUFRUFE_MONAT=10000`. Maßgeblich ist der Lesezeitpunkt
   in Firestore (UTC). Das Dokument enthält weder IP noch Eingabetext.
4. Bei `BUERGERAI_BETRIEB=1` ist der Dokumentpfad für die LLM-Schicht Pflicht.
   Fehlt das Paket oder die Konfiguration, bleibt die Formularstrecke nutzbar.
   Bei fehlendem Dokument oder unbestätigter Buchung gibt es keinen
   Modellaufruf und keinen Wechsel auf einen lokalen Zähler.

Ein zusätzliches Anfragenlimit beim Modellanbieter begrenzt Lastspitzen.
Ein Budgetalarm allein stoppt keine Anfragen. Auch Firestore-Zugriffe können
Kosten verursachen. Vor Freigabe die Grenzen und Berechtigungen prüfen.
