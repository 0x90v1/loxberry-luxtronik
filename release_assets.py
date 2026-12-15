"""Build release assets and verify exactly what ships, including both Python wheels."""
import configparser
import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import build_plugin as builder

ROOT = Path(__file__).resolve().parent
REPO = "https://github.com/0x90v1/loxberry-luxtronik"
OUT = ROOT / "dist"


def check(condition, name):
    if not condition:
        raise ValueError(name)


def main():
    cfg = configparser.ConfigParser()
    cfg.read(ROOT / "package/plugin.cfg")
    version = cfg["PLUGIN"]["VERSION"]
    check(re.fullmatch(r"\d+\.\d+\.\d+", version), "Expected a stable release version")
    tag = "v" + version
    if len(sys.argv) > 1:
        check(sys.argv[1] == tag, "Version mismatch")
    check(cfg["AUTOUPDATE"]["RELEASECFG"] == REPO + "/releases/latest/download/release.cfg", "Update channel")
    check(cfg["AUTOUPDATE"].getboolean("AUTOMATIC_UPDATES"), "Update flag")
    check(cfg["PLUGIN"]["FOLDER"] == cfg["PLUGIN"]["NAME"] == "luxwarmwasser", "Plugin identity")
    check(cfg["AUTHOR"]["NAME"] == "0x90v1" and
          cfg["AUTHOR"]["EMAIL"] == "loxberry-warmwasser@example.invalid", "Package author identity")
    builder.build()
    installer = ROOT / f"loxberry-luxtronik-warmwasser-{version}.zip"
    expected = set(builder.PLUGIN_FILES) | {"bin/" + n for n in builder.CORE_FILES}
    expected |= {"bin/LICENSE", "bin/THIRD_PARTY.md", "webfrontend/htmlauth/heat-pump.jpg"}
    expected |= {f"icons/icon_{s}.png" for s in (16, 32, 48, 64, 128, 256)}
    expected |= {f"bin/vendor/websocket_client-{v}-py3-none-any.whl" for v in builder.WHEEL_SHA256}
    with zipfile.ZipFile(installer) as z:
        check(set(z.namelist()) == expected and len(z.namelist()) == len(expected), "Unexpected archive contents")
        check(z.testzip() is None, "Archive damaged")
        for f in z.infolist():
            name, data = f.filename, z.read(f)
            if name.endswith((".sh", ".cgi")):
                check(f.external_attr >> 16 & 0o111 and b"\r" not in data, "Hook permissions or line endings")
            if name.endswith((".py", ".cgi")):
                compile(data, name, "exec")
            if name.endswith(".whl"):
                version_key = name.split("-")[1]
                check(hashlib.sha256(data).hexdigest() == builder.WHEEL_SHA256[version_key], "Wheel hash")
                with zipfile.ZipFile(io.BytesIO(data)) as whl:
                    check(any(n.endswith("/licenses/LICENSE") for n in whl.namelist()), "Missing wheel license")
            elif not name.endswith((".png", ".jpg")):
                check(not re.search(rb"(?i)(?:\b10\.\d+\.\d+\.|\b192\.168\.|\b172\.(?:1[6-9]|2\d|3[01])\.|"
                                    rb"BEGIN [A-Z ]*PRIVATE KEY|Bearer [A-Za-z0-9_-]{22,}|[A-Z]:\\Users\\)", data),
                      "Local data found in " + name)
    OUT.mkdir(exist_ok=True)
    (OUT / installer.name).write_bytes(installer.read_bytes())
    demo = OUT / f"luxtronik-loxone-examples-{version}.zip"
    with zipfile.ZipFile(demo, "w") as z:
        for name in ("Luxtronik-demo.Loxone", "VI_Luxtronik.xml", "VO_Luxtronik.xml", "README.md"):
            data = (ROOT / "examples" / name).read_bytes()
            if name.endswith((".xml", ".Loxone")):
                root = ET.fromstring(data)
                if name.endswith(".xml"):
                    check(root.get("Address", "").startswith("http://loxberry.invalid:8074"), "Demo host")
                else:
                    check(all(c.get("Type") in {"Document", "Program", "LoxLIVE", "Page", "Formula", "Text"}
                              for c in root.iter("C")), "Unexpected project objects")
            builder.add(z, name, data)
    feed = OUT / "release.cfg"
    feed.write_bytes((f"[AUTOUPDATE]\nVERSION={version}\nARCHIVEURL={REPO}/releases/download/{tag}/{installer.name}\n"
                      f"INFOURL={REPO}/releases/tag/{tag}\n").encode())
    files = [OUT / installer.name, demo, feed]
    check(set(OUT.iterdir()) <= set(files) | {OUT / "SHA256SUMS"}, "Use a clean dist directory")
    (OUT / "SHA256SUMS").write_bytes("".join(
        f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files).encode())
    print("Verified", tag, "installer, wheels, examples and release feed")


if __name__ == "__main__":
    main()
