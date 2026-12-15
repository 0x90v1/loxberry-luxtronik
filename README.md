# Luxtronik for LoxBerry

Start domestic hot water heating from Loxone. The plugin combines Modbus TCP and the Luxtronik web interface to run the controller sequence, verify compressor operation and restore temporary settings.

| Mode | What it does |
| --- | --- |
| Manual hot water | Heats water to 52 °C with the heat pump. |
| Legionella preheating | Heats water to 54 °C. Once the heat pump completes its cycle, Loxone can enable the separate electric heater to reach 61 °C. |

**Tested hardware** is the Alpha innotec LWCV 122R3 with Luxtronik 2.1, device ID `LW 12`, controller ID `CMD_9` and firmware `V3.92.3`. Validate other combinations before use. The tested profile uses automatic hot water, 10 K hysteresis and a 54 °C Extra profile.

## Heating request flow

```mermaid
flowchart TD
    A["Loxone requests manual 52 °C or legionella preheat 54 °C"]
    A --> B["LoxBerry checks the API token and source IP"]
    B --> C["Read heat pump temperature and operating state via Modbus"]
    C --> D{"Target already reached?"}
    D -->|No| E["WebSocket login and temporary Installer access"]
    E --> F["Set 2 K hysteresis and Party mode, then enable Extra via Modbus"]
    F --> G{"Compressor confirmed in hot-water mode?"}
    G -->|No or fault| X["Report failure and clean up changes made by the plugin"]
    G -->|Yes| H["Restore 10 K, Automatic mode and User access"]
    H --> I["At target, switch off Extra and confirm hot-water operation ended"]
    D -->|Yes| J{"Requested mode"}
    I --> J
    J -->|Manual 52 °C| K["Report completion to Loxone"]
    J -->|Legionella 54 °C| L["Loxone checks the matching run number and a valid boiler reading of at least 54 °C"]
    L --> M["Loxone enables the separate electric heater and cuts it off at 61 °C"]
```

## Installation

1. Download `loxberry-luxtronik-warmwasser-<version>.zip` from [GitHub Releases](https://github.com/0x90v1/loxberry-luxtronik/releases/latest) and upload it in the LoxBerry plugin manager. To build from source, run `python -B build_plugin.py` with Python 3.9 or later. The build verifies the checksums of the bundled dependencies.
2. Configure the heat pump address, Miniserver address and controller credentials over SSH. Then start the service.

   ```sh
   sudo -u loxberry /usr/bin/python3 /opt/loxberry/bin/plugins/luxwarmwasser/configure.py
   sudo systemctl start loxberry-warmwasser-luxwarmwasser.service
   ```

3. Open **Luxtronik** over HTTPS and select English or German in the header. Under **Settings**, you can update the controller credentials and generate or copy the API token. **Save settings** applies changes when the service is idle. Enter the same token in Loxone.

Version 1.3.1 uses the saved controller address for both Modbus and WebSocket immediately after startup. After an upgrade, verify the address in Settings and keep the existing state file. The upgrade preserves the preheat cooldown when that file is retained.

LoxBerry needs access to the heat pump via Modbus TCP (502) and WebSocket (8214). Run one instance per controller. Before upgrading, wait for any active run to end and securely back up `config/plugins/luxwarmwasser` and `data/plugins/luxwarmwasser` with their file permissions. The LoxBerry installer can replace them. If the plugin ID changes, uninstall the previous instance before restoring the saved data to the new one.

## Connect Loxone

Create a virtual HTTP output with base URL `http://LOXBERRY:8074`. Use `POST` and the header `Authorization: Bearer <TOKEN>` for both On and Off.

| Output command | Path | On body | Off body |
| --- | --- | --- | --- |
| Manual hot water | `/loxone/manual` | `{"sequence":"<v.0>"}` | `{"sequence":"0"}` |
| Legionella preheating | `/loxone/legionella` | `{"sequence":"<v.0>"}` | `{"sequence":"0"}` |

Use analog output commands and a new positive sequence number for each run. Repeating a sequence does not start another run. Read `phase`, `busy`, `manual_done`, `legionella_ready` and `legionella_failed` from `GET /loxone/status` using a virtual HTTP input. For example, match `"phase":\v` in Loxone. Phase `50` means success and `90` means failure. Only enable the electric heater if `legionella_ready` matches the current sequence and the boiler sensor provides a valid reading of at least 54 °C.

```sh
curl --fail http://LOXBERRY:8074/health
```

The response `{"status":"ok"}` confirms the service is reachable. Writes require a valid token and the configured Miniserver IP or loopback. Status endpoints are readable from any allowed network route. Keep port 8074 on a trusted LAN because it uses HTTP. On LoxBerry, the service account stores credentials as plaintext in `settings.json` with mode `0600`.

## Recovery and handover

Use a ten-second status poll. The service rechecks the controller during the first 45 seconds after a successful preheat. A valid sample must be at most 15 seconds old. A lost or invalid reading revokes the pending handover. Loxone must independently check its boiler temperature and the current sequence. A failed preheat blocks further preheat starts for five hours, including across service restarts. An unavailable controller page can trigger at most two additional read-only checks at ten-second intervals. A role, temperature setting, firmware or display mismatch stops the request. The dashboard identifies the failed check. Return the controller to its normal idle view and verify the expected baseline before the next scheduled attempt.

The additional numeric fields on the Loxone status endpoint are "manual_failed" (failed manual sequence, otherwise zero) and "retry_after" (remaining preheat cooldown in seconds). The controller must also latch the failure for the current charging window. Do not reset the sequence counter after a restart.

## Development

Run `python -B -m unittest discover -s core`. The plugin's **About and help** section includes configuration examples and hardware requirements.

## Version history

| Version | Changes |
| --- | --- |
| 1.3.1 | Fixed the controller address used for WebSocket checks at service startup. Added regression tests for initial configuration and environment overrides. |
| 1.3.0 | Added bounded baseline diagnostics, persisted preheat cooldown, fresh handover checks and manual failure feedback. |
| 1.2.3 | Added English and German dashboard translations and a saved language preference. |
| 1.2.2 | Updated the dashboard, heat pump illustration and icons with a lime and charcoal palette. |
| 1.2.1 | Added API token generation, Loxone examples and hardware compatibility help. |
| 1.2.0 | Introduced the Luxtronik dashboard with a hot water module, HTTPS settings and `GET /health`. |
| 1.1.1 | Added a five-minute window for the controller to finish heating after Extra switches off. |
| 1.1.0 | Added 52 °C manual hot water and 54 °C Legionella preheating with confirmed handover to Loxone. |
