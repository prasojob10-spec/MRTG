"""
Skrip pembuat paket mrtg_bundle.zip untuk di-host di GitHub (seperti netconfig_bundle).
Berisi streamlit_app.py dan .streamlit/config.toml sehingga launcher di PC Database
cukup menarik 1 paket ZIP ke memori sementara tanpa menaruh source code di htdocs.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUNDLE_PATH = ROOT / "mrtg_bundle.zip"

FILES_TO_BUNDLE = [
    ("streamlit_app.py", ROOT / "streamlit_app.py"),
    (".streamlit/config.toml", ROOT / ".streamlit" / "config.toml"),
]


def build_bundle() -> Path:
    with zipfile.ZipFile(BUNDLE_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, src in FILES_TO_BUNDLE:
            if not src.is_file():
                raise FileNotFoundError(f"File wajib tidak ditemukan: {src}")
            zf.write(src, arcname=arcname)
    print(f"[+] Paket bundle berhasil dibuat: {BUNDLE_PATH} ({BUNDLE_PATH.stat().st_size} bytes)")
    return BUNDLE_PATH


if __name__ == "__main__":
    build_bundle()
