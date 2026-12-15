"""The V3.92.3 local Luxtronik web interface and its physical display bridge."""

import base64
import hashlib
import json
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

import websocket


NORMAL = "Zugang: Benutzer"
INSTALLER = "Zugang: Installateur"
TEMPORARY_HYSTERESIS = 20
AUTOMATIC = 0
PARTY = 2
FIRMWARE = "V3.92.3"
PRESS = ((2, 0.13), (6, 0.24))

# Display regions checked on this German V3.92.3 controller.
REGIONS = {
    "standard_arrow": (145, 48, 160, 64),
    "nav_caption": (17, 55, 120, 64),
    "screen_title": (19, 0, 96, 9),
    "first_row": (19, 9, 125, 18),
    "second_row": (19, 18, 125, 27),
    "access_code_area": (17, 9, 145, 47),
    "save_mark": (49, 48, 67, 64),
    "back_arrow": (0, 48, 16, 64),
}
DISPLAY_STATES = {
    "standard": {
        "standard_arrow": "1f46ed21699948ee7adf4221a4a9acb9d48c074115c0e02f8310b0e669e1b0d6",
        "screen_title": "c28ed133eb47f8c8eef210697ef5ac95f56d214dac9e358f73e614f70ccee3fd"
    },
    "nav": {
        "nav_caption": "ad25a98f182be97c18a9c80a665920d6b2e6514df2dbdcc5853c16146fecee53"
    },
    "cursor": {
        "nav_caption": "8cf1ac8d9a3c54d0b144bc685ead352489d920deb6381a07307d08c6bdef7250"
    },
    "service": {
        "screen_title": "89dba7b78f0c5a62058ff7556875eafe1ec2b4b4482e7abb3934423b77dc1dfc",
        "first_row": "326e86f6da7c678a699e183e2aac6a256a7da686065e1eef8deb6199bfa6167e"
    },
    "selected": {
        "screen_title": "89dba7b78f0c5a62058ff7556875eafe1ec2b4b4482e7abb3934423b77dc1dfc",
        "second_row": "e75fedbf87aeb93e9ff117b68f6b68752d0c604388d4969c0ac6f6b513558b9c"
    },
    "settings": {
        "screen_title": "cb7389ac530eb25b417c3900d9bcacf6bfdeaa940cbbe0a5c5861745d61839c4",
        "first_row": "320018c852b1562c64f4a433c4477f2754a288b37591029e99c5f6cb961a6bdb"
    },
    "access": {
        "screen_title": "6017284a32eb5dc97f3f3b51cc5d67ec5c7a724bc3150b821f959cb78d1d303e",
        "access_code_area": "d70e83905518f1490c4f4046291fd9bdbd06992093e4153845cd0f62cb01a66e"
    },
    "save": {
        "screen_title": "6017284a32eb5dc97f3f3b51cc5d67ec5c7a724bc3150b821f959cb78d1d303e",
        "access_code_area": "c471eee4b32f993d1d13a69110d167ee11dca3153e034e22fc70b8efecb6f876",
        "save_mark": "ad2ed55242d59fc8b5fb1f2849a97195c222a3b6a8f7634ee7d2b1e2ab1aa964"
    },
    "saved": {
        "screen_title": "6017284a32eb5dc97f3f3b51cc5d67ec5c7a724bc3150b821f959cb78d1d303e",
        "access_code_area": "80b97c10bd39d5c830b73b95b03f55482a5bfa1913ff01dc80214d48956e4395",
        "nav_caption": "71d67b0fe781a77ca61a5fa4c7646fdb1b3a9741e581c2d242bc81fbe846ac32"
    },
    "settings_back": {
        "screen_title": "cb7389ac530eb25b417c3900d9bcacf6bfdeaa940cbbe0a5c5861745d61839c4",
        "back_arrow": "c0d40986a7db64d4f9c67d367ba4a60e99ae4c202e02a5a0cf9b4b49b5c2a832"
    },
    "service_back": {
        "screen_title": "89dba7b78f0c5a62058ff7556875eafe1ec2b4b4482e7abb3934423b77dc1dfc",
        "back_arrow": "c0d40986a7db64d4f9c67d367ba4a60e99ae4c202e02a5a0cf9b4b49b5c2a832"
    }
}


def items(obj, path=()):
    label = obj.get("name")
    path = (*path, label) if label else path
    yield obj, path
    for child in obj.get("items", ()):
        yield from items(child, path)


def item_at(doc, path):
    found = [item for item, where in items(doc) if where == path]
    if len(found) != 1:
        raise OSError("Luxtronik control not uniquely available")
    return found[0]


