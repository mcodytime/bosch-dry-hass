# Repository-Struktur

Dieses Repository enthält eine Home-Assistant-Integration für Bosch-
Luftentfeuchter der Modelle 6000i und 8000i. Home Assistant lädt Integrationen
aus `custom_components/<domain>`; hier ist die Domain `bosch_dry`.

## Überblick

```text
.
├── .github/
│   ├── dependabot.yml
│   ├── release-drafter.yml
│   └── workflows/validate.yml
├── assets/bosch-dry.svg
├── custom_components/bosch_dry/
│   ├── LICENSE
│   ├── NOTICE
│   ├── brand/icon.png
│   ├── translations/
│   ├── __init__.py
│   ├── bacon.py
│   ├── binary_sensor.py
│   ├── bosch-dry-card.js
│   ├── config_flow.py
│   ├── const.py
│   ├── coordinator.py
│   ├── entity.py
│   ├── humidifier.py
│   ├── manifest.json
│   ├── mqtt.py
│   ├── sensor.py
│   ├── services.yaml
│   ├── session.py
│   └── switch.py
├── docs/repository-structure.md
├── release_tests/
├── tests/
├── .editorconfig
├── .gitignore
├── .pre-commit-config.yaml
├── CONTRIBUTING.md
├── hacs.json
├── LICENSE
├── NOTICE
├── pyproject.toml
├── README.md
├── requirements_dev.txt
├── requirements_docs.txt
├── requirements_release.txt
├── requirements_release_tests.txt
└── requirements_test.txt
```

## Integration

Alle Dateien unter `custom_components/bosch_dry/` bilden die eigentliche
Integration:

- `manifest.json` beschreibt sie für Home Assistant: Domain, Abhängigkeit,
  Version, Dokumentation und weitere Metadaten.
- `__init__.py` startet und beendet einen Konfigurationseintrag. Beim Start
  werden Bosch-Geräte gesucht und ihre Coordinatoren eingerichtet.
- `config_flow.py` führt durch Anmeldung und erneute Autorisierung des Bosch-
  Kontos.
- `session.py` verwaltet Anmeldung, Tokenwechsel und die gemeinsame Verbindung pro Konto.
- `diagnostics.py` erstellt Geräte- und Kontoberichte mit Firmwareständen,
  unterstützten Funktionen und einem Hinweis auf empfangene Matter-Metadaten.
- `mqtt.py` filtert empfangene Geräteinformationen, Messwerte und Fähigkeiten.
- `coordinator.py` führt Abfragen und MQTT-Updates für jeweils ein Gerät zusammen.
- `bacon.py` liest die von Bosch gemeldeten Gerätedaten und erkennt unterstützte
  Modellkennungen.
- `entity.py` registriert Entitäten erst, wenn ein Coordinator ein unterstütztes
  Modell erkannt hat. Die Prüfung wird von allen Plattformen gemeinsam genutzt.
- `humidifier.py` stellt Ein/Aus, Zielfeuchte, Betriebsmodi und die
  verbleibende Zeit des Wäschetimers bereit.
- `bosch-dry-card.js` bündelt Einzel- und Gruppensteuerung in einer Karte.
  Die Statuskarte zeigt weiterhin ein Gerät. Die kombinierte Karte bleibt für bestehende Dashboards erhalten.
- `services.yaml` beschreibt die Aktion für die Laufzeit im Wäschemodus.
- `switch.py` schaltet die Kindersicherung und das Display ein und aus. Optional
  schaltet es das Gerät nach Timerablauf einmalig im Automatikmodus ein.
- `sensor.py` stellt Luftfeuchtigkeit und Raumtemperatur bereit.
- `binary_sensor.py` stellt Statuswerte wie vollen Wasserbehälter und
  Abtauvorgang bereit.
- `const.py` enthält Integrationsdomain, Plattformen, Modusnamen und weitere
  gemeinsam verwendete Konstanten.
- `translations/de.json` und `translations/en.json` enthalten die deutschen und
  englischen Namen der Entitäten und Konfigurationsschritte.
