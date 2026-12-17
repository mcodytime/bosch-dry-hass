# Bosch Dry – Code-Review vom 17.12.2026

Ausgangspunkt ist Commit `bc5bdd7` auf `codex/child-lock-and-device-model`.
Geprüft wurden die Python-Integration, die Schnittstellen der installierten
Bibliothek `homecom_alt==1.11.0`, die Dashboard-Karte, Tests, Dokumentation und
die GitHub-Workflows. Die Prioritäten beziehen sich auf die Folgen für
Kontozuordnung, Datenschutz und Betrieb. Sie sind keine CVSS-Bewertungen.

## Behobene Befunde

| Priorität | Beobachtung und Auswirkung | Änderung und Nachweis |
| --- | --- | --- |
| Hoch | Bei erneuter Anmeldung konnte ein anderes erfolgreich autorisiertes Bosch-Konto den bisherigen Eintrag ersetzen. Ein frei eingegebener zweiter Kontoname konnte eine weitere Sitzung für dasselbe Konto erzeugen. | `config_flow.py` vergleicht nach erfolgreicher Geräteabfrage die Konto-ID mit dem bisherigen Eintrag und erkennt Aliase. `session.py` prüft die Kontinuität vor dem Speichern rotierter Tokens. Tests in `test_config_flow.py` und `test_session.py` prüfen erfolgreiche und abgewiesene Wechsel. |
| Hoch | Die Sitzung konnte beim Entladen parallel eine Verbindung neu aufbauen. Ein bereits eingeplanter Refresh konnte die Verbindung nach dem Stoppen wieder öffnen. | `session.py` verwendet dieselbe Sperre für Wiederverbindung und Abbau. Ein gestoppter Client darf keine neue Verbindung öffnen. Der Test `test_stopped_session_never_reconnects` prüft den zweiten Fall. |
| Mittel | Der MQTT-Cache nahm vor der Geräteabfrage Daten auf. Später erkannte Fremdgeräte blieben im Cache. Unbenutzte Sollzustände und beliebige weitere Felder gelangten in den Arbeitsspeicher. | Die Anmeldung und Geräteabfrage laufen vor dem Broker-Start. `mqtt.py` startet mit leerer Freigabeliste. Filtern und Entfernen erfolgen synchronisiert. `bacon.py` übernimmt ausschließlich benötigte gemeldete Werte. Regressionstests prüfen das Verhalten vor der Freigabe und nach dem Ausschluss. |
| Mittel | Die Kontoregion wurde Teil des Zielhosts und Gerätekennungen Teil des MQTT-Pfads. Die bisherigen Prüfungen beschränkten diese Werte nicht auf ein einzelnes Segment. | `session.py` prüft die Region als DNS-Label. `bacon.py` verwirft ungültige Gerätekennungen, Steuerzeichen und MQTT-Platzhalter. Die normale Region bleibt unverändert. |
| Mittel | Der Cache verwarf die Schreibschutzangabe für `powerEnabled`. Bei Verbindungsverlust konnten Befehle vor dem Wiederverbinden an den Client gehen. | `mqtt.py` bewahrt den Schreibschutz. `DryControl` prüft Verfügbarkeit, Modell und Schreibrechte vor dem Verbindungscheck und Senden. Tests prüfen, dass gesperrte oder fehlgeschlagene Befehle nicht veröffentlicht werden. |
| Mittel | Ein Abfragefehler überschrieb den von Bosch gemeldeten Online-Status. Bei einer erfolgreichen Folgeabfrage ohne neue Geräteinformationen konnte das Gerät offline bleiben. | `DryState.connected` erfasst den Transportzustand getrennt. Teilmeldungen behalten das bekannte Modell. `test_recovery_and_partial_identity` prüft die Wiederherstellung. |
| Mittel | Bei Rundung nahe einer erlaubten Stufe konnte die alte Toleranzprüfung einen Bruchwert akzeptieren, den die anschließende Ganzzahlumwandlung auf einen anderen Wert kürzte. | `humidifier.py` akzeptiert ganze Prozentwerte und prüft das Raster exakt. Invertierte Grenzen fallen auf 40–70 Prozent in Fünferschritten zurück. Der bereitgestellte 8000i-Export meldet ganzzahlige Stufen. |
| Mittel | Die Karte erfasste neu auftauchende Entitäten, aber nicht verlässlich deren Wegfall. Alte Bedienelemente konnten nach einer Neuauswahl noch auf ihr voriges Ziel verweisen. | `bosch-dry-card.js` prüft Gerätezuordnung, Plattform, Entitätsdomäne und Übersetzungsschlüssel. Die Karte verwirft alte Elemente und ignoriert deren Aktionen. `card.test.mjs` simuliert Gerätewechsel, entfernte Entitäten und unpassende Domänen. |

