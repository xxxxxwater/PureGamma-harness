"""Stage the published desktop downloads and verify their OCI layer descriptors."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path


def release_files(tag, assets):
    if not re.fullmatch(r"puregamma-harness-v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", tag):
        raise ValueError(f"Invalid desktop release tag: {tag}")
    by_name = {asset["name"]: asset for asset in assets}
    names = [f"{tag}-windows-x64.exe", f"{tag}-macos-x64.zip"]
    arm64 = f"{tag}-macos-arm64.zip"
    if arm64 in by_name:
        names.append(arm64)
    for name in names:
        if name not in by_name or by_name[name]["size"] <= 0:
            raise ValueError(f"Missing or empty release asset: {name}")
    return [by_name[name] for name in names]


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(tag, assets, directory):
    files = release_files(tag, assets)
    directory.mkdir()
    sums = []
    for asset in files:
        name = asset["name"]
        subprocess.run(["gh", "release", "download", tag, "--pattern", name, "--dir", directory], check=True)
        path = directory / name
        digest = sha256(path)
        if path.stat().st_size != asset["size"] or (
            asset.get("digest") and asset["digest"] != f"sha256:{digest}"
        ):
            raise ValueError(f"Downloaded asset differs from the release: {name}")
        sums.append(f"{digest}  {name}\n")
    (directory / "SHA256SUMS").write_text("".join(sums))


def verify(tag, assets, directory):
    expected = [asset["name"] for asset in release_files(tag, assets)] + ["SHA256SUMS"]
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest.get("artifactType") != "application/vnd.puregamma.harness.desktop.v1":
        raise ValueError("Unexpected OCI artifact type for the desktop package")
    layers = manifest["layers"]
    by_title = {layer["annotations"]["org.opencontainers.image.title"]: layer for layer in layers}
    if len(layers) != len(expected) or set(by_title) != set(expected):
        raise ValueError("OCI layer names differ from the release file list")
    media_types = {
        ".exe": "application/vnd.microsoft.portable-executable",
        ".zip": "application/zip",
        "": "text/plain",  # SHA256SUMS
    }
    for name in expected:
        path = directory / name
        layer = by_title[name]
        if layer.get("mediaType") != media_types[path.suffix]:
            raise ValueError(f"Wrong OCI layer media type: {name}")
        if layer["size"] != path.stat().st_size or layer["digest"] != "sha256:" + sha256(path):
            raise ValueError(f"OCI layer differs from the staged file: {name}")


if __name__ == "__main__":
    action, tag, release_json, directory = sys.argv[1:]
    assets = json.loads(Path(release_json).read_text())["assets"]
    {"download": download, "verify": verify}[action](tag, assets, Path(directory))
