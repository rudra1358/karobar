"""Vendor the two front-end libraries we use, from the npm registry, with checks.

- htmx.org 2.0.11 (BSD Zero Clause)  -> static/vendor/htmx-2.0.11.min.js
- lucide-static 1.94.0 (ISC)         -> static/icons/sprite.svg, only the icons in ICONS

Each tarball is checked against a pinned sha512 (the npm "integrity" value) before use.
Files are read from the archive by exact name; nothing else is extracted. The tarballs
stay in tools/.cache/ (git-ignored). static/vendor/VENDORED.md records the SHA-256 of
every file we ship.

Run (Windows):  uv run python tools/vendor_assets.py
To add an icon: add its Lucide name to ICONS, run the script, commit the new sprite.
"""

import base64
import hashlib
import io
import json
import tarfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "tools" / ".cache"
STATIC = ROOT / "static"

PACKAGES = {
    "htmx.org": {
        "version": "2.0.11",
        "integrity": (
            "sha512-Thx/WtpeOQqSrqBCw/A1cwGJGg4UrVa3+sW0GmrM3p4gJgO89ecH4qtbnyzDDWFvBTqjnIMCgELTNt636dtamA=="
        ),
    },
    "lucide-static": {
        "version": "1.94.0",
        "integrity": (
            "sha512-g/BZwgqPboPZwtf7CUJgHCK//zBBzVB4xbFRSBEgY6vad5fFY+YkgIWvRtsxQHnW8QM1WlAkrL/wD48xk8QmuQ=="
        ),
    },
}

# Lucide icon names (https://lucide.dev/icons). Keep this list short: each costs bytes.
ICONS = [
    "house",  # Home
    "package",  # Stock
    "clipboard-list",  # Purchases / Orders
    "square-check",  # Tasks
    "chart-column",  # Reports
    "users",  # Team
    "settings",  # Settings
    "menu",  # More
    "search",
    "x",  # close
    "arrow-left",  # back
    "chevron-right",
    "chevron-down",
    "check",
    "circle-check",  # status: done / received
    "triangle-alert",  # status: low / warning
    "circle-x",  # status: out of stock / error
    "info",
    "clock",  # status: pending / late
    "plus",
    "minus",
    "download",
    "languages",  # language switcher
    "list-filter",
    "truck",  # receive goods
    "log-out",
    "inbox",  # empty states
    # Phase 3: items and stock
    "warehouse",  # locations
    "ruler",  # units
    "folder",  # categories
    "package-plus",  # stock in
    "package-minus",  # stock out
    "clipboard-check",  # correct count
    "arrow-right-left",  # move between locations
    "undo-2",  # undo an entry
    "upload",  # import
    "file-spreadsheet",  # template, export
    # Phase 4: suppliers and purchasing
    "phone",  # call a supplier
    "message-circle",  # WhatsApp chat
    "share-2",  # share a purchase order
    "printer",  # print
    "file-text",  # PDF
    "send",  # send to supplier
    "wallet",  # payments
    "link",  # share link
    "ban",  # cancel an order
]

SVG_NS = "http://www.w3.org/2000/svg"


def fetch(name: str, version: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    tarball = CACHE / f"{name}-{version}.tgz"
    if not tarball.exists():
        url = f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz"
        with urllib.request.urlopen(url, timeout=60) as response:
            tarball.write_bytes(response.read())
    return tarball.read_bytes()


def check_integrity(name: str, data: bytes, expected: str) -> str:
    """The tarball must match both our pinned sha512 and the registry's published one."""
    actual = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    meta_url = f"https://registry.npmjs.org/{name}/{PACKAGES[name]['version']}"
    with urllib.request.urlopen(meta_url, timeout=60) as response:
        published = json.load(response)["dist"]["integrity"]
    if not (actual == expected == published):
        raise SystemExit(f"{name}: checksum mismatch. Do not use this file.")
    return actual


def read_member(archive: tarfile.TarFile, member_name: str) -> bytes:
    member = archive.getmember(member_name)
    if not member.isfile():
        raise SystemExit(f"{member_name} is not a regular file")
    handle = archive.extractfile(member)
    if handle is None:
        raise SystemExit(f"Could not read {member_name}")
    return handle.read()


def vendor_htmx(data: bytes) -> Path:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        js = read_member(archive, "package/dist/htmx.min.js")
    out = STATIC / "vendor" / f"htmx-{PACKAGES['htmx.org']['version']}.min.js"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(js)
    return out


def vendor_icons(data: bytes) -> Path:
    ET.register_namespace("", SVG_NS)
    sprite = ET.Element(f"{{{SVG_NS}}}svg", {"aria-hidden": "true"})
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for icon in ICONS:
            try:
                raw = read_member(archive, f"package/icons/{icon}.svg")
            except KeyError:
                raise SystemExit(f"Lucide has no icon named {icon!r}") from None
            # Lucide's own SVG files from a checksum-verified archive; the stdlib parser
            # does not resolve external entities.
            source = ET.fromstring(raw)  # noqa: S314
            symbol = ET.SubElement(
                sprite,
                f"{{{SVG_NS}}}symbol",
                {"id": f"i-{icon}", "viewBox": source.get("viewBox", "0 0 24 24")},
            )
            for child in source:
                symbol.append(child)
        # The ISC licence asks for its notice to travel with the icons.
        licence = read_member(archive, "package/LICENSE")
    (STATIC / "icons").mkdir(parents=True, exist_ok=True)
    (STATIC / "icons" / "LICENSE-lucide.txt").write_bytes(licence)
    out = STATIC / "icons" / "sprite.svg"
    ET.indent(sprite, space="")
    out.write_bytes(ET.tostring(sprite, encoding="utf-8", xml_declaration=False) + b"\n")
    return out


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    lines = [
        "# Vendored front-end files",
        "",
        "Generated by `tools/vendor_assets.py`. Do not edit the files by hand: change the",
        "script, run it, and commit the result. No CDN is used at runtime.",
        "",
        "| File | Source | Licence | npm integrity of the source tarball | SHA-256 of the file |",
        "|---|---|---|---|---|",
    ]
    outputs = [
        ("htmx.org", vendor_htmx, "0BSD"),
        ("lucide-static", vendor_icons, "ISC"),
    ]
    for name, build, licence in outputs:
        version = PACKAGES[name]["version"]
        data = fetch(name, version)
        integrity = check_integrity(name, data, PACKAGES[name]["integrity"])
        out = build(data)
        rel = out.relative_to(ROOT).as_posix()
        lines.append(
            f"| `{rel}` | {name}@{version} | {licence} | `{integrity}` | `{sha256(out)}` |"
        )
        print(f"{rel}  {out.stat().st_size / 1024:.1f} KB")
    lines += ["", f"Icons in the sprite ({len(ICONS)}): " + ", ".join(ICONS) + "."]
    (STATIC / "vendor" / "VENDORED.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
