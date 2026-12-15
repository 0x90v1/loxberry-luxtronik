"""Build the public LoxBerry archive from the shared warm-water service."""

import configparser
import hashlib
import json
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
CORE = HERE / "core"
PLUGIN_FILES = (
    "plugin.cfg",
    "preinstall.sh",
    "preroot.sh",
    "preupgrade.sh",
    "postupgrade.sh",
    "postinstall.sh",
    "postroot.sh",
    "uninstall/uninstall.sh",
    "bin/launch.py",
    "bin/configure.py",
    "bin/settings.py",
    "webfrontend/htmlauth/index.cgi",
    "webfrontend/htmlauth/settings.js",
)
CORE_FILES = ("service.py", "installer.py")
WHEEL_SHA256 = {
    "1.9.0": "af248a825037ef591efbf6ed20cc5faa03d3b47b9e5a2230a529eeee1c1fc3ef",
    "1.9.2": "e1a673830a9c7bfa47b1cd3d5e4178f4c9651d80a4eab02c9c23a1c3ec6250ce",
}


def download(url, size_limit):
    req = Request(url, headers={"User-Agent": "Luxtronik-Warmwasser LoxBerry package builder"})
    with urlopen(req, timeout=15) as response:
        data = response.read(size_limit + 1)
    if len(data) > size_limit:
        raise ValueError("Unexpected package download size")
    return data


def wheel(version, expected):
    name = f"websocket_client-{version}-py3-none-any.whl"
    metadata = json.loads(download(f"https://pypi.org/pypi/websocket-client/{version}/json", 500_000))
    release = next(item for item in metadata["urls"] if item["filename"] == name)
    address = urlsplit(release["url"])
    if address.scheme != "https" or address.hostname != "files.pythonhosted.org":
        raise ValueError("Unexpected dependency download host")
    if release["yanked"] or release["digests"]["sha256"] != expected:
        raise ValueError("Dependency metadata differs from the pinned wheel")
    data = download(release["url"], 200_000)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Dependency wheel did not pass SHA-256 verification")
    return name, data


def add(archive, name, data):
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = ((0o100755 if name.endswith((".sh", ".cgi")) else 0o100644) << 16)
    archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def build():
    package = HERE / "package"
    cfg = configparser.ConfigParser()
    cfg.read(package / "plugin.cfg", encoding="utf-8")
    version = cfg["PLUGIN"]["VERSION"]
    if (CORE / "requirements.txt").read_text(encoding="utf-8").strip() != "websocket-client==1.9.2":
        raise ValueError("The Docker dependency pin changed. Review the LoxBerry wheel selection.")
    wheel_files = [wheel(v, digest) for v, digest in WHEEL_SHA256.items()]
    output = HERE / f"loxberry-luxtronik-warmwasser-{version}.zip"
    temp = output.with_suffix(".zip.tmp")
    try:
        with zipfile.ZipFile(temp, "w") as z:
            for name in ("LICENSE", "THIRD_PARTY.md"):
                add(z, "bin/" + name, (HERE / name).read_text(encoding="utf-8").encode("utf-8"))
            for name in PLUGIN_FILES:
                add(z, name, (package / name).read_text(encoding="utf-8").encode("utf-8"))
            for image in sorted((package / "icons").glob("icon_*.png")):
                add(z, f"icons/{image.name}", image.read_bytes())
            photo = package / "webfrontend/htmlauth/heat-pump.jpg"
            add(z, "webfrontend/htmlauth/heat-pump.jpg", photo.read_bytes())
            for name in CORE_FILES:
                add(z, f"bin/{name}", (CORE / name).read_bytes())
            for name, data in wheel_files:
                add(z, f"bin/vendor/{name}", data)
        temp.replace(output)
    finally:
        temp.unlink(missing_ok=True)
    print(output.name, hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    build()
