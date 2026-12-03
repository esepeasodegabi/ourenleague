#!/usr/bin/env python3
"""Copy selected liga scripts into the public repo's scripts/ folder.

Strips default portal emails. Never prints secrets. Does not touch git-askpass,
backups, state or the generated site.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ALLOW = [
    "config.json",
    "liga.py",
    "ocupa.py",
    "ocupa_template.html",
    "publish.sh",
    "scan_site.py",
    "sync_public_scripts.py",
    "template.html",
    "tv_fonts.css",
    "tv_template.html",
]

H4C_EMAIL_DEFAULT = re.compile(
    r'(H4C_EMAIL\s*=\s*os\.environ\.get\(\s*"H4C_EMAIL"\s*,\s*")[^"]*("\s*\))'
)
DEFAULT_EMAIL_ASSIGN = re.compile(r'(DEFAULT_EMAIL\s*=\s*")[^"]*(")')
LEFT_EMAIL_DEFAULT = re.compile(
    r'(H4C_EMAIL\s*=\s*os\.environ\.get\(\s*"H4C_EMAIL"\s*,\s*")([^"]+)(")'
)
LEFT_DEFAULT_EMAIL = re.compile(r'(DEFAULT_EMAIL\s*=\s*")([^"]+)(")')


def _needles() -> list[str]:
    out: list[str] = []
    env = (os.environ.get("H4C_EMAIL") or "").strip()
    if env:
        out.append(env)
    try:
        extract = Path("/workspace/h4c/extract.py").read_text(encoding="utf-8")
        m = re.search(r'^DEFAULT_EMAIL\s*=\s*"([^"]+)"', extract, re.M)
        if m and "@" in m.group(1):
            out.append(m.group(1).strip())
    except OSError:
        pass
    # Unique, stable
    seen = set()
    uniq = []
    for n in out:
        if n and n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def redact(text: str, needles: list[str]) -> str:
    for n in needles:
        text = text.replace(n, "")
    text = H4C_EMAIL_DEFAULT.sub(r"\1\2", text)
    text = DEFAULT_EMAIL_ASSIGN.sub(r"\1\2", text)
    return text


def sync(src_root: Path, dest_root: Path) -> list[str]:
    dest_root.mkdir(parents=True, exist_ok=True)
    needles = _needles()
    copied: list[str] = []
    for name in ALLOW:
        src = src_root / name
        if not src.is_file():
            continue
        dest = dest_root / name
        raw = src.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            dest.write_bytes(raw)
            copied.append(name)
            continue
        dest.write_text(redact(text, needles), encoding="utf-8")
        if src.stat().st_mode & 0o111:
            dest.chmod(dest.stat().st_mode | 0o111)
        copied.append(name)

    bad = []
    for name in copied:
        text = (dest_root / name).read_text(encoding="utf-8", errors="ignore")
        if LEFT_EMAIL_DEFAULT.search(text) or LEFT_DEFAULT_EMAIL.search(text):
            bad.append(name)
    if bad:
        print("No pude dejar sin email los scripts: " + ", ".join(bad), file=sys.stderr)
        raise SystemExit(1)
    return copied


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 2:
        print("Uso: sync_public_scripts.py <dir-origen> <dir-scripts-destino>", file=sys.stderr)
        return 2
    copied = sync(Path(args[0]), Path(args[1]))
    print("Scripts actualizados: " + ", ".join(copied))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
