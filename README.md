# Luxtronik for LoxBerry

[Download the installer](https://github.com/0x90v1/loxberry-luxtronik/releases/latest) · [Deutsche Anleitung](docs/DE.md) · [Loxone examples](examples/README.md) · [Support](https://github.com/0x90v1/loxberry-luxtronik/issues)

**0x90v1 - Andreas K.** · [MIT](LICENSE) · [Third-party software](THIRD_PARTY.md)

Start domestic hot water heating from Loxone. The plugin combines Modbus TCP and the Luxtronik web interface to run the controller sequence, verify compressor operation and restore temporary settings.

| Mode | What it does |
| --- | --- |
| Manual hot water | Heats water to 52 °C with the heat pump. |
| Legionella preheating | Heats water to 54 °C. Once the heat pump completes its cycle, Loxone can enable the separate electric heater to reach 61 °C. |

**Tested hardware** is the Alpha innotec LWCV 122R3 with Luxtronik 2.1, device ID `LW 12`, controller ID `CMD_9` and firmware `V3.92.3`. Validate other combinations before use. The tested profile uses automatic hot water, 10 K hysteresis and a 54 °C Extra profile.

![English dashboard with synthetic readings](docs/dashboard-en.png)

## Compatibility

| Platform | Scope |
| --- | --- |
| LoxBerry 4, systemd, Python 3.9+ | Installer tested on 4.0.1.5 using an isolated filesystem, synthetic settings, loopback networking and a simulated systemd manager. |
| LWCV 122R3, Luxtronik 2.1, V3.92.3 | Reference profile with a German controller display. The five-minute handover is regression-tested offline. |
| Different hardware, language or firmware | Unverified. The controller checks may stop a request. |

The plugin temporarily changes controller settings and can start physical heating. Keep equipment safeguards active. The tank temperature alone does not establish hygienic effectiveness.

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

### Upgrading

From 1.3.1 install the new ZIP manually once. Since 1.4.0 the plugin advertises the stable feed through GitHub Releases. Review automatic update preferences in LoxBerry after installing. New installations may enable automatic stable updates by default. Use notifications instead if you need a supervised maintenance window.

Version 1.3.1 uses the saved controller address for both Modbus and WebSocket immediately after startup. After an upgrade, verify the address in Settings and keep the existing state file. The upgrade preserves the preheat cooldown when that file is retained.

LoxBerry needs access to the heat pump via Modbus TCP (502) and WebSocket (8214). Run one instance per controller. Before upgrading, wait for any active run to end and securely back up `config/plugins/luxwarmwasser` and `data/plugins/luxwarmwasser` with their file permissions. The LoxBerry installer can replace them. If the plugin ID changes, uninstall the previous instance before restoring the saved data to the new one.

## Connect Loxone

Try the [offline simulation and XML templates](examples/README.md) in a separate project. The release includes a dedicated examples ZIP. Replace placeholders locally. Never share a configured copy.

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

### Acknowledgements and delivery retries

Version 1.5.0 reports `delivery_api=1` in `GET /loxone/status`. Keep the current sequence across restarts. Treat a missing response as unknown. Check the following values against the same positive sequence.

| Signal | Meaning |
| --- | --- |
| `manual_ack` or `legionella_ack` | The service saved this request. A receipt alone never releases the electric heater. |
| `legionella_started` | Two compressor samples confirmed a domestic hot water start. This signal requires fresh data in the heating phase. Latch it for the current run only. |
| `legionella_ready` | The preheat completed and the handover is still valid. Check that the service is idle and the local sensor is valid and at least 54 °C. |
| `legionella_failed` and `legionella_no_start` | The first reports failure. The second identifies a missing Extra or compressor confirmation. Check the reason and respect `retry_after` before requesting a new run. |

If the first response goes missing, resend the same positive sequence to `POST /loxone/redeliver` using the same headers and body as the preheat command. For example, retry after 60 and 120 seconds and alert after 180 seconds. Zero on this endpoint has no effect. Zero on the original command still cancels the corresponding mode. A retry can deliver a missing request. It cannot restart an accepted run, extend its deadline or renew an expired handover. Stop retries on a matching receipt or failure. Check the actual state before acting on a timeout.

The local dashboard shows the last ten results. The service keeps up to 64 finished requests in its existing state file with UTC timestamps, temperatures, delivery count and outcome when available. Only loopback requests to `GET /status` include this history. Upgrading preserves the previous result where available. Older records can have missing fields.

## Recovery and handover

Poll both the status and the independent tank sensor every ten seconds where possible. The default heating limit is two hours or the controller's shorter Extra duration. The separate handover window opens after preheating ends. The service rechecks the controller for up to five minutes. A restart closes a pending handover. Loxone must latch a valid permit only once for the current run and clear it at the cutoff, on cancellation, on sensor failure or on timeout. A valid sample must be at most 15 seconds old. A lost or invalid reading revokes the pending handover. Loxone must independently check its boiler temperature and the current sequence. A failed preheat blocks further preheat starts for five hours, including across service restarts. An unavailable controller page can trigger at most two additional read-only checks at ten-second intervals. A role, temperature setting, firmware or display mismatch stops the request. The dashboard identifies the failed check. Return the controller to its normal idle view and verify the expected baseline before the next scheduled attempt.

The additional numeric fields on the Loxone status endpoint are "manual_failed" (failed manual sequence, otherwise zero) and "retry_after" (remaining preheat cooldown in seconds). The controller must also latch the failure for the current charging window. Do not reset the sequence counter after a restart.

## Development

Install websocket-client 1.9.0 on Python 3.9 or use `python -m pip install -r core/requirements.txt` on newer Python. Run `python -B -m unittest discover -s core`. Generate the installer, sample project, release feed and checksums in a clean checkout with `python -B release_assets.py`. See [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md). The plugin's **About and help** section includes configuration examples and hardware requirements.

## Version history

| Version | Changes |
| --- | --- |
| 1.5.0 | Added durable request receipts, duplicate-safe preheat retries, separate compressor confirmation, start failure reporting and a local run history. |
| 1.4.0 | Increased the checked handover window to five minutes, invalidated saved permits on restart and protected configuration during upgrades. Added the stable update channel, tested examples, bilingual guides and automated release checks. |
| 1.3.1 | Fixed the controller address used for WebSocket checks at service startup. Added regression tests for initial configuration and environment overrides. |
| 1.3.0 | Added bounded baseline diagnostics, persisted preheat cooldown, fresh handover checks and manual failure feedback. |
| 1.2.3 | Added English and German dashboard translations and a saved language preference. |
| 1.2.2 | Updated the dashboard, heat pump illustration and icons with a lime and charcoal palette. |
| 1.2.1 | Added API token generation, Loxone examples and hardware compatibility help. |
| 1.2.0 | Introduced the Luxtronik dashboard with a hot water module, HTTPS settings and `GET /health`. |
| 1.1.1 | Added a five-minute window for the controller to finish heating after Extra switches off. |
| 1.1.0 | Added 52 °C manual hot water and 54 °C Legionella preheating with confirmed handover to Loxone. |
