#!/usr/bin/python3
"""Authenticated LoxBerry overview and instance settings."""

import hmac
import html
import json
import os
import secrets
import sys
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs
from urllib.request import ProxyHandler, build_opener


HERE = Path(__file__).resolve()
FOLDER = HERE.parent.name
HOME = HERE.parents[4]
CONFIG = HOME / "config" / "plugins" / FOLDER
sys.path.insert(0, str(HOME / "bin" / "plugins" / FOLDER))
from settings import Settings, load, save

COOKIE = "luxtronik_settings"
LANG_COOKIE = "luxtronik_language"
COOKIE_PATH = "/admin/plugins/" + FOLDER + "/"
LANGS = {"en": "en", "de": "de-CH"}
TEXT = {
    "language": ("Language", "Sprache"),
    "tagline": ("Connect your heat pump to Loxone", "Wärmepumpe und Loxone verbinden"),
    "illustration": ("Heat pump illustration", "Illustration einer Wärmepumpe"),
    "water": ("Hot water", "Warmwasser"),
    "manual": ("Manual", "Manuell"),
    "preheat": ("Legionella preheating", "Legionellen-Vorwärmung"),
    "health": ("Check API connectivity", "API-Erreichbarkeit prüfen"),
    "health_about": ("<code>GET /health</code> on port <code>8074</code> checks whether the service is reachable.",
                     "<code>GET /health</code> auf Port <code>8074</code> prüft, ob der Dienst erreichbar ist."),
    "settings": ("Settings", "Einstellungen"),
    "saved": ("Settings saved.", "Einstellungen gespeichert."),
    "secure_required": ("Sign in over HTTPS to change settings.",
                        "Einstellungen benötigen einen angemeldeten HTTPS-Zugang."),
    "form_invalid": ("The form data is invalid.", "Die Formulardaten sind ungültig."),
    "session_invalid": ("Your session could not be verified. Reload the page.",
                        "Die Anfrage gehört zu keiner gültigen Sitzung. Bitte Seite neu laden."),
    "setup_required": ("Run the setup script to configure the plugin.",
                       "Für die Ersteinrichtung bitte das Einrichtungsskript ausführen."),
    "busy": ("Settings can be changed once the current or unresolved hot water run ends.",
             "Während eines laufenden oder ungeklärten Warmwasserlaufs können die Einstellungen nicht geändert werden."),
    "values_invalid": ("An address or credential is in an invalid format.",
                       "Adressen oder Zugangsdaten haben ein ungültiges Format."),
    "save_failed": ("Settings could not be saved.", "Einstellungen konnten nicht gespeichert werden."),
    "unavailable": ("The service is currently unreachable.", "Der Dienst ist derzeit nicht erreichbar."),
    "sequence_no": ("Last request number", "Letzte Auftragsnummer"),
    "deliveries": ("Deliveries", "Zustellungen"),
    "request_history": ("Recent heat pump requests", "Letzte Aufträge an die Wärmepumpe"),
    "finish": ("Result", "Ergebnis"),
    "times": ("Request, compressor, end (UTC)", "Auftrag, Verdichter, Ende (UTC)"),
    "idle": ("Ready", "Bereit"),
    "queued": ("Request queued", "Anforderung eingereiht"),
    "preparing": ("Preparing the controller", "Regler wird vorbereitet"),
    "confirming": ("Waiting for the compressor", "Wartet auf den Verdichter"),
    "heating": ("Heating water", "Warmwasserladung läuft"),
    "ending": ("Checking whether heating has ended", "Ladeende wird geprüft"),
    "ready": ("Completed", "Abgeschlossen"),
    "failed": ("Request failed", "Anforderung fehlgeschlagen"),
    "unknown": ("Unknown", "Unbekannt"),
    "no_sample": ("No reading", "Kein Messwert"),
    "last_sample": ("last reading", "letzte Messung"),
    "temperature": ("Tank temperature", "Speichertemperatur"),
    "compressor": ("Compressor confirmed for hot water", "Verdichter für Warmwasser bestätigt"),
    "yes": ("Yes", "Ja"),
    "no": ("No", "Nein"),
    "diagnosis": ("Last baseline check", "Letzte Prüfung des Ausgangszustands"),
    "retry": ("Preheat retry delay (seconds)", "Wartezeit vor neuer Vorwärmung (Sekunden)"),
    "release_window": ("Poll every 10 seconds. A matching preheat release lasts up to five minutes while fresh controller checks pass. Verify the boiler sensor independently.",
                       "Alle 10 Sekunden abfragen. Die Freigabe für den passenden Auftrag gilt bei laufend bestätigten Reglerwerten höchstens fünf Minuten. Den Boilerfühler separat prüfen."),
    "handover": ("Electric heater handover", "Elektroboiler-Freigabe"),
    "active": ("Active", "Aktiv"),
    "inactive": ("Inactive", "Inaktiv"),
    "error": ("Error code", "Fehlercode"),
    "setup": ("Run initial setup over SSH as the LoxBerry service user.",
              "Ersteinrichtung per SSH als LoxBerry-Dienstbenutzer."),
    "https": ('To edit credentials, open the <a href="{url}">HTTPS page</a> and sign in to LoxBerry.',
              'Zum Ändern der Zugangsdaten die <a href="{url}">HTTPS-Seite</a> mit deinem LoxBerry-Webzugang öffnen.'),
    "heat_pump": ("Heat pump IPv4 address", "Wärmepumpe IPv4"),
    "miniserver": ("Loxone Miniserver IPv4 address", "Loxone Miniserver IPv4"),
    "empty_fields": ("Blank password fields retain their saved values. Changes apply when the service is idle.",
                     "Leere Passwortfelder behalten den gespeicherten Wert. Änderungen werden im Leerlauf übernommen."),
    "web_password": ("Luxtronik web password", "Luxtronik-Webkennwort"),
    "installer_code": ("Luxtronik installer code", "Luxtronik-Installateurcode"),
    "token": ("Loxone API token", "Loxone-API-Token"),
    "generate": ("Generate token", "Token generieren"),
    "show": ("Show", "Anzeigen"),
    "hide": ("Hide", "Ausblenden"),
    "copy": ("Copy", "Kopieren"),
    "generated": ("New token generated. It takes effect after you save the settings.",
                  "Neuer Token erzeugt. Erst beim Speichern wird er übernommen."),
    "copied": ("Token copied.", "Token kopiert."),
    "selected": ("Token selected. Use your copy shortcut to copy it.", "Token ausgewählt. Kopiere ihn mit deinem Tastenkürzel."),
    "rotate": ("Update the authorization header in Loxone after changing the token.",
               "Bei einem Tokenwechsel auch den Autorisierungsheader in Loxone aktualisieren."),
    "save": ("Save settings", "Einstellungen speichern"),
    "help": ("About and help", "Beschreibung und Hilfe"),
    "purpose": ("Luxtronik connects Loxone to the heat pump. The hot water module starts heating and checks compressor operation, temperature and the end of the cycle. The plugin combines Modbus with the Luxtronik web interface to run the full start sequence.",
                "Luxtronik verbindet Loxone mit der Wärmepumpe. Das Warmwasser-Modul startet die Ladung und prüft Verdichterbetrieb, Temperatur und Ladeende. Für die vollständige Startfolge verbindet das Plugin Modbus mit dem Luxtronik-Webinterface."),
    "models": ("Tested models and requirements", "Getestete Modelle und Voraussetzungen"),
    "compatibility": ("Tested with alpha innotec <strong>LWCV 122R3</strong>. The controller reports <strong>LW 12</strong>, <strong>Luxtronik 2.1</strong>, controller ID <strong>CMD_9</strong> and firmware <strong>V3.92.3</strong>.",
                      "Getestet mit alpha innotec <strong>LWCV 122R3</strong>. Der Regler meldet <strong>LW 12</strong>, <strong>Luxtronik 2.1</strong>, Kennung <strong>CMD_9</strong> und Firmware <strong>V3.92.3</strong>."),
    "prerequisites": ("The tested setup uses automatic hot water, 10 K hysteresis and a 54 °C Extra profile. It requires Modbus TCP (502), the Luxtronik WebSocket (8214) and controller credentials. Validate other models and firmware versions before use.",
                      "Die getestete Anlage nutzt Warmwasser-Automatik, 10 K Hysterese und ein Extra-Profil von 54 °C. Erforderlich sind Modbus TCP (502), das Luxtronik-Webinterface mit WebSocket (8214) und Reglerzugänge. Andere Modelle und Firmwarestände benötigen eine eigene Prüfung."),
    "examples": ("Loxone setup and example requests", "Loxone einrichten und Beispielaufrufe"),
    "virtual_output": ("Add a virtual HTTP output with base URL <code>{url}</code>. Set both the On and Off commands to <code>POST</code> with the header <code>Authorization: Bearer &lt;TOKEN&gt;</code>.",
                       "Lege einen virtuellen HTTP-Ausgang mit Basisadresse <code>{url}</code> an. Setze für Ein und Aus die Methode <code>POST</code> und den Header <code>Authorization: Bearer &lt;TOKEN&gt;</code>."),
    "function": ("Function", "Funktion"),
    "path": ("Path", "Pfad"),
    "body": ("POST body", "POST-Inhalt"),
    "manual_52": ("Manual water heating to 52 °C", "Manuell bis 52 °C"),
    "preheat_54": ("Legionella preheating to 54 °C", "Legionellen-Vorwärmung bis 54 °C"),
    "cancel": ("Cancel a run", "Lauf abbrechen"),
    "cancel_mode": ("Path of the active mode", "Pfad des laufenden Modus"),
    "sequence": ("Use a new positive sequence number for each run. For an analog output command, pass it as {value}. Repeating a sequence number does not start another run.",
                 "Für jeden neuen Lauf eine neue positive Laufnummer senden. Bei einem analogen Ausgangsbefehl den Wert mit {value} einsetzen. Wiederholungen derselben Laufnummer starten keine weitere Ladung."),
    "virtual_input": ("Add a virtual HTTP input at <code>{url}/loxone/status</code> to receive status updates. Read the fields with these Loxone command recognition patterns:",
                      "Für die Rückmeldung einen virtuellen HTTP-Eingang auf <code>{url}/loxone/status</code> anlegen. Die Felder mit diesen Loxone-Befehlserkennungen auslesen:"),
    "status_codes": ("<code>busy=1</code> means the service is busy. <code>manual_done</code> returns the finished run number. <code>phase=50</code> indicates success and <code>phase=90</code> indicates failure.",
                     "<code>busy=1</code> bedeutet belegt. <code>manual_done</code> meldet das Ende mit der jeweiligen Laufnummer. <code>phase=50</code> bedeutet Erfolg, <code>phase=90</code> Fehler."),
    "heater": ("Loxone can enable the electric heater when <code>legionella_ready</code> matches the current run number and the boiler sensor provides a valid reading of at least 54 °C. Loxone controls the electric heater.",
               "Die Freigabe des Elektroboilers verlangt die aktuelle Laufnummer in <code>legionella_ready</code> und einen gültigen Boilerfühlerwert ab 54 °C. Loxone steuert den Elektroboiler."),
}
PHASES = {"idle", "queued", "preparing", "confirming", "heating", "ending", "ready", "failed"}


