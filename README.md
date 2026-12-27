# HA Timeseries Storage

Eigenständige Home-Assistant-Integration für TimescaleDB.  Keine produktive Daueraufzeichnung, keine Änderung am Recorder oder an InfluxDB.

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
Nur lokal aufbewahren. Der Export enthält keine Messpunkte.

## Ereigniserfassung ab 0.1.0b15

Die zentrale Erfassungsengine verarbeitet HA-State-Changed-Ereignisse standardmäßig im Simulationsbetrieb.
Sie verwendet die vorhandene Filter- und Profilberechnung; ausgeschlossene und nicht freigegebene Entitäten
werden vor der Attributverarbeitung verworfen. Die Ereignisdaten enthalten Zustand, vollständige Attribute,
Einheit, UTC-Ereigniszeit und den daraus ohne künstliche Nanosekundenpräzision abgeleiteten Sortierwert.
Auch `unknown` und `unavailable` bleiben eigenständige Ereignisse. Attributänderungen bei gleichem Zustand
werden erkannt.

Die Profilstrategien werden zentral simuliert: festes Intervall (einschließlich regelmäßiger gleicher Werte),
Zustandsänderung, Mindeständerung sowie Mindeständerung oder maximales Intervall. Der lokale Timer arbeitet
nur für freigegebene Profile. Der Simulationszustand bleibt flüchtig im Arbeitsspeicher; ohne aktivierten Schreibtest gibt es keine SQLite-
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


### b20 – Freiwilliger Schreibtest

Ohne expliziten Start bleibt die Simulation aktiv. Kein Test schreibt nach ha_history.
Die Datenbank des Tests ist eine separate normale PostgreSQL-Datenbank auf demselben
Server. Der Test misst daher keine Kompression oder Schreibleistung der Hypertable.

1. Als Administrator separat die leere Datenbank timeseries_trial sowie zwei LOGIN-Rollen
   trial_writer und trial_cleaner mit verschiedenen neuen Passwörtern ohne Mitgliedschaften
   oder erhöhte Rechte anlegen. Keiner Rolle Zugriff auf die Historientabellen gewähren.
   In pgAdmin ausschließlich in timeseries_trial das Skript [trial.sql](trial.sql)
   einmal ausführen. Die Integration führt keine DDL aus.
2. In HA „Neu konfigurieren“ öffnen. Bestehenden Lesezugang und beide Testpasswörter
   eingeben. TLS ist für den Test erforderlich, prefer wird auf require angehoben.
   Für Serveridentitätsprüfung verify-full mit passender CA wählen.
3. In der Übersicht manuell starten und bestätigen. Ab jetzt werden bis zu 600 Sekunden
   die simulierten Messpunkte inklusive Attribute zusätzlich im Testbereich gespeichert.
   Währenddessen Filter und Profile unverändert lassen. HA muss nicht geöffnet bleiben.
4. Zum vorzeitigen Abbruch Not-Aus oder HA-Aktion ha_timeseries_storage.stop_trial
   verwenden. Zeitlimit und Abbruch sperren neue Blöcke und brechen laufende Arbeit ab.
   Bereits abgeschickte Commits können bestätigt oder unbestätigt sein. Restliche Puffer
   werden verworfen. Ein Neustart setzt den Test niemals fort.
5. „Test auswerten“ prüft den Datenbestand nach Lauf-ID. Sequenzlücken sind fehlende
   Sequenznummern innerhalb der Messpunktfolge, keine erwarteten Sensorintervalle.
   Gleiche Entität und Zeit sind Hinweise auf mögliche Duplikate. Bei Neustart kann
   die Simulationssumme unbekannt sein. Die Test-ID bleibt im lokalen HA-Speicher.
   Nur nach Prüfung und gesonderter Bestätigung wird der angezeigte Lauf gelöscht.
   Ohne Bestätigung bleiben Testdaten und die Sperre gegen weitere Läufe erhalten.
   Vor Entfernen der Integration den Test bereinigen. Passwörter danach bei Bedarf
   über „Neu konfigurieren“ mit leeren Testfeldern entfernen.

Die Warteschlange fasst 256 Punkte. Überlauf oder endgültiger Fehler beendet den Test.
Je Transaktion maximal 128 Punkte und 1 MiB JSON und Entitätsnamen. Ein erneuter Versuch
bei Verbindungsfehler verwendet dieselbe Sequenz und prüft jeden Inhalt vor dem Commit.
