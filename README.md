# Luxtronik für LoxBerry

Warmwasser aus Loxone anfordern. Das Plugin überwacht Verdichter, Temperatur und Ladeende. Modbus TCP allein bildet die dafür nötige Reglerfolge nicht vollständig ab. Das Plugin ergänzt sie über das Luxtronik-Webinterface und stellt die temporären Reglereinstellungen wieder zurück.

| Funktion | Ablauf |
| --- | --- |
| Manuelles Warmwasser | Mit der Wärmepumpe bis 52 °C laden. |
| Legionellen-Vorwärmung | Bis 54 °C laden. Loxone kann den separaten Elektroboiler nach bestätigtem Ladeende bis 61 °C freigeben. |

**Getestet** mit Alpha innotec LWCV 122R3, Luxtronik 2.1, Gerätekennung `LW 12`, Reglerkennung `CMD_9` und Firmware `V3.92.3`. Andere Kombinationen brauchen eine eigene Abnahme. Das getestete Profil nutzt Warmwasser-Automatik, 10 K Hysterese und 54 °C «Extra Warmwasser».

## Installation

1. Mit Python 3.9 oder neuer `python -B build_plugin.py` ausführen und das erzeugte ZIP in der LoxBerry-Pluginverwaltung installieren. Der Build prüft die Prüfsummen der mitgelieferten Abhängigkeiten.
2. Regler-IP, Miniserver-IP und Reglerzugänge über SSH einrichten und den Dienst starten.

   ```sh
   sudo -u loxberry /usr/bin/python3 /opt/loxberry/bin/plugins/luxwarmwasser/configure.py
   sudo systemctl start loxberry-warmwasser-luxwarmwasser.service
   ```

3. **Luxtronik → Einstellungen** über HTTPS öffnen. Dort können die Reglerzugänge angepasst und mit **Token generieren** ein neuer API-Token erzeugt werden. Erst **Einstellungen speichern** aktiviert ihn. Den Token in Loxone hinterlegen.

Die Wärmepumpe muss von LoxBerry über Modbus TCP (502) und WebSocket (8214) erreichbar sein. Pro Regler eine Dienstinstanz betreiben. Vor Upgrades bei beendetem Lauf die Verzeichnisse `config/plugins/luxwarmwasser` und `data/plugins/luxwarmwasser` mit ihren Dateirechten geschützt sichern. Der LoxBerry-Installer kann sie ersetzen. Bei einer abweichenden Plugin-ID zuerst die bisherige Instanz deinstallieren und die gesicherten Daten anschliessend in die neue Installation übernehmen.

## Loxone verbinden

Virtuellen HTTP-Ausgang mit der Basisadresse `http://LOXBERRY:8074` anlegen. Für Ein und Aus jeweils `POST` und den Header `Authorization: Bearer <TOKEN>` verwenden.

| Ausgangsbefehl | Pfad | POST-Inhalt für Ein | POST-Inhalt für Aus |
| --- | --- | --- | --- |
| Warmwasser | `/loxone/manual` | `{"sequence":"<v.0>"}` | `{"sequence":"0"}` |
| Legionellen-Vorwärmung | `/loxone/legionella` | `{"sequence":"<v.0>"}` | `{"sequence":"0"}` |

Die Ausgänge analog mit einer neuen, positiven Laufnummer pro Lauf ansteuern. Wiederholungen derselben Nummer starten keine weitere Ladung. `GET /loxone/status` liefert `phase`, `busy`, `manual_done`, `legionella_ready` und `legionella_failed`. In Loxone lassen sich die Werte zum Beispiel mit `"phase":\v` auswerten. Phase `50` bedeutet Erfolg, `90` Fehler. Die Elektrofreigabe verlangt die passende Laufnummer in `legionella_ready` und einen gültigen Boilerfühler ab 54 °C.

```sh
curl --fail http://LOXBERRY:8074/health
```

Antwort `{"status":"ok"}` bestätigt die Erreichbarkeit des Dienstes. Schreibzugriffe verlangen Token und freigegebene Miniserver-IP oder Loopback. Statusabfragen sind im erreichbaren Netz lesbar. Port 8074 verwendet HTTP und gehört ins vertrauenswürdige LAN. Auf LoxBerry liegen die Zugangsdaten unverschlüsselt in `settings.json`, mit Dateirechten `0600` für das Dienstkonto.

## Entwicklung

Tests mit `python -B -m unittest discover -s core` ausführen. Weitere Hinweise stehen in der Plugin-Oberfläche unter **Beschreibung und Hilfe**.