def field_id(item):
    ident = str(item.get("id", ""))
    if not re.fullmatch(r"(?:0[xX])?[0-9A-Fa-f]+", ident):
        raise OSError("Luxtronik control ID has an unexpected format")
    return ident


def role(nav):
    return next((p[-1] for _, p in items(nav) if p and p[-1] in {NORMAL, INSTALLER}), None)


class BaselineError(OSError):
    """Safe, stable diagnostics. Never return controller messages to clients."""

    def __init__(self, reason, transient=False):
        self.reason = reason
        self.transient = transient
        super().__init__(reason)


class WebSession:
    def __init__(self, connection, password):
        self.connection = connection
        self.connection.send("LOGIN;" + password)
        self.nav = self.receive()
        if self.nav.get("type") != "Navigation" or not role(self.nav):
            raise BaselineError("navigation_unverified")

    def receive(self):
        return json.loads(self.connection.recv())

    def page(self, path):
        self.connection.send("GET;" + field_id(item_at(self.nav, path)))
        answer = self.receive()
        if answer.get("type") != "Content":
            raise OSError("Luxtronik content unavailable")
        return answer

    def collect(self, seconds):
        deadline = time.monotonic() + seconds
        answers = []
        try:
            while time.monotonic() < deadline:
                self.connection.settimeout(max(0.02, deadline - time.monotonic()))
                try:
                    answers.append(self.receive())
                except websocket.WebSocketTimeoutException:
                    break
        finally:
            self.connection.settimeout(5)
        return answers

    def apply(self, item, value):
        if "raw" not in item or not int(item["min"]) <= int(value) <= int(item["max"]):
            raise OSError("Luxtronik value outside the confirmed control range")
        self.connection.send("SET;set_" + field_id(item) + ";" + str(value))
        answers = self.collect(0.35)
        if not any(a.get("type") == "Navigation" and role(a) == INSTALLER for a in answers):
            self.connection.send("SAVE;1")
            answers += self.collect(1.5)
        for answer in answers:
            if answer.get("type") == "Navigation" and role(answer):
                self.nav = answer

    def elevate(self, code):
        if role(self.nav) == INSTALLER:
            return
        page = self.page((NORMAL,))
        controls = [item for item, path in items(page) if path and path[-1] == "Passwort"]
        if len(controls) != 1 or controls[0].get("div") != 1:
            raise OSError("Expected one Luxtronik access-code control")
        self.apply(controls[0], code)
        if role(self.nav) != INSTALLER:
            raise OSError("Luxtronik installer role was not confirmed")

    def hysteresis(self):
        page = self.page(("Einstellungen", "Temperaturen"))
        return item_at(page, ("Temperaturen", "Hysterese WW"))

    def hot_water_mode(self):
        page = self.page(("Einstellungen", "Betriebsart"))
        field = item_at(page, ("Einstellungen", "Warmwasser"))
        options = field.get("options", {})
        if field.get("type") != "combo" or options.get("0") != "Automatik" or options.get("2") != "Party":
            raise OSError("Luxtronik operating-mode control was not recognised")
        return field

    def set_hysteresis(self, field, value):
        if field.get("div") != 10:
            raise OSError("Luxtronik hysteresis scale changed")
        self.apply(field, value)
        if int(self.hysteresis()["raw"]) != value:
            raise OSError("Luxtronik hysteresis readback differs")

    def set_hot_water_mode(self, field, value):
        self.apply(field, value)
        if int(self.hot_water_mode()["raw"]) != value:
            raise OSError("Luxtronik operating-mode readback differs")


