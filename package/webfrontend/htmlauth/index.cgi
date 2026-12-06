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
COOKIE_PATH = "/admin/plugins/" + FOLDER + "/"
PHASES = {
    "idle": "Bereit", "queued": "Anforderung eingereiht", "preparing": "Regler wird vorbereitet",
    "confirming": "Wartet auf den Verdichter", "heating": "Warmwasserladung läuft",
    "ending": "Ladeende wird geprüft", "ready": "Abgeschlossen", "failed": "Anforderung fehlgeschlagen",
}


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


def authorized_form(form):
    host = os.getenv("HTTP_HOST", "")
    origin = os.getenv("HTTP_ORIGIN", "")
    if not secure_admin() or not host or origin != "https://" + host:
        return False
    try:
        jar = SimpleCookie(os.getenv("HTTP_COOKIE", ""))
        supplied = form.get("csrf", [""])[0]
        return COOKIE in jar and hmac.compare_digest(supplied.encode(), jar[COOKIE].value.encode())
    except CookieError:
        return False


def change(current):
    if not secure_admin():
        return 403, "Einstellungen benötigen einen angemeldeten HTTPS-Zugang."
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
        return 400, "Die Formulardaten sind ungültig."
    if not authorized_form(form):
        return 403, "Die Anfrage gehört zu keiner gültigen Sitzung. Bitte Seite neu laden."
    if current is None:
        return 409, "Für die Ersteinrichtung bitte das Einrichtungsskript ausführen."
    status = api("/loxone/status")
    if status is None or status.get("busy") != 0:
        return 409, "Während eines laufenden oder ungeklärten Warmwasserlaufs können die Einstellungen nicht geändert werden."
    fields = {name: values[0].strip() for name, values in form.items() if name != "csrf"}
    for name in ("web_password", "installer_code", "api_token"):
        fields[name] = fields[name] or getattr(current, name)
    try:
        save(CONFIG, Settings(**fields))
    except ValueError:
        return 400, "Adressen oder Zugangsdaten haben ein ungültiges Format."
    except OSError:
        return 500, "Einstellungen konnten nicht gespeichert werden."
    return 303, ""


def warm_water(data):
    if not data:
        return "<p>Der Dienst ist derzeit nicht erreichbar.</p>"
    phase = PHASES.get(data.get("phase"), "Unbekannt")
    temp = data.get("hot_water_c")
    age = data.get("sample_age_seconds")
    measurement = "Kein Messwert" if type(temp) not in (int, float) else f"{temp:.1f} °C"
    if type(age) in (int, float) and age > 15:
        measurement += " (letzte Messung)"
    values = [("Status", phase), ("Speichertemperatur", measurement),
              ("Verdichter für Warmwasser bestätigt", "Ja" if data.get("compressor_confirmed") else "Nein"),
              ("Elektroboiler-Freigabe", "Aktiv" if data.get("handover_ready") else "Inaktiv")]
    if data.get("phase") == "failed":
        values.append(("Fehlercode", str(data.get("reason", ""))[:100]))
    return "<dl>" + "".join(f"<div><dt>{label}</dt><dd>{html.escape(value)}</dd></div>" for label, value in values) + "</dl>"


