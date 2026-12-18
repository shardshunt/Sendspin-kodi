#!/usr/bin/env python3
"""Build a GitHub Pages Kodi add-on repository from the checked-out release."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "build" / "kodi-repository"
ADDONS = ("repository.sendspin", "service.sendspin")


def archive_addon(addon_id: str, version: str, service_zip: Path | None = None) -> None:
    source = ROOT / addon_id
    destination = SITE / "repo" / "zips" / addon_id
    destination.mkdir(parents=True, exist_ok=True)
    archive_path = destination / f"{addon_id}-{version}.zip"
    if addon_id == "service.sendspin" and service_zip is not None:
        with zipfile.ZipFile(service_zip) as archive:
            names = set(archive.namelist())
            addon_metadata = f"{addon_id}/addon.xml"
            if addon_metadata not in names:
                raise SystemExit(f"Release ZIP is missing {addon_metadata}")
            metadata = ET.fromstring(archive.read(addon_metadata))
            if metadata.get("id") != addon_id or metadata.get("version") != version:
                raise SystemExit("Release ZIP add-on ID/version does not match the checked-out release metadata")
            for architecture in ("x86_64", "i386", "aarch64", "armv7"):
                backend = f"{addon_id}/resources/bin/{architecture}/sendspin-kodi-backend"
                if backend not in names:
                    raise SystemExit(f"Release ZIP is missing native backend {architecture}")
        shutil.copy2(service_zip, archive_path)
        return
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(source.rglob("*")):
            if (
                path.is_file()
                and "__pycache__" not in path.parts
                and path.suffix not in {".pyc", ".pyo"}
                and ".sync-conflict-" not in path.name
            ):
                archive.write(path, Path(addon_id) / path.relative_to(source))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--service-zip",
        type=Path,
        default=ROOT / "service.sendspin.zip",
        help="release ZIP containing the compiled native backends (default: ./service.sendspin.zip)",
    )
    args = parser.parse_args()
    if not args.service_zip.is_file():
        raise SystemExit(f"Missing {args.service_zip}; build or download the service.sendspin.zip release asset first")
    if SITE.exists():
        shutil.rmtree(SITE)
    addon_root = ET.Element("addons")
    for addon_id in ADDONS:
        addon_xml = ROOT / addon_id / "addon.xml"
        metadata = ET.parse(addon_xml).getroot()
        if metadata.get("id") != addon_id:
            raise SystemExit(f"{addon_xml} has an unexpected add-on id")
        version = metadata.get("version")
        if not version:
            raise SystemExit(f"{addon_xml} has no version")
        archive_addon(addon_id, version, args.service_zip)
        addon_root.append(metadata)

    catalog = SITE / "repo" / "zips" / "addons.xml"
    catalog.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(addon_root).write(catalog, encoding="UTF-8", xml_declaration=True)
    digest = hashlib.md5(catalog.read_bytes()).hexdigest()
    catalog.with_name("addons.xml.md5").write_text(digest, encoding="ascii")

    # Kodi's Install from zip file can install the repository add-on directly.
    shutil.copy2(
        SITE
        / "repo"
        / "zips"
        / "repository.sendspin"
        / f"repository.sendspin-{ET.parse(ROOT / 'repository.sendspin/addon.xml').getroot().get('version')}.zip",
        SITE / "repository.sendspin.zip",
    )
    (SITE / "index.html").write_text(
        '<!doctype html><html><head><meta charset="utf-8"><title>Sendspin Kodi Repository</title></head>'
        "<body><h1>Sendspin Kodi Repository</h1><p>Install the Kodi repository add-on:</p>"
        '<p><a href="repository.sendspin.zip">repository.sendspin.zip</a></p></body></html>\n',
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