class Display:
    def __init__(self, session):
        self.session = session
        info = session.page(("Fernsteuerung",))
        if not info.get("remote") or not info.get("id"):
            raise OSError("Luxtronik remote display unavailable")
        self.frame_id = info["id"]

    def verify(self, state, moves=()):
        for key, duration in moves:
            self.session.connection.send("MOVE;" + str(key))
            time.sleep(duration)
        if moves:
            self.session.collect(0.45)
        self.session.connection.send("REFRESH")
        frames = [field["value"]
                  for event in self.session.collect(0.65)
                  for field, _ in items(event)
                  if field.get("id") == self.frame_id and isinstance(field.get("value"), str)]
        if not frames:
            raise OSError("No Luxtronik display frame")
        pixels = base64.b64decode(frames[-1], validate=True)
        if len(pixels) != 1280:
            raise OSError("Unexpected Luxtronik display dimensions")
        for label, expected in DISPLAY_STATES[state].items():
            x0, y0, x1, y1 = REGIONS[label]
            bits = bytes((pixels[y // 8 * 160 + x] >> (y % 8)) & 1
                         for y in range(y0, y1) for x in range(x0, x1))
            if hashlib.sha256(bits).hexdigest() != expected:
                raise OSError("Luxtronik display is not at " + state)

    def return_to_user(self):
        # Verified screens for short presses only. A long press can reset the controller.
        self.verify("standard")
        self.verify("nav", PRESS)
        self.verify("cursor", ((0, 0.35),) * 5)
        self.verify("service", PRESS)
        self.verify("selected", ((0, 0.32),))
        self.verify("settings", PRESS)
        self.verify("access", PRESS)
        self.verify("save", ((0, 0.32),) * 4)
        self.verify("saved", PRESS)
        self.verify("settings_back", PRESS)
        self.verify("service_back", PRESS)
        self.verify("nav", PRESS)
        self.verify("standard", PRESS)


@dataclass(frozen=True)
class Installer:
    host: str
    web_password: str = field(repr=False)
    installer_code: str = field(repr=False)
    port: int = 8214

    @contextmanager
    def session(self):
        connection = None
        try:
            connection = websocket.create_connection(
                f"ws://{self.host}:{self.port}/", subprotocols=["Lux_WS"],
                origin=f"http://{self.host}", timeout=5)
            yield WebSession(connection, self.web_password)
        except (websocket.WebSocketException, ValueError, KeyError, TypeError):
            raise OSError("Luxtronik web request or state could not be verified") from None
        finally:
            if connection is not None:
                connection.close()

    def baseline(self):
        stage = "connection"
        try:
            with self.session() as session:
                if role(session.nav) != NORMAL:
                    raise BaselineError("installer_session_active")
                stage = "firmware"
                status = session.page(("Informationen", "Anlagenstatus"))
                version = next((f.get("value") for f, path in items(status)
                                if path and path[-1] == "Softwarestand"), "")
                if version != FIRMWARE:
                    raise BaselineError("firmware_unverified")
                stage = "hysteresis"
                field = session.hysteresis()
                shown = str(field.get("value", "")).strip()
                if not re.fullmatch(r"10(?:[.,]0+)?\s*K", shown):
                    raise BaselineError("hysteresis_mismatch")
                if "raw" in field and (str(field["raw"]) != "100" or field.get("div", 10) != 10):
                    raise BaselineError("hysteresis_mismatch")
                stage = "mode"
                mode = int(session.hot_water_mode()["raw"])
                if mode != AUTOMATIC:
                    raise BaselineError("automatic_mode_required")
                stage = "display"
                Display(session).verify("standard")
        except BaselineError:
            raise
        except (OSError, ValueError, TypeError, KeyError) as exc:
            if "not at standard" in str(exc):
                raise BaselineError("display_not_home") from None
            raise BaselineError("baseline_" + stage + "_unavailable", transient=True) from None
        return {"hysteresis": 100, "mode": mode}

    def prepare(self, original, record_intent):
        with self.session() as session:
            if role(session.nav) != NORMAL:
                raise OSError("Luxtronik data-access role changed during preparation")
            record_intent("role")
            session.elevate(self.installer_code)
            field = session.hysteresis()
            if int(field["raw"]) != original["hysteresis"]:
                raise OSError("Luxtronik hysteresis changed during preparation")
            record_intent("hysteresis")
            session.set_hysteresis(field, TEMPORARY_HYSTERESIS)
            field = session.hot_water_mode()
            if int(field["raw"]) != original["mode"]:
                raise OSError("Luxtronik operating mode changed during preparation")
            record_intent("operating_mode")
            session.set_hot_water_mode(field, PARTY)

    def restore_hysteresis(self, original):
        with self.session() as session:
            field = session.hysteresis()
            if field.get("value") != f"{original['hysteresis'] / 10:.1f} K":
                if field.get("value") != "2.0 K":
                    raise OSError("Luxtronik hysteresis changed outside the service")
                if role(session.nav) == NORMAL:
                    Display(session).verify("standard")
                    session.elevate(self.installer_code)
                    field = session.hysteresis()
                if int(field["raw"]) != TEMPORARY_HYSTERESIS:
                    raise OSError("Luxtronik hysteresis changed during restoration")
                session.set_hysteresis(field, original["hysteresis"])

    def restore_role(self):
        with self.session() as session:
            if role(session.nav) == NORMAL:
                return
            Display(session).return_to_user()
        with self.session() as session:
            if role(session.nav) != NORMAL:
                raise OSError("Luxtronik user role not restored")

    def restore_mode(self, original):
        with self.session() as session:
            field = session.hot_water_mode()
            if int(field["raw"]) == PARTY:
                session.set_hot_water_mode(field, original["mode"])
            elif int(field["raw"]) != original["mode"]:
                raise OSError("Luxtronik hot-water mode changed outside the service")