def api(path):
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open("http://127.0.0.1:8074" + path, timeout=2) as response:
            data = json.loads(response.read(16384))
            return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def secure_admin():
    return os.getenv("HTTPS", "").lower() == "on" and bool(os.getenv("REMOTE_USER"))


def cookies():
    try:
        return SimpleCookie(os.getenv("HTTP_COOKIE", ""))
    except CookieError:
        return SimpleCookie()


def language(query, jar):
    selected = query.get("lang", [""])[0]
    if selected in LANGS:
        return selected, True
    stored = jar[LANG_COOKIE].value if LANG_COOKIE in jar else ""
    if stored in LANGS:
        return stored, False
    for option in os.getenv("HTTP_ACCEPT_LANGUAGE", "").split(","):
        tag, _, quality = option.strip().partition(";q=")
        primary = tag.lower().split("-")[0]
        try:
            if primary in LANGS and (not quality or float(quality) > 0):
                return primary, False
        except ValueError:
            continue
    return "en", False


def authorized_form(form, jar):
    host = os.getenv("HTTP_HOST", "")
    origin = os.getenv("HTTP_ORIGIN", "")
    if not secure_admin() or not host or origin != "https://" + host:
        return False
    supplied = form.get("csrf", [""])[0]
    return COOKIE in jar and hmac.compare_digest(supplied.encode(), jar[COOKIE].value.encode())


