#!/usr/bin/env python3
"""Fail if a generated site folder looks like it contains PII or secrets.

Scans index.html, data.json and image filenames only. Does not print file
snippets that might include secrets; reports pattern names and counts.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ALLOWED_FILES = {"index.html", "data.json", ".nojekyll"}
ALLOWED_DIRS = {".git", "img", "scripts", "ocupa", "liga-tv", "rentabilidad"}
OCUPA_FILES = {"index.html", "data.json"}
LIGA_TV_FILES = {"index.html"}
OCUPA_KEYS = {"generated_at", "timezone", "first", "last", "cancelled_excluded", "cols", "classes"}
PHOTO_NAME = re.compile(r"^[0-9a-f]{16,64}\.(?:jpg|jpeg|png|webp)$", re.I)
EMAIL = re.compile(r"(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b")
# Spanish mobiles / landlines and +34, avoiding long hex hashes.
PHONE = re.compile(r"(?<![0-9a-f])(?:\+34[\s\-]?)?(?:6|7|8|9)\d{2}[\s\-]?\d{3}[\s\-]?\d{3}(?![0-9a-f])")
UUID = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.I,
)
MONGO_ID_KEY = re.compile(
    r'(?i)"(?:id|fitboxer_id|fitboxerId|profile_id|owner_id|user_id|client_id|_id|referrerId)"\s*:\s*"?[0-9a-f]{24}"?'
)
SENSITIVE_KEYS = re.compile(
    r'(?i)"(?:email|e_mail|phone|telefono|teléfono|mobile|password|passwd|token|secret|api_key|authorization|dni|nif|iban)"\s*:'
)
TOKENISH = re.compile(r"\b(?:github_pat|ghp|gho|ghu|sk-live|eyJ)[A-Za-z0-9_\-]{8,}\b")
PORTAL_PROFILE = re.compile(r"brooklynfitzone\.com/resources/images/profiles/", re.I)
_LETTER = r"[^\W\d_]"  # Unicode letters, no digits or underscore
DISPLAY_NAME = re.compile(
    rf"^{_LETTER}+(?:\s+{_LETTER}+)*\s+{_LETTER}{{1,3}}\.$"
)



def iter_text_files(root: Path):
    for name in ("index.html", "data.json", "ocupa/index.html", "ocupa/data.json", "liga-tv/index.html"):
        path = root / name
        if path.is_file():
            yield path, path.read_text(encoding="utf-8")


def scan(root: Path) -> list[str]:
    issues: list[str] = []
    if not root.is_dir():
        return [f"no existe el directorio {root}"]

    unexpected = []
    for child in root.iterdir():
        if child.name in ALLOWED_FILES:
            continue
        if child.name in ALLOWED_DIRS and child.is_dir():
            continue
        unexpected.append(child.name)
    if unexpected:
        issues.append("archivos no permitidos: " + ", ".join(sorted(unexpected)))

    img_dir = root / "img"
    if img_dir.is_dir():
        bad_names = [p.name for p in img_dir.iterdir() if p.is_file() and not PHOTO_NAME.match(p.name)]
        if bad_names:
            issues.append(f"nombres de foto no opacos ({len(bad_names)})")

    ocupa = root / "ocupa"
    if ocupa.is_dir():
        extra = [p.name for p in ocupa.iterdir() if p.name not in OCUPA_FILES]
        if extra:
            issues.append("ocupa/ con archivos no permitidos: " + ", ".join(sorted(extra)))

    liga_tv = root / "liga-tv"
    if liga_tv.is_dir():
        extra = [p.name for p in liga_tv.iterdir() if p.name not in LIGA_TV_FILES]
        if extra:
            issues.append("liga-tv/ con archivos no permitidos: " + ", ".join(sorted(extra)))
        if not (liga_tv / "index.html").is_file():
            issues.append("liga-tv/ sin index.html")
        odata = ocupa / "data.json"
        if odata.is_file():
            try:
                od = json.loads(odata.read_text(encoding="utf-8"))
                if not isinstance(od, dict) or set(od) - OCUPA_KEYS:
                    issues.append("ocupa/data.json con claves inesperadas")
                elif any(
                    not isinstance(row, list) or len(row) != 4
                    or not isinstance(row[0], str)
                    or not all(v is None or isinstance(v, int) for v in row[1:])
                    for row in od.get("classes", [])
                ):
                    issues.append("ocupa/data.json con filas de formato inesperado (solo agregados)")
            except json.JSONDecodeError as exc:
                issues.append(f"ocupa/data.json no es JSON válido: {exc}")

    for path, text in iter_text_files(root):
        rel = str(path.relative_to(root))
        for label, rx in (
            ("email", EMAIL),
            ("teléfono", PHONE),
            ("uuid", UUID),
            ("id interno", MONGO_ID_KEY),
            ("clave sensible", SENSITIVE_KEYS),
            ("token", TOKENISH),
            ("url de perfil del portal", PORTAL_PROFILE),
        ):
            n = len(rx.findall(text))
            if n:
                issues.append(f"{rel}: {n} coincidencia(s) de {label}")

    data_path = root / "data.json"
    if data_path.is_file():
        try:
            data = json.loads(data_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            issues.append(f"data.json no es JSON válido: {exc}")
            return issues
        people = []
        if isinstance(data, dict):
            for key in ("rankings", "people", "ranking", "fitboxers", "items", "rows", "list"):
                if isinstance(data.get(key), list):
                    people = data[key]
                    break
        names = []
        if isinstance(people, list):
            for person in people:
                if isinstance(person, dict):
                    name = person.get("name") or person.get("display_name") or person.get("public_name")
                    if name:
                        names.append(str(name))
                    photo = person.get("photo") or person.get("avatar") or person.get("avatar_path")
                    if photo and not re.match(r"^img/[0-9a-f]{16,64}\.(?:jpg|jpeg|png|webp)$", str(photo), re.I):
                        if photo not in (None, "", False):
                            issues.append("ruta de foto no opaca")
                            break
        bad_names = [n for n in names if not DISPLAY_NAME.match(n.strip())]
        if bad_names:
            issues.append(f"nombres públicos con formato inesperado ({len(bad_names)})")

    return issues


def main() -> int:
    if len(sys.argv) != 2:
        print("uso: scan_site.py <directorio>", file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()
    issues = scan(root)
    if issues:
        print("Escaneo de privacidad fallido:", file=sys.stderr)
        for item in issues:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print(f"Escaneo de privacidad OK: {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