## Struktur und Wartung

- `session.py` besitzt die Kontositzung und die Erneuerung der Zugangsdaten.
  `mqtt.py` kapselt die Abhängigkeit von internen Cache-Methoden der Bibliothek.
  `coordinator.py` führt pro Gerät Statusdaten zusammen und aktualisiert den Gerätenamen.
- `DryEntity` zentralisiert Gerätebezug und Verfügbarkeit. `DryControl` ergänzt die
  Befehlsprüfung für Luftentfeuchter und Schalter. Die bisherigen Unique IDs bleiben erhalten.
- Die Dashboard-Karte trennt Ermittlung, Aufbau und Aktualisierung. Das Frontend
  bleibt eine einzelne auslieferbare Datei. Ein weiteres Build-System lohnt sich
  erst, wenn mehrere Karten gemeinsame Komponenten benötigen.
- Die bestehende PKCE-Challenge mit S256 und die Prüfung von OAuth-State bleiben
  erhalten. Die Bibliothek liest die Konto-ID aus dem Token ohne eigene
  Signaturprüfung. Der Vergleich dient der Zuordnung nach der Bosch-Anmeldung.
  Er ersetzt keine Authentifizierung. Ein unlesbarer alter Kontobezug verhindert
  bewusst das automatische Überschreiben des Eintrags.

## Noch offen und empfohlen

1. **Vor Freigabe mit Hardware prüfen.** Je ein 6000i und 8000i sollte nach
   Anmeldung, Verbindungsabbruch und Neustart denselben Gerätenamen und dieselben
   Entitäten behalten. Für Display, Kindersicherung und Modi jeweils Befehl,
   Gerätereaktion und anschließend gemeldeten Zustand vergleichen. Die Bibliothek
   veröffentlicht den Sollwert ohne Bestätigung des Geräts.
2. **Dashboard im echten Frontend prüfen.** Die Node-Tests simulieren DOM und
   Home Assistant. Tastaturbedienung, Kontrast, Darstellung auf kleinen Bildschirmen
   und Rollen mit eingeschränkten Berechtigungen benötigen einen Browser-Test.
3. **Bei Updates von homecom_alt einen Vertragstest ausführen.** Die Unterklasse
   verwendet `_cache_raw`, `_raw` und `_raw_lock`. Eine öffentliche Filterfunktion
   im Upstream würde die Kopplung an die konkrete Bibliotheksversion reduzieren.
4. **CI-Entscheidungen getrennt treffen.** Die bestehende Pipeline darf weiterhin
   aus `feat/bosch-dry-integration` und `main` veröffentlichen. Falls der frühere
   Feature-Branch nicht mehr für Pages benötigt wird, Workflow und GitHub-Umgebung
   gemeinsam auf `main` beschränken. Die Laufzeitabhängigkeit separat prüfen,
   da der Testabhängigkeitsscan nur meldet und Snyk ohne Secret ausfällt.
   Die Berechtigungen und Veröffentlichungsregeln wurden nicht verändert.

## Lokale Prüfung

104 Python-Tests und 8 Kartentests bestanden. Black, Flake8, Mypy, Sphinx mit
Warnungen als Fehler, `git diff --check` und `pip check` waren erfolgreich.
Der lokale Secret-Scan meldete gegenüber der bestehenden Baseline keine neuen
Treffer. Diese Prüfung umfasst keine Git-Historie, keine Live-Anmeldung, keinen
externen Schwachstellenscan und keine Ausführung der GitHub-Actions-Jobs.

## Referenzen

Die Kontozuordnung orientiert sich am [Home-Assistant-Leitfaden zur erneuten
Anmeldung](https://contributors.home-assistant.io/core/quality-scale/reauthentication-flow/).
Für die Einordnung von PKCE und OAuth-State siehe
[RFC 9700, Abschnitt 2.1](https://www.rfc-editor.org/rfc/rfc9700.html#section-2.1).
