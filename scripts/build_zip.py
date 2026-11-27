"""Gera o zip de deploy para o Square Cloud com apenas os arquivos necessarios.

    python scripts/build_zip.py            -> dist/telegram-ofertas-deploy.zip
    python scripts/build_zip.py --com-config  (inclui squarecloud.app; so para o PRIMEIRO deploy)

Nunca inclui .env, banco de dados (data/) nem sessoes.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["main.py", "requirements.txt", "pyproject.toml", "poetry.lock"]
PACKAGE = "ofertas"
SKIP_SUFFIXES = {".pyc", ".db", ".session"}


def package_files() -> list[Path]:
    return sorted(
        p
        for p in (ROOT / PACKAGE).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix not in SKIP_SUFFIXES
    )


def build(with_config: bool = False) -> Path:
    out = ROOT / "dist" / "telegram-ofertas-deploy.zip"
    out.parent.mkdir(exist_ok=True)
    files = [ROOT / f for f in FILES] + package_files()
    if with_config:
        files.append(ROOT / "squarecloud.app")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, path.relative_to(ROOT).as_posix())
    return out


if __name__ == "__main__":
    zip_path = build(with_config="--com-config" in sys.argv)
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
    print(f"{zip_path} ({len(names)} arquivos)")
    for name in names:
        print("  ", name)
