# HA Timeseries Storage

Eigenständige Home-Assistant-Integration für TimescaleDB.  Noch keine produktive Aufzeichnung, keine Änderung am Recorder oder an InfluxDB.

## Konfiguration ab 0.1.0b6

HA UI Core · Alexius30 ab 0.1.0b8 und Timeseries Storage installieren, neu starten
und beide Integrationen einrichten. Die Seitenleiste öffnet für Administratoren
eine Konfiguration mit echten HA-Metadaten. Die separate statische Vorschau
unter /ha-timeseries-storage-preview/index.html bleibt bei Beispieldaten.

- Übersicht: Den ersten Bestand ausdrücklich als Vergleichsbasis bestätigen.
  Das erteilt keine pauschale Freigabe. Aktualisieren liest den aktuellen
  Zustand neu. Erfasst sind Entitäten mit HA-Zustand, zugehörige Geräte,
  Plattformen, Geräte- und Entitätslabels sowie Einheiten. Keine Live-Abfrage
  im Hintergrund. Neue Einträge einzeln freigeben oder ausschließen.
- Speicherintervalle: Kategorien mit Symbol und Farbe erstellen, dann Gruppen
  zuordnen. Bisherige Gruppen erhalten beim Laden stabile IDs. Erst Speichern
  übernimmt die Umstellung dauerhaft.
- Datenverwaltung:
  Fehlende IDs sind Prüfkandidaten, kein Nachweis veralteter Messdaten.
  Quell- und Ziel-IDs können nur vorgemerkt werden. Keine Datenbankverbindung,
  Altersabfrage, Zusammenführung, Aufzeichnung oder Löschung.
- Filter: Ausschlüsse übersteuern alle Freigaben. Eine Gruppenzuweisung
  gibt den Eintrag frei. Sammelaktionen lassen vorhandene Ausschlüsse bestehen.
  Die Reihenfolge unter Einstellungen entscheidet über die wirksame Gruppe.
  Gleichrangige unterschiedliche Gruppen müssen vor dem Speichern geklärt werden.
  Für Prozentwerte die Geräteklasse oder einen kombinierten Filter nutzen.
- Einstellungen: Standardintervall, Prüfalter und vorläufige Einplanung neuer
  Entitäten festlegen. Protokollierung über HA und maximal 100 Ereignisse
  im Arbeitsspeicher. Keine Protokollierung von Sensorwerten.

Vorschau prüft den Entwurf. Speichern schreibt ausschließlich die eigenen
Einstellungen in den HA Store ha_timeseries_storage.preferences. Gleichzeitige
Änderungen werden über den Revisionsstand erkannt. Die Freigaben werden nur
simuliert. Bestehende Recorder- und TimescaleDB-Daten bleiben unverändert.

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

## Zentrales Protokoll ab 0.1.0b5

Für das gemeinsame Logcenter HA UI Core · Alexius30 ab 0.1.0b4 installieren.
Unter Einstellungen erscheint die auf Timeseries beschränkte Logansicht.
Nur registrierte Codes und Stufen werden an den zentralen Dienst gesendet.
Eine gültige Vorschau oder Speicherung schließt die Warnung zur Konfiguration,
ein erfolgreicher Speichervorgang den Fehler zum Konfigurationszugriff.
Die zentrale Mindeststufe wird im UI Core festgelegt. Die lokale Stufe gilt
für das HA-Protokoll und den bisherigen Puffer. Ist nur die ältere UI-API v1
installiert oder das Logcenter nicht erreichbar, bleibt die lokale Ansicht aktiv.
Die zentrale Protokollierung ist keine Voraussetzung für das Speichern.

### Betriebsdiagnose und Freigabe

Fatal kennzeichnet Systemrisiken wie eine erkannte Anmeldeschleife, den Ausfall
einer Integration oder eine Gefährdung des HA-Servers. Ein einzelner fehlender
Zugriff ist kein Nachweis einer IP-Sperre. Bei abgewiesenem Zugriff werden
weitere automatische Abrufe der betroffenen Ansicht unterbunden.

Nach erfolgreicher Main-Prüfung übernimmt release.yml die geprüfte Version.
Der Lauf prüft Veröffentlichung, Vorabstatus und Tag-Ziel. Bei Unterbrechung
den Veröffentlichungslauf erneut starten. Bestehende Tags bleiben unverändert.

## Filter und Profile ab 0.1.0b9

Unter Filter die lokale Migrationsdatei als JSON importieren, Auswirkungen prüfen
und speichern. Explizite Ausschlüsse haben Vorrang. Einheiten werden bei exakter
Übereinstimmung mit einer vorhandenen HA-Einheit übernommen. Unbekannte
Messwertnamen, Attributlisten, Begründungen und Prüfhinweise bleiben im Entwurf
erhalten. Attribute sind keine Entitätsfilter. Muster gelten für die gesamte ID.
Der eigene JSON-Export ersetzt beim Einlesen Profile, Kategorien, Filter,
Standardintervall und Prioritäten im Entwurf. Er enthält persönliche Metadaten.
Nur lokal aufbewahren. Noch keine Messwertaufzeichnung.
