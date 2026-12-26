# HA Timeseries Storage

Eigenständige Home-Assistant-Integration für TimescaleDB. Entwicklungsstand 0.1.0b1. Noch keine produktive Aufzeichnung, keine Änderung am Recorder oder an InfluxDB.

## Geplanter Betrieb
- Erstbestand separat bestätigen. Später entdeckte Entitäten vorläufig aufzeichnen, sofern kein Ausschluss greift. Neue Geräte, Integrationen, Labels und Einheiten separat zur Prüfung anzeigen. Vorläufige Daten bei Ausschluss erhalten.
- Regeln über die Oberfläche verwalten. Ausschluss vor Einschluss. Profile für Wertänderung, Schwelle und Intervalle. Registeränderungen gezielt neu bewerten, im Ereignispfad nur die vorbereitete Auswahl verwenden.
- Messpunkte je Zeitraum und Entität zählen, Speicherwachstum messen. Profiländerungen vorab simulieren und nach dem Speichern mit Istwerten vergleichen. Fehlende Rohdaten als Unsicherheit kennzeichnen.
- Nach erfolgreichem Live-Start InfluxDB vom bestätigten Migrationsende bis exklusiv zum Live-Start nachtragen. Zeitgrenzen und Filter prüfen, wiederholbare Übernahme und Abgleich vor Abschaltung. Recorder unverändert lassen.

## Gemeinsame Oberfläche
Aus ha-energy-manager/www die allgemeinen Teile von metric, section, editorSection und choiceList herauslösen. Gemeinsame versionierte Quelle, lokales Bundle je Integration. HA-Themes und Karten über Adapter. Vorschau und HA laden denselben Build. Screenshot-Tests für Mobil/Desktop, hell/dunkel, lange Namen, Fehler und leere Listen. Charts zunächst erhalten. Externe Leser erst später anbinden.
