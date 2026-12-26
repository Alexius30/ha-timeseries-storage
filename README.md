# HA Timeseries Storage

Eigenständige Home-Assistant-Integration für TimescaleDB.  Noch keine produktive Aufzeichnung, keine Änderung am Recorder oder an InfluxDB.

## Geplanter Betrieb
- Erstbestand separat bestätigen. Später entdeckte Entitäten vorläufig aufzeichnen, sofern kein Ausschluss greift. Neue Geräte, Integrationen, Labels und Einheiten separat zur Prüfung anzeigen. Vorläufige Daten bei Ausschluss erhalten.
- Regeln über die Oberfläche verwalten. Ausschluss vor Einschluss. Profile für Wertänderung, Schwelle und Intervalle. Registeränderungen gezielt neu bewerten, im Ereignispfad nur die vorbereitete Auswahl verwenden.
- Messpunkte je Zeitraum und Entität zählen, Speicherwachstum messen. Profiländerungen vorab simulieren und nach dem Speichern mit Istwerten vergleichen. Fehlende Rohdaten als Unsicherheit kennzeichnen.
- Nach erfolgreichem Live-Start InfluxDB vom bestätigten Migrationsende bis exklusiv zum Live-Start nachtragen. Zeitgrenzen und Filter prüfen, wiederholbare Übernahme und Abgleich vor Abschaltung. Recorder unverändert lassen.

## Gemeinsame Oberfläche

1. [HA UI Core · Alexius30](https://github.com/Alexius30/ha-ui-core-alexius30) ab 0.1.0b3 und Timeseries Storage ab 0.1.0b3 über HACS installieren.
2. HA neu starten und beide Integrationen unter Geräte & Dienste hinzufügen, soweit noch nicht eingerichtet.
3. Als Administrator **Timeseries Storage** in der Seitenleiste öffnen. Bei einem älteren Frontend die Seite neu laden.

Die interaktive Vorschau verwendet Beispieldaten. Auswahl und Intervalle werden nicht gespeichert.
Aufzeichnung, Recorder und Datenbank bleiben unberührt. Es gibt keine lokale Kopie der Grafikbibliothek.
Für lokale Tests das UI-Core-Repository im Unterordner ha-ui-core-alexius30 bereitstellen und
`python preview.py` ausführen. Die statische Vorschau unter /ha-timeseries-storage-preview/index.html
enthält ausschließlich Beispieldaten und ist bis zum HA-Neustart auch nach Entfernen erreichbar.

## Versionen und Releases

Die aktuelle Version steht im [Manifest](custom_components/ha_timeseries_storage/manifest.json). Nach einem Push oder Merge auf
`main` veröffentlicht GitHub Actions erst nach erfolgreicher Prüfung einen
Release mit identischer Versionsnummer ohne v-Präfix. Pull Requests und
Feature-Branches veröffentlichen nichts. Ein manueller Lauf auf main durchläuft
dieselben Prüfungen. Bereits veröffentlichte Commits erzeugen keinen zweiten Release.

Ohne Versionsänderung steigt die laufende Alpha-, Beta-, RC- oder Patchnummer.
Beispiel: 0.1.0b9 → 0.1.0b10. Eine höhere Version im Manifest hat Vorrang.
Für den Wechsel auf stabil explizit 0.1.0 setzen. Vorabversionen in HACS aktivieren.
Die Automatik benötigt Schreibrechte für Tags und bei automatischer Erhöhung für main.
Bei parallelen Änderungen schützt ein nicht erzwungener, atomarer Push vor Überschreiben.