def form(current, csrf):
    if current is None:
        script = HOME / "bin" / "plugins" / FOLDER / "configure.py"
        return f"<p>Ersteinrichtung per SSH als LoxBerry-Dienstbenutzer.</p><pre>sudo -u loxberry /usr/bin/python3 {html.escape(str(script))}</pre>"
    if not csrf:
        return '<p>Zum Ändern der Zugangsdaten die <a id="https-page" href="">HTTPS-Seite</a> mit deinem LoxBerry-Webzugang öffnen.</p>'
    return f"""<form method="post" action="index.cgi">
<input type="hidden" name="csrf" value="{html.escape(csrf)}">
<label>Wärmepumpe IPv4<input name="lux_host" value="{html.escape(current.lux_host)}" required></label>
<label>Loxone Miniserver IPv4<input name="loxone_peer" value="{html.escape(current.loxone_peer)}" required></label>
<p>Leere Passwortfelder behalten den gespeicherten Wert. Änderungen werden im Leerlauf übernommen.</p>
<label>Luxtronik-Webkennwort<input name="web_password" type="password" autocomplete="new-password" inputmode="numeric" maxlength="6" pattern="[0-9]{{6}}"></label>
<label>Luxtronik-Installateurcode<input name="installer_code" type="password" autocomplete="new-password" inputmode="numeric" maxlength="4" pattern="[0-9]{{4}}"></label>
<div class="token-field">
<label>Loxone-API-Token<input id="api-token" name="api_token" type="password" autocomplete="new-password" minlength="24" maxlength="128"></label>
<div class="actions">
<button type="button" id="generate-token">Token generieren</button>
<button type="button" id="show-token" disabled>Anzeigen</button>
<button type="button" id="copy-token" disabled>Kopieren</button>
</div>
<p id="token-notice" role="status"></p>
<p>Bei einem Tokenwechsel auch den Autorisierungsheader in Loxone aktualisieren.</p>
</div>
<button type="submit">Einstellungen speichern</button>
</form>"""


def help_content(base_url):
    return f"""<section id="hilfe"><h2>Beschreibung und Hilfe</h2>
<p>Luxtronik verbindet Loxone mit der Wärmepumpe. Das Warmwasser-Modul startet die Ladung
und prüft Verdichterbetrieb, Temperatur und Ladeende. Modbus allein bildet die benötigte Reglerfolge
für einen zuverlässigen Start nicht vollständig ab. Das Plugin ergänzt sie über das Luxtronik-Webinterface.</p>
<details>
<summary>Getestete Modelle und Voraussetzungen</summary>
<p>Getestet mit alpha innotec <strong>LWCV 122R3</strong>. Der Regler meldet <strong>LW 12</strong>,
<strong>Luxtronik 2.1</strong>, Kennung <strong>CMD_9</strong> und Firmware <strong>V3.92.3</strong>.</p>
<p>Die getestete Anlage nutzt Warmwasser-Automatik, 10 K Hysterese und ein Extra-Profil von 54 °C.
Erforderlich sind Modbus TCP (502), das Luxtronik-Webinterface mit WebSocket (8214) und passende
Zugangsdaten. Die Warmwassersteuerung ist für die getestete Firmware freigegeben.
Andere Modelle und Firmwarestände benötigen eine eigene Prüfung.</p>
</details>
<details id="loxone-beispiele">
<summary>Loxone einrichten und Beispielaufrufe</summary>
<p>Lege einen virtuellen HTTP-Ausgang mit Basisadresse <code>{base_url}</code> an.
Setze bei den Ausgangsbefehlen für Ein und Aus die Methode <code>POST</code> und den Header
<code>Authorization: Bearer &lt;TOKEN&gt;</code>.</p>
<table><thead><tr><th>Funktion</th><th>Pfad</th><th>POST-Inhalt</th></tr></thead>
<tbody>
<tr><td>Manuell bis 52 °C</td><td><code>/loxone/manual</code></td><td><code>{{"sequence":"42"}}</code></td></tr>
<tr><td>Legionellen-Vorwärmung bis 54 °C</td><td><code>/loxone/legionella</code></td><td><code>{{"sequence":"43"}}</code></td></tr>
<tr><td>Lauf abbrechen</td><td>Pfad des laufenden Modus</td><td><code>{{"sequence":"0"}}</code></td></tr>
</tbody></table>
<p>Für jeden neuen Lauf eine neue positive Laufnummer senden. Bei einem analogen Ausgangsbefehl
den Wert mit <code>{{"sequence":"&lt;v.0&gt;"}}</code> einsetzen. Wiederholungen derselben
Laufnummer starten keine weitere Ladung.</p>
<p>Für die Rückmeldung einen virtuellen HTTP-Eingang auf <code>{base_url}/loxone/status</code> anlegen.
Zum Auslesen der Felder in Loxone die Befehlserkennung <code>"phase":&#92;v</code>, <code>"busy":&#92;v</code>,
<code>"manual_done":&#92;v</code>, <code>"legionella_ready":&#92;v</code> und
<code>"legionella_failed":&#92;v</code> verwenden.</p>
<p><code>busy=1</code> bedeutet belegt. <code>manual_done</code> meldet das Ende mit der jeweiligen
Laufnummer. <code>phase=50</code> bedeutet Erfolg, <code>phase=90</code> Fehler. Für die Freigabe
des Elektroboilers muss <code>legionella_ready</code> zur aktuellen Laufnummer passen und der
Boilerfühler mindestens 54 °C gültig melden. Der Elektroboiler wird weiterhin in Loxone gesteuert.</p>
</details>
</section>"""