- `brand/icon.png` zeigt einen stilisierten Luftentfeuchter mit Lüftungsschlitzen,
  Tropfen und Wassertank. Die [SVG-Quelldatei](https://github.com/mcodytime/bosch-dry-hass/blob/main/assets/bosch-dry.svg)
  wurde für dieses Projekt aus geometrischen Formen erstellt. Sie enthält
  keine fremden Bilder, Schriften oder Logos. Für SVG und PNG gilt die
  MIT-Lizenz des Projekts. Das PNG lässt sich im Repository mit librsvg
  erzeugen (`rsvg-convert assets/bosch-dry.svg -o custom_components/bosch_dry/brand/icon.png`).

Der Ablauf ist: `config_flow.py` legt einen Konfigurationseintrag an,
`__init__.py` startet dessen Sitzung, `coordinator.py` sammelt Gerätedaten,
und `entity.py` lässt die Plattformmodule passende Entitäten hinzufügen.

## Tests

`tests/` enthält automatisierte Tests. `__init__.py` macht den Ordner zu einem
Python-Paket; `conftest.py` stellt gemeinsame Testobjekte und Fixtures bereit.

- `test_config_flow.py`: Anmeldung und Geräteerkennung.
- `test_setup.py`: Einrichtung des Eintrags und Auswahl der Bosch-Geräte.
- `test_diagnostics.py` prüft die Auswahl der Geräte, den Datenschutz und
  die Ausgabe bei fehlenden Firmware-Daten.
- `test_session.py`: MQTT-Verbindung, Token-Erneuerung und erneute Anmeldung.
- `test_coordinator.py`: Zusammenführen von Gerätezuständen und Fehlerfälle.
- `test_bacon.py`: Erkennung unterstützter Modelle und Auslesen von Metadaten.
- `test_entities.py`: Entitätserstellung, Sensorwerte und Ausschluss anderer
  Modelle.
- `test_laundry_auto.py` prüft die Rückkehr zum Automatikmodus nach Timerablauf.
- `test_humidifier.py`: Zustände, Betriebsmodi und Prüfung von Steuerbefehlen.

`release_tests/test_release.py` prüft Versionen, Lizenzdateien, Release-Labels
und die Wiederaufnahme nach einem fehlgeschlagenen Upload. Die Tests laufen
mit `requirements_release_tests.txt` unabhängig von Home Assistants PyYAML-Version.

## Entwicklung und Veröffentlichung

- `.github/workflows/validate.yml` führt Pre-Commit, Tests, Hassfest und HACS-
  Validierung in GitHub Actions aus. `.github/dependabot.yml` prüft regelmäßig
  Workflow-Actions, Pre-Commit-Hooks und Python-Abhängigkeiten auf Updates.
  Dependabot bündelt montags kleinere Versionsupdates je Bereich (Actions,
  Hooks, Release-Tools, Dokumentation und Tests). Große Versionssprünge
  und Änderungen an `homecom_alt` bleiben einzeln prüfbar.
- `.github/release-drafter.yml` legt fest, welche PR-Labels die nächste
  Version bestimmen. Bump My Version aus `requirements_release.txt` aktualisiert
  die Versionsangaben. Git Archive und die GitHub CLI erstellen das ZIP und
  veröffentlichen den Release.
- `.pre-commit-config.yaml` listet die lokalen Hooks für Syntax, Dateien,
  Formatierung, Linting und Typprüfung auf.
- `pyproject.toml` konfiguriert die Python-Version, Ruff, mypy und pytest.
- `requirements_dev.txt` und `requirements_test.txt` listen Werkzeuge und
  Testabhängigkeiten für die lokale Entwicklung auf.
- `.editorconfig` vereinheitlicht Editor-Einstellungen; `.gitignore` schließt
  virtuelle Umgebungen und erzeugte Dateien von Git aus.
- `hacs.json` enthält Metadaten für die Home-Assistant-Community-Store-
  Veröffentlichung.
- `README.md` beschreibt Installation und Nutzung. `CONTRIBUTING.md` enthält
  Hinweise für Beiträge.
- `LICENSE` enthält die MIT-Lizenz. `NOTICE` nennt die ursprünglichen Projekte.
  Beide Dateien liegen zusätzlich im Integrationsordner, damit sie bei einer
  Installation über HACS oder durch manuelles Kopieren erhalten bleiben.
  Die Tests prüfen die Kopien auf bytegenaue Übereinstimmung.
