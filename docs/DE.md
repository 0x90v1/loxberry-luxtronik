# Luxtronik für LoxBerry

[English](../README.md) · [Download](https://github.com/0x90v1/loxberry-luxtronik/releases/latest) · [Beispiele](../examples/README.md)

Mit dem Plugin fordert Loxone Warmwasser über die Wärmepumpe an. Die manuelle Ladung hat ein Ziel von 52 °C. Im zweiten Modus heizt die Wärmepumpe bis 54 °C vor. Die Freigabe für einen separaten Heizstab und die Abschaltung bei 61 °C gehören in dein Loxone-Projekt.

![Dashboard mit Beispieldaten](dashboard-de.png)

## Kompatibilität

| Komponente | Stand |
| --- | --- |
| Wärmepumpe | Referenzanlage Alpha innotec LWCV 122R3, Gerät LW 12, Regler CMD_9 |
| Regler | Luxtronik 2.1, Firmware V3.92.3, deutsche Anzeige |
| Ausgangszustand | Warmwasser Automatik, 10 K Hysterese, Extra-Profil 54 °C |
| Plattform | LoxBerry 4 mit systemd und Python ab 3.9. Installationsprüfung unter 4.0.1.5 mit isolierter Dienststeuerung |
| Andere Geräte und Firmware | Unbestätigt. Das Plugin prüft die Regleranzeige und kann bei Abweichungen abbrechen. |

## Einrichten

1. Lade das Archiv `loxberry-luxtronik-warmwasser-1.5.0.zip` aus dem Release 1.5.0 herunter. Wähle im LoxBerry-Pluginmanager dieses Installationsarchiv aus. Die Quellcode- und Beispielarchive haben einen anderen Aufbau.
2. Verwende eine Instanz pro Regler. Modbus TCP auf Port 502 und die Webschnittstelle auf Port 8214 müssen vom LoxBerry aus erreichbar sein. In der lokalen Konsole oder über SSH startest du den Dialog mit dem folgenden Befehl. Bei einem abweichenden Installationsordner passe den Pfad an.

```sh
sudo -u loxberry /usr/bin/python3 /opt/loxberry/bin/plugins/luxwarmwasser/configure.py
sudo systemctl start loxberry-warmwasser-luxwarmwasser.service
```

3. Trage im Dialog die beiden Geräteadressen und die Angaben zum Regler ein. Öffne das Plugin danach über HTTPS. Wähle Deutsch und übernimm den lokal erzeugten API-Zugang aus den Einstellungen ausschliesslich in deine private Loxone-Konfiguration.
4. Prüfe die Erreichbarkeit über die API-Schaltfläche. Der Statusdienst verwendet unverschlüsseltes HTTP auf Port 8074. Begrenze die Erreichbarkeit auf das vertrauenswürdige lokale Netz. Die Konfiguration enthält vertrauliche Daten im Klartext. Bewahre Sicherungen geschützt auf.
5. Prüfe zuerst [die Demo](../examples/README.md) offline. Verwende die XML-Vorlagen in einer Projektkopie. Kontrolliere vor dem Verbinden die Zieladresse, beide HTTP-Header, die Methode POST und die Erkennung der Statuswerte anhand der [Befehlstabelle](../README.md#connect-loxone).

## Ablauf und Fehlerdiagnose

- Vergib je Start eine neue positive, dauerhaft gespeicherte Laufnummer. Null beendet die Anforderung. Während des Heizvorgangs kann das Plugin vorübergehend Reglereinstellungen ändern. Nach bestätigtem Verdichterstart stellt es die temporären Einstellungen zurück.
- Frage den Status und die unabhängige Speichertemperatur möglichst alle zehn Sekunden ab. Die Wärmepumpe hat standardmässig bis zu zwei Stunden Zeit, begrenzt durch die eingestellte Extra-Dauer des Reglers.
- Phase 50 meldet den Abschluss der Plugin-Aufgabe. Prüfe bei der Übergabe `legionella_ready` gegen die aktuell angeforderte Laufnummer. Der Speicher muss unabhängig mindestens 54 °C und weniger als 61 °C melden. Fehlt eine gültige Rückmeldung, bleibt die Freigabe aus.
- Die Übergabe ist bei gültigen Messwerten höchstens fünf Minuten möglich. Ein Reglerwert darf maximal 15 Sekunden alt sein. Bei Neustart zählt eine gespeicherte Freigabe nicht mehr. Eine bereits gültig übernommene Freigabe verwaltet Loxone für genau diesen Lauf.
- Schalte den Heizstab bei 61 °C, ungültiger Messung, Abbruch oder Überschreitung der überwachten Laufzeit ab. Halte alle unabhängigen Schutzfunktionen der Anlage aktiv. Ein Schaltbefehl belegt keinen Stromfluss. Ein einzelner Temperaturwert belegt keine hygienische Wirksamkeit.
- Bei Phase 90 zuerst den Fehler im Dashboard prüfen. Eine fehlgeschlagene Vorwärmung löst eine fünfstündige Sperre aus. Verhindere Wiederholungen im selben Zeitfenster auch in Loxone.

## Empfang und Start unterscheiden

Ab Version 1.5.0 meldet der Dienst in `GET /loxone/status` den Wert `delivery_api=1`. Verwende pro Lauf eine neue positive Nummer und sichere den Zähler über Neustarts hinweg. Prüfe immer die Nummer des laufenden Auftrags.

- `manual_ack` und `legionella_ack` bestätigen die Speicherung im Dienst. Die Heizung kann zu diesem Zeitpunkt noch stillstehen.
- `legionella_started` bestätigt den Verdichterstart für Warmwasser nach zwei Messungen. Der Wert wird nur während der Vorwärmung bei frischen Daten ausgegeben.
- Für die Übergabe müssen `legionella_ready` zur Nummer passen, der Dienst frei und am Boiler mindestens 54 °C gültig gemessen sein.
- `legionella_failed` meldet einen Fehler. `legionella_no_start` kennzeichnet eine ausgebliebene Bestätigung von Extra oder Verdichter. Prüfe die Ursache und beachte `retry_after`.

Bleibt der Empfang offen, kannst du denselben Auftrag nach 60 und 120 Sekunden an `POST /loxone/redeliver` senden. Verwende dieselben Header und dieselbe Nummer wie bei der ersten Anforderung. Null auf diesem Zusatzweg bleibt wirkungslos. Null auf dem Hauptweg bricht den Auftrag weiterhin ab. Die erneute Zustellung verlängert keine Fristen und löst keinen zweiten Start aus. Beende die Wiederholungen nach passender Antwort oder Fehlermeldung. Bleibt die Rückmeldung nach 180 Sekunden aus, melde die Störung und prüfe den tatsächlichen Zustand.

Die Bedienoberfläche zeigt bis zu zehn abgeschlossene Aufträge. Der Dienst hält bis zu 64 Ergebnisse mit Zeitpunkten in UTC, Messwerten und Abbruchgründen im lokalen Zustand vor. Nur lokale Abfragen an `GET /status` enthalten diesen Verlauf. Ältere Einträge können unvollständig sein.

## Aktualisieren

Sichere die Konfiguration und die Laufdaten inklusive Zugriffsrechten vorab. Aktualisiere ausserhalb von Heizläufen. Für den Umstieg von 1.3.1 installierst du das ZIP einmal manuell. Behalte die bisherige Paketkennung bei. Seit Version 1.4.0 bietet das Plugin den stabilen Updatekanal über GitHub an. Prüfe im Pluginmanager, ob du automatische Installationen oder nur Benachrichtigungen möchtest. Bei einer Neuinstallation kann LoxBerry 4 automatische Updates aktivieren. Prüfe nach einem Wechsel den Status, die Einstellungen und den gespeicherten Zähler.

Melde Fehler über [GitHub Issues](https://github.com/0x90v1/loxberry-luxtronik/issues). Teile nur bereinigte Angaben zu Version, Modell, Firmware und beobachtetem Ablauf. Veröffentliche keine Projektdateien, Netzwerkadressen oder Zugangsdaten.