def main():
    if os.getenv("REQUEST_METHOD") == "GET" and os.getenv("QUERY_STRING") == "api=health":
        health = api("/health")
        if health != {"status": "ok"}:
            print("Status: 503 Service Unavailable")
        print("Cache-Control: no-store")
        print("Content-Type: application/json\n")
        print(json.dumps({"status": "ok" if health == {"status": "ok"} else "unavailable"}))
        return
    try:
        current = load(CONFIG)
    except (OSError, ValueError, TypeError):
        current = None
    status, message = change(current) if os.getenv("REQUEST_METHOD") == "POST" else (200, "")
    print("Cache-Control: no-store")
    print("X-Content-Type-Options: nosniff")
    print("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; script-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
    if status == 303:
        print("Status: 303 See Other")
        print("Location: index.cgi?saved=1\n")
        return
    if status != 200:
        print(f"Status: {status} Request failed")
    csrf = secrets.token_urlsafe(32) if secure_admin() and current is not None else ""
    if csrf:
        print(f"Set-Cookie: {COOKIE}={csrf}; Path={COOKIE_PATH}; Secure; HttpOnly; SameSite=Strict")
    print("Content-Type: text/html; charset=utf-8\n")
    saved = os.getenv("QUERY_STRING") == "saved=1"
    notice = html.escape(message or ("Einstellungen gespeichert." if saved else ""))
    settings_html = form(current, csrf)
    host = os.getenv("HTTP_HOST", "").split(":")[0]
    base_url = "http://LOXBERRY:8074"
    if host and all(character.isalnum() or character in ".-" for character in host):
        base_url = f"http://{html.escape(host)}:8074"
        settings_html = settings_html.replace('id="https-page" href=""',
                                              f'href="https://{html.escape(host)}{COOKIE_PATH}index.cgi"')
    settings_script = '<script src="settings.js" defer></script>' if csrf else ''
    print(f"""<!doctype html><html lang="de-CH"><meta charset="utf-8">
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
</style><main>
<header><div><h1>Luxtronik</h1><p>Wärmepumpe und Loxone verbinden</p></div>
<img src="heat-pump.jpg" alt="Illustration einer Wärmepumpe"></header>
<section><h2>Warmwasser</h2>
<p><strong>52 °C</strong> manuell · <strong>54 °C</strong> Legionellen-Vorwärmung</p>{warm_water(api("/status"))}</section>
<section><h2>API</h2><p><code>GET /health</code> auf Port <code>8074</code> prüft, ob der Dienst erreichbar ist.</p>
<p><a href="index.cgi?api=health">API-Erreichbarkeit prüfen</a></p></section>
<section><h2>Einstellungen</h2>{f'<p role="status">{notice}</p>' if notice else ''}{settings_html}</section>
{help_content(base_url)}
</main></html>""")


if __name__ == "__main__":
    main()
