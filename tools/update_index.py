#!/usr/bin/env python3
"""Rebuild the Kodi repository index served from the root of this git repository.

Layout (what Kodi expects with <datadir zip="true">):

    <addon id>/<addon id>-<version>.zip   one or more versions per add-on
    <addon id>/icon.png, resources/...    artwork shown in Kodi's add-on browser
    addons.xml, addons.xml.md5            index of the newest version of every add-on

This script:
  1. packages src/<repository add-on>/ into <id>/<id>-<version>.zip if that version
     is not built yet (plus a copy at the root for "Install from zip file");
  2. collects addon.xml from the newest zip of every add-on directory;
  3. writes addons.xml, addons.xml.md5 and index.html.

Add-on zips themselves are produced by each add-on's own publish script.
Run: python3 tools/update_index.py
"""
import hashlib
import html
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def version_key(version):
    """Sort key for Kodi-style versions like 1.0.10 or 2.1.0~beta1."""
    main, _, suffix = version.partition("~")
    nums = [int(p) if p.isdigit() else 0 for p in re.split(r"[.\-+]", main)]
    # a release sorts after its pre-releases (1.0.0~beta < 1.0.0)
    return nums, suffix == "", suffix


def build_source_addons():
    for src_dir in sorted(p for p in SRC.iterdir() if (p / "addon.xml").is_file()):
        root = ET.parse(src_dir / "addon.xml").getroot()
        addon_id, version = root.get("id"), root.get("version")
        out_dir = ROOT / addon_id
        out_dir.mkdir(exist_ok=True)
        zip_path = out_dir / f"{addon_id}-{version}.zip"
        if not zip_path.exists():
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for f in sorted(src_dir.rglob("*")):
                    if f.is_file():
                        zf.write(f, f"{addon_id}/{f.relative_to(src_dir)}")
            print(f"built {zip_path.relative_to(ROOT)}")
        for asset in ("icon.png", "fanart.jpg"):
            if (src_dir / asset).is_file():
                shutil.copy2(src_dir / asset, out_dir / asset)
        if root.find("extension[@point='xbmc.addon.repository']") is not None:
            # repository add-ons also live at the root for easy manual install
            for old in ROOT.glob(f"{addon_id}-*.zip"):
                old.unlink()
            shutil.copy2(zip_path, ROOT / zip_path.name)


def newest_zips():
    result = []
    for addon_dir in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        if addon_dir.name.startswith(".") or addon_dir.name in ("src", "tools"):
            continue
        prefix = addon_dir.name + "-"
        zips = [z for z in addon_dir.glob(prefix + "*.zip")]
        if not zips:
            continue
        result.append(max(zips, key=lambda z: version_key(z.name[len(prefix):-4])))
    return result


def main():
    build_source_addons()

    entries = []
    for zip_path in newest_zips():
        addon_id = zip_path.parent.name
        with zipfile.ZipFile(zip_path) as zf:
            text = zf.read(f"{addon_id}/addon.xml").decode("utf-8")
        root = ET.fromstring(text)
        if root.get("id") != addon_id:
            sys.exit(f"{zip_path}: addon.xml id {root.get('id')!r} does not match directory")
        if text.lstrip().startswith("<?xml"):
            text = text.split("?>", 1)[1]
        entries.append((root, text.strip()))

    addons_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n'
        + "\n\n".join(text for _, text in entries)
        + "\n</addons>\n"
    )
    (ROOT / "addons.xml").write_text(addons_xml, encoding="utf-8")
    (ROOT / "addons.xml.md5").write_text(
        hashlib.md5(addons_xml.encode("utf-8")).hexdigest(), encoding="utf-8"
    )

    repo_zips = sorted(ROOT.glob("repository.*.zip"))
    rows = "\n".join(
        f"<li>{html.escape(r.get('name'))} ({html.escape(r.get('id'))}) {html.escape(r.get('version'))}</li>"
        for r, _ in entries
    )
    links = "\n".join(
        f'<li><a href="{html.escape(z.name)}">{html.escape(z.name)}</a></li>' for z in repo_zips
    )
    (ROOT / "index.html").write_text(
        f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>vfilatov Kodi Repository</title></head>
<body>
<h1>vfilatov Kodi Repository</h1>
<p>In Kodi: Settings &rarr; File manager &rarr; Add source &rarr;
<code>https://vfilatov.github.io/kodi/</code>, then Add-ons &rarr; Install from zip file &rarr;
the repository zip below.</p>
<ul>
{links}
</ul>
<h2>Add-ons</h2>
<ul>
{rows}
</ul>
</body></html>
""",
        encoding="utf-8",
    )
    (ROOT / ".nojekyll").touch()
    for root, _ in entries:
        print(f"indexed {root.get('id')} {root.get('version')}")


if __name__ == "__main__":
    main()