def change(current, jar):
    if not secure_admin():
        return 403, "secure_required"
    try:
        size = int(os.getenv("CONTENT_LENGTH", "0"))
        if not 1 <= size <= 4096 or os.getenv("CONTENT_TYPE") != "application/x-www-form-urlencoded":
            raise ValueError
        form = parse_qs(sys.stdin.buffer.read(size).decode("utf-8"), keep_blank_values=True,
                        strict_parsing=True, max_num_fields=6)
        if set(form) != {"csrf", "lux_host", "loxone_peer", "web_password", "installer_code", "api_token"}:
            raise ValueError
        if any(len(values) != 1 for values in form.values()):
            raise ValueError
    except (ValueError, UnicodeError):
        return 400, "form_invalid"
    if not authorized_form(form, jar):
        return 403, "session_invalid"
    if current is None:
        return 409, "setup_required"
    status = api("/loxone/status")
    if status is None or status.get("busy") != 0:
        return 409, "busy"
    fields = {name: values[0].strip() for name, values in form.items() if name != "csrf"}
    for name in ("web_password", "installer_code", "api_token"):
        fields[name] = fields[name] or getattr(current, name)
    try:
        save(CONFIG, Settings(**fields))
    except ValueError:
        return 400, "values_invalid"
    except OSError:
        return 500, "save_failed"
    return 303, ""


