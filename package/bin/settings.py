"""Instance settings shared by the service, CLI and authenticated LoxBerry page."""

import ipaddress
import json
import os
import re
import secrets
import tempfile
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Settings:
    lux_host: str
    loxone_peer: str
    web_password: str = field(repr=False)
    installer_code: str = field(repr=False)
    api_token: str = field(repr=False)

    def validate(self):
        ipaddress.IPv4Address(self.lux_host)
        ipaddress.IPv4Address(self.loxone_peer)
        for value, pattern in ((self.web_password, r"[0-9]{6}"),
                               (self.installer_code, r"[0-9]{4}"),
                               (self.api_token, r"[A-Za-z0-9_-]{24,128}")):
            if not re.fullmatch(pattern, value):
                raise ValueError("Invalid credential format")
        return self

    @property
    def authorization(self):
        return ("Bearer " + self.api_token).encode("ascii")


def load(directory):
    snapshot = directory / "settings.json"
    if snapshot.is_file():
        return Settings(**json.loads(snapshot.read_text(encoding="ascii"))).validate()
    fields = ("lux-host", "loxone-peer", "lux-web-password", "lux-installer-code", "api-token")
    return Settings(*(directory.joinpath(name).read_text(encoding="ascii").strip() for name in fields)).validate()


def save(directory, settings):
    settings.validate()
    fd, name = tempfile.mkstemp(prefix=".settings-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            json.dump(asdict(settings), stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, directory / "settings.json")
    finally:
        if os.path.exists(name):
            os.unlink(name)


def generate_token():
    return secrets.token_urlsafe(32)
