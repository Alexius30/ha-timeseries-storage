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
  Quell- und Ziel-IDs können nur vorgemerkt werden. Im Filtereditor keine Datenbankverbindung,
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

## Ereigniserfassung ab 0.1.0b15

Die zentrale Erfassungsengine verarbeitet HA-State-Changed-Ereignisse zunächst ausschließlich im Simulationsbetrieb.
Sie verwendet die vorhandene Filter- und Profilberechnung; ausgeschlossene und nicht freigegebene Entitäten
werden vor der Attributverarbeitung verworfen. Die Ereignisdaten enthalten Zustand, vollständige Attribute,
Einheit, UTC-Ereigniszeit und den daraus ohne künstliche Nanosekundenpräzision abgeleiteten Sortierwert.
Auch `unknown` und `unavailable` bleiben eigenständige Ereignisse. Attributänderungen bei gleichem Zustand
werden erkannt.

Die Profilstrategien werden zentral simuliert: festes Intervall (einschließlich regelmäßiger gleicher Werte),
Zustandsänderung, Mindeständerung sowie Mindeständerung oder maximales Intervall. Der lokale Timer arbeitet
nur für freigegebene Profile. Der Simulationszustand bleibt flüchtig im Arbeitsspeicher; es gibt keine SQLite-
oder PostgreSQL-Schreibzugriffe. Die Mengenprojektion weist zeitbasierte Messpunkte getrennt von
ereignisabhängigen Entitäten aus. Eine Byte-Prognose wird ohne gemessene reale Datensatzgrößen bewusst nicht
erfunden. Persistenter Puffer und Writer folgen erst in b16/b17.

## Optionaler PostgreSQL-Lesetest

HA UI Core mit PR #8 zuerst installieren. Die Konfiguration bleibt ohne Datenbank nutzbar.
Unter Einstellungen → Geräte & Dienste → HA Timeseries Storage → ⋮ → Neu konfigurieren
den Lesezugriff aktivieren, Host und Port prüfen und das Passwort der Rolle
`timeseries_storage` eingeben. Ziel ist fest `ha_history` auf PostgreSQL 18 mit
TimescaleDB. Nur CONNECT, USAGE auf public sowie SELECT auf public.entities und
public.measurements benötigt. Keine zusätzlichen Rollen vergeben. TLS prefer kann auf
Klartext zurückfallen. Für die eigene CA `verify-full` wählen, den Hostnamen aus dem
Serverzertifikat verwenden und unter CA-Zertifikat z. B. `/config/ssl/timescale-pki/ca.crt`
eintragen (PEM, .crt oder .pem, maximal 1 MiB, nur öffentliche Zertifikate).
Bei leerem Feld gelten die bisherigen Treibereinstellungen. `verify-ca` prüft die
Kette ohne Hostnamen. Bei Fehlern bleibt der bisherige Eintrag aktiv.
Das Passwort liegt im HA-Konfigurationseintrag. Zugriff auf HA-Sicherungen schützen.

Beim Speichern und auf ausdrücklichen Klick unter Timeseries Storage → Datenverwaltung
→ Lesetest starten wird jeweils eine kurzlebige Verbindung geöffnet. Die Prüfung umfasst
die Rolle, ausgewählte effektive Rechte, Spaltentypen, Hypertable und bis zu zehn
Messpunkte. Keine Hintergrundabfragen und keine Datenbankänderungen.
Ein Timeout bei großen Beständen erfordert eine Prüfung der Abfrageplanung.
Zum Entfernen der Zugangsdaten erneut konfigurieren, Haken entfernen und absenden.

### Diagnose der Simulation (b18)

Seit dem Start der Erfassung zählt jeder Aufruf genau einmal. HA-Ereignisse plus
Initialisierungen (auch nach Profilwechsel) plus Intervallprüfungen ergeben die
Gesamtzahl. Jedes Ergebnis ist simuliert, gefiltert, ignoriert (Entfernung),
ungültig oder zurückgestellt. Zurückgestellt bedeutet übersprungen, ohne Warteschlange.
Gründe und Profile sind zwei Aufteilungen derselben Summe. Profilnamen zeigen den
aktuellen Stand. Nach 128 Profil-IDs werden weitere zusammengefasst.

Verfügbarkeitswechsel einschließlich Rückkehr werden sofort simuliert.
Ältere Zeitstempel als der letzte Messpunkt verändern dessen Basis nicht.
Bei Schwellenprofilen gelten Attributänderungen weiterhin als eigener Auslöser
nach Ablauf des Mindestabstands.

### Vorgabe für den späteren Schreibtest (noch nicht aktiv)

Nur manueller Start, isolierte Test-ID, maximal zehn Minuten. Manueller Not-Aus
unabhängig vom Ablauf-Timer, auch über eine HA-Aktion bei ausgefallenem Panel.
Vor jedem Schreibblock Laufzeit und Freigabe prüfen. Bei Stopp weitere Schreibvorgänge
sperren, offene Transaktion abbrechen und Status verifizieren. Kein automatischer
Wiederanlauf. Erst nach Auswertung und separater manueller Bestätigung ausschließlich
diese Test-ID entfernen und Bereinigung prüfen.

### b19 – Technische Vorbereitung

Die Integration startet keinen Testlauf. Der manuelle Lesetest prüft zusätzlich,
ob ein gültiger, nicht partieller B-Tree-Index mit führender Zeitspalte existiert.
Er verändert weder Schema noch Daten und benötigt keine neuen Rechte.

Das Modul persistence.py hat keine Anbindung an HA, keinen Verbindungsaufbau
mit HA-Zugangsdaten und keinen Startdienst. Nur der CI-Test stellt eine Verbindung
zur separaten Wegwerfdatenbank timeseries_trial bereit. Die normale PostgreSQL-Tabelle
trial.samples ist für kurze Testläufe vorgesehen. Sie liegt außerhalb der Hypertable
und enthält je Lauf eine fortlaufende Nummer, Entität, UTC-Zeit, Nanosekunden und JSONB.
Damit bleiben auch zwei Messpunkte mit demselben Zeitstempel unterscheidbar.

Pro Block gelten maximal 128 Zeilen und 1 MiB für JSON und Entitätsnamen.
Eine Transaktion prüft vor dem Commit alle Inhalte. Ein identischer Wiederholungsversuch
ist zulässig, ein widersprüchlicher Inhalt bricht den Block ab. Bei Verbindungsfehler
oder Zeitüberschreitung ist eine Wiederholung mit unverändertem Block möglich.
Nach endgültigem Fehler oder Abbruch endet der Lauf. Bestätigte Zeilen, Fehler,
Wiederholungen und letzte Blockdauer bleiben im RAM. Bei unklarer Commit-Bestätigung
muss vor der Auswertung der Datenbestand nach Lauf-ID abgeglichen werden.
Es gibt keine dauerhafte Warteschlange und keinen automatischen Neustart.

Der Not-Aus im Modul sperrt neue Blöcke und bricht die laufende Aufgabe ab.
Bedienelemente, HA-Aktion, automatischer Stopp, Auswertung und manuell bestätigte
Bereinigung werden erst mit dem späteren Test implementiert. Keine produktiven
Zugangsdaten ändern oder Testtabellen anlegen.