def warm_water(data, t):
    if not data:
        return f"<p>{t('unavailable')}</p>"
    phase = data.get("phase")
    temp = data.get("hot_water_c")
    age = data.get("sample_age_seconds")
    measurement = t("no_sample") if type(temp) not in (int, float) else f"{temp:.1f} °C"
    if type(age) in (int, float) and age > 15:
        measurement += f" ({t('last_sample')})"
    values = [("Status", t(phase if phase in PHASES else "unknown")),
              (t("temperature"), measurement),
              (t("compressor"), t("yes" if data.get("compressor_confirmed") else "no")),
              (t("handover"), t("active" if data.get("handover_ready") else "inactive"))]
    if data.get("sequence"):
        values.append((t("sequence_no"), str(data["sequence"])))
        if data.get("deliveries"):
            values.append((t("deliveries"), str(data["deliveries"])))
    if data.get("retry_after_seconds"):
        values.append((t("retry"), str(data["retry_after_seconds"])))
    if phase == "queued" and data.get("baseline_attempts"):
        values.append((t("diagnosis"), str(data.get("reason", ""))[:70]))
    if phase == "failed":
        values.append((t("error"), str(data.get("reason", ""))[:100]))
    from datetime import datetime, timezone
    rows = []
    for entry in reversed(data.get("recent_runs", [])[-10:]):
        def timestamp(key):
            stamp = entry.get(key)
            try:
                return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d %H:%M") if stamp else "?"
            except (ValueError, TypeError, OSError, OverflowError):
                return "?"
        when = " / ".join(timestamp(k) for k in ("requested_at", "compressor_started_at", "finished_at"))
        temp = entry.get("last_sample_c")
        measurement = f"{temp:.1f} °C" if type(temp) in (int, float) else "?"
        phase = entry.get("phase")
        result = t(phase if phase in PHASES else "unknown") + " (" + str(entry.get("reason", "?"))[:70] + ")"
        initial = entry.get("initial_temperature_c")
        if type(initial) in (int, float):
            measurement = f"{initial:.1f} °C → " + measurement
        cells = [when, str(entry.get("sequence", "?")), str(entry.get("deliveries", "?")), measurement, result]
        rows.append("<tr>" + "".join("<td>" + html.escape(value) + "</td>" for value in cells) + "</tr>")
    journal = ""
    if rows:
        head = "".join("<th>" + t(label) + "</th>" for label in ("times", "sequence_no", "deliveries", "temperature", "finish"))
        journal = ("<details><summary>" + t("request_history") + "</summary><table><thead><tr>" + head
                   + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></details>")
    return "<dl>" + "".join(f"<div><dt>{label}</dt><dd>{html.escape(value)}</dd></div>" for label, value in values) + "</dl>" + journal


def form(current, csrf, lang, https_url, t):
    if current is None:
        script = HOME / "bin" / "plugins" / FOLDER / "configure.py"
        return f"<p>{t('setup')}</p><pre>sudo -u loxberry /usr/bin/python3 {html.escape(str(script))}</pre>"
    if not csrf:
        return f"<p>{t('https').format(url=https_url)}</p>"
    strings = " ".join(f'data-{key}="{html.escape(t(key), quote=True)}"'
                       for key in ("show", "hide", "generated", "copied", "selected"))
    return f"""<form method="post" action="index.cgi?lang={lang}">
<input type="hidden" name="csrf" value="{html.escape(csrf)}">
<label>{t('heat_pump')}<input name="lux_host" value="{html.escape(current.lux_host)}" required></label>
<label>{t('miniserver')}<input name="loxone_peer" value="{html.escape(current.loxone_peer)}" required></label>
<p>{t('empty_fields')}</p>
<label>{t('web_password')}<input name="web_password" type="password" autocomplete="new-password" inputmode="numeric" maxlength="6" pattern="[0-9]{{6}}"></label>
<label>{t('installer_code')}<input name="installer_code" type="password" autocomplete="new-password" inputmode="numeric" maxlength="4" pattern="[0-9]{{4}}"></label>
<div class="token-field" id="token-field" {strings}>
<label>{t('token')}<input id="api-token" name="api_token" type="password" autocomplete="new-password" minlength="24" maxlength="128"></label>
<div class="actions">
<button type="button" id="generate-token">{t('generate')}</button>
<button type="button" id="show-token" disabled>{t('show')}</button>
<button type="button" id="copy-token" disabled>{t('copy')}</button>
</div>
<p id="token-notice" role="status"></p>
<p>{t('rotate')}</p>
</div>
<button type="submit">{t('save')}</button>
</form>"""


def help_content(base_url, t):
    placeholder = '<code>{"sequence":"&lt;v.0&gt;"}</code>'
    return f"""<section id="hilfe"><h2>{t('help')}</h2>
<p>{t('purpose')}</p>
<p>Luxtronik · 0x90v1 - Andreas K. · <a href="https://github.com/0x90v1/loxberry-luxtronik" rel="noreferrer">GitHub</a> · MIT</p>
<p>{t('release_window')}</p>
<details>
<summary>{t('models')}</summary>
<p>{t('compatibility')}</p>
<p>{t('prerequisites')}</p>
</details>
<details id="loxone-beispiele">
<summary>{t('examples')}</summary>
<p>{t('virtual_output').format(url=base_url)}</p>
<table><thead><tr><th>{t('function')}</th><th>{t('path')}</th><th>{t('body')}</th></tr></thead>
<tbody>
<tr><td>{t('manual_52')}</td><td><code>/loxone/manual</code></td><td><code>{{"sequence":"42"}}</code></td></tr>
<tr><td>{t('preheat_54')}</td><td><code>/loxone/legionella</code></td><td><code>{{"sequence":"43"}}</code></td></tr>
<tr><td>{t('cancel')}</td><td>{t('cancel_mode')}</td><td><code>{{"sequence":"0"}}</code></td></tr>
</tbody></table>
<p>{t('sequence').format(value=placeholder)}</p>
<p>{t('virtual_input').format(url=base_url)}
<code>"phase":&#92;v</code>, <code>"busy":&#92;v</code>, <code>"manual_done":&#92;v</code>,
<code>"delivery_api":&#92;v</code>, <code>"legionella_ack":&#92;v</code>, <code>"legionella_started":&#92;v</code>, <code>"legionella_no_start":&#92;v</code>, <code>"legionella_ready":&#92;v</code>, <code>"legionella_failed":&#92;v</code>.</p>
<code>"manual_failed":&#92;v</code>, <code>"retry_after":&#92;v</code>
<p>{t('status_codes')} {t('heater')}</p>
</details>
</section>"""


def language_links(lang, t):
    links = [f'<a lang="{choice}" hreflang="{choice}" href="?lang={choice}"'
             + (' aria-current="page"' if choice == lang else '') + f'>{label}</a>'
             for choice, label in (("en", "English"), ("de", "Deutsch"))]
    return f'<nav aria-label="{t("language")}">' + "".join(links) + "</nav>"


def main():
    method = os.getenv("REQUEST_METHOD", "GET")
    try:
        query = parse_qs(os.getenv("QUERY_STRING", ""), max_num_fields=12)
    except ValueError:
        query = {}
    if method == "GET" and query.get("api") == ["health"]:
        ok = api("/health") == {"status": "ok"}
        if not ok:
            print("Status: 503 Service Unavailable")
        print("Cache-Control: no-store")
        print("Content-Type: application/json\n")
        print(json.dumps({"status": "ok" if ok else "unavailable"}))
        return
    jar = cookies()
    lang, explicit = language(query, jar)

    def t(key):
        english, german = TEXT[key]
        return german if lang == "de" else english

    try:
        current = load(CONFIG)
    except (OSError, ValueError, TypeError):
        current = None
    status, message = change(current, jar) if method == "POST" else (200, "")
    print("Cache-Control: no-store")
    print("X-Content-Type-Options: nosniff")
    print("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; script-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
    if explicit:
        secure = "; Secure" if os.getenv("HTTPS", "").lower() == "on" else ""
        print(f"Set-Cookie: {LANG_COOKIE}={lang}; Path={COOKIE_PATH}; Max-Age=31536000; HttpOnly; SameSite=Lax{secure}")
    if status == 303:
        print("Status: 303 See Other")
        print(f"Location: index.cgi?lang={lang}&saved=1\n")
        return
    if status != 200:
        print(f"Status: {status} Request failed")
    csrf = secrets.token_urlsafe(32) if secure_admin() and current is not None else ""
    if csrf:
        print(f"Set-Cookie: {COOKIE}={csrf}; Path={COOKIE_PATH}; Secure; HttpOnly; SameSite=Strict")
    print("Content-Type: text/html; charset=utf-8\n")
    saved = query.get("saved") == ["1"]
    notice = html.escape(t(message) if message else t("saved") if saved else "")
    host = os.getenv("HTTP_HOST", "").split(":")[0]
    if not host or not all(character.isascii() and (character.isalnum() or character in ".-") for character in host):
        host = ""
    base_url = f"http://{host or 'LOXBERRY'}:8074"
    https_url = f"https://{host}{COOKIE_PATH}index.cgi?lang={lang}" if host else f"?lang={lang}"
    settings_html = form(current, csrf, lang, https_url, t)
    settings_script = '<script src="settings.js" defer></script>' if csrf else ''
    print(f"""<!doctype html><html lang="{LANGS[lang]}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Luxtronik</title>
{settings_script}
<style>
:root {{--lime:#a6ce00;--lime-light:#c2e93c;--ink:#232627;--muted:#50564b;--page:#f3f4ef;--card:#fff;--soft:#f2f6e7;--border:#dce1d3;--link:#3d5900}}
* {{box-sizing:border-box}}
body {{margin:0;background:var(--page);color:var(--ink);font:16px/1.55 system-ui,sans-serif}}
main {{max-width:58rem;margin:2.4rem auto;padding:0 1rem}}
header,section {{background:var(--card);border:1px solid var(--border);border-radius:.8rem;padding:clamp(1rem,3vw,1.6rem);margin-bottom:1rem}}
header {{display:flex;gap:1rem;justify-content:space-between;align-items:center;background:var(--ink);color:white;border-color:var(--ink);border-top:5px solid var(--lime)}}
header img {{width:clamp(4.5rem,18vw,7.5rem);height:auto;border-radius:.5rem}}
header p {{color:#e3e7db}}
h1,h2,p {{margin:.35rem 0 .75rem}} h1 {{font-size:clamp(1.8rem,5vw,2.6rem);line-height:1.05}} h2 {{font-size:1.35rem}}
dl,form {{display:grid;grid-template-columns:repeat(auto-fit,minmax(13rem,1fr));gap:.8rem}}
dl div {{background:var(--soft);border-left:3px solid var(--lime);border-radius:.35rem;padding:.65rem}}
dt {{font-size:.84rem;color:var(--muted)}} dd {{margin:0;font-weight:650}}
form p {{grid-column:1/-1}} label {{display:grid;gap:.3rem}}
input,button {{font:inherit;padding:.55rem;border:1px solid #818777;border-radius:.4rem}}
input {{width:100%;color:var(--ink)}}
button {{align-self:end;cursor:pointer;background:var(--lime);color:var(--ink);border-color:transparent;font-weight:650}}
button:not(:disabled):hover {{background:var(--lime-light)}}
button:disabled {{opacity:.55;cursor:default}}
.token-field {{grid-column:1/-1}}
.actions {{display:flex;gap:.5rem;flex-wrap:wrap;margin:.6rem 0}}
.actions button:not(:first-child) {{background:var(--soft);border-color:var(--border)}}
:focus-visible {{outline:3px solid #496a00;outline-offset:3px}}
details {{border-top:1px solid var(--border);padding:.65rem 0}}
summary {{cursor:pointer;font-weight:650}}
table {{width:100%;border-collapse:collapse}}
td,th {{text-align:left;padding:.5rem;border-bottom:1px solid var(--border);overflow-wrap:anywhere}}
a {{color:var(--link);text-underline-offset:.16em}}
code,pre {{background:var(--soft);padding:.2rem .35rem;border-radius:.3rem}} pre {{overflow:auto}}
@media (max-width:30rem) {{main {{margin:1rem auto}} dl,form {{grid-template-columns:minmax(0,1fr)}} td,th {{padding:.35rem}}}}
nav {{display:flex;gap:.45rem;margin:0 0 1rem}}
nav a {{font-size:.85rem;color:#e3e7db;text-decoration:none;line-height:1.3;padding:.26rem .54rem;border:1px solid #737b69;border-radius:.35rem}}
nav a:hover {{color:white;border-color:var(--lime)}}
nav a[aria-current="page"] {{color:var(--ink);background:var(--lime);border-color:var(--lime);font-weight:650}}
nav a:focus-visible {{outline-color:var(--lime-light)}}
</style><main>
<header><div>{language_links(lang, t)}<h1>Luxtronik</h1><p>{t('tagline')}</p></div>
<img src="heat-pump.jpg" alt="{t('illustration')}"></header>
<section><h2>{t('water')}</h2>
<p><strong>52 °C</strong> {t('manual')} · <strong>54 °C</strong> {t('preheat')}</p>{warm_water(api("/status"), t)}</section>
<section><h2>API</h2><p>{t('health_about')}</p>
<p><a href="index.cgi?api=health">{t('health')}</a></p></section>
<section><h2>{t('settings')}</h2>{f'<p role="status">{notice}</p>' if notice else ''}{settings_html}</section>
{help_content(base_url, t)}
</main></html>""")


if __name__ == "__main__":
    main()
