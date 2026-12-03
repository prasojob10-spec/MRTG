"""
Launcher Pemanggil Cacti MRTG Graph Checker (Konsep identik dengan netconfig):
- Menarik paket ZIP (mrtg_bundle.zip) dari GitHub (Private dengan token / Public).
- Membuka paket langsung di memori sementara OS (Aman, tidak ada source code di htdocs).
- Memilih port kosong otomatis pada 0.0.0.0 agar tidak bentrok di PC Database bersama.
- Menyediakan akses lewat URL XAMPP Apache (http://<IP>/<folder>) maupun http://<IP>:<port>.
"""

from __future__ import annotations

import atexit
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

LAUNCHER_DIR = Path(__file__).resolve().parent
CONFIG_FILE = LAUNCHER_DIR / "launcher_config.json"
ACTIVE_PORT_FILE = LAUNCHER_DIR / ".active_port"

# Simpan konfigurasi database MySQL di luar htdocs agar aman dari akses HTTP luar
SAFE_USER_CONFIG_DIR = Path.home() / ".mrtg_cacti_checker"

REQUIRED_PACKAGES: list[tuple[str, str]] = [
    ("streamlit", "streamlit>=1.40.0"),
    ("pandas", "pandas"),
    ("openpyxl", "openpyxl"),
    ("requests", "requests"),
    ("bs4", "beautifulsoup4"),
    ("urllib3", "urllib3"),
    ("pymysql", "pymysql"),
]


def cleanup_legacy_htdocs_cache() -> None:
    """Bersihkan folder _runtime_app lama jika pernah ada di htdocs agar bebas source code."""
    old_cache = LAUNCHER_DIR / "_runtime_app"
    if old_cache.exists():
        shutil.rmtree(old_cache, ignore_errors=True)


def clear_active_port_file() -> None:
    try:
        if ACTIVE_PORT_FILE.exists():
            ACTIVE_PORT_FILE.unlink()
    except OSError:
        pass


def load_launcher_config() -> dict:
    default_cfg = {
        "github_repo": "prasojob10-spec/MRTG",
        "github_branch": "main",
        "github_token": "",
        "bundle_file": "mrtg_bundle.zip",
        "app_entry_file": "streamlit_app.py",
        "streamlit_port": "auto",
        "port_scan_start": 8512,
        "open_browser_on_start": False,
        "auto_install_dependencies": True,
    }
    if CONFIG_FILE.is_file():
        try:
            loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                default_cfg.update(loaded)
        except Exception as exc:
            print(f"[WARN] Gagal membaca launcher_config.json, memakai default: {exc}")
    else:
        CONFIG_FILE.write_text(json.dumps(default_cfg, indent=2), encoding="utf-8")
    return default_cfg


def ensure_dependencies() -> None:
    missing = [
        pip_spec
        for mod_name, pip_spec in REQUIRED_PACKAGES
        if importlib.util.find_spec(mod_name) is None
    ]
    if not missing:
        return
    print(f"[INFO] Memasang library Python yang dibutuhkan: {', '.join(missing)} ...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *missing])


def detect_lan_ip() -> str:
    """Mendeteksi alamat IP jaringan lokal (LAN) aktif pada PC Database."""
    for probe_host in ("8.8.8.8", "172.16.0.1", "10.0.0.1", "192.168.1.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect((probe_host, 80))
                ip = sock.getsockname()[0]
                if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                    return ip
        except OSError:
            continue
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def detect_htdocs_subpath() -> str:
    """Mendeteksi path relatif terhadap folder htdocs XAMPP (misal 'MRTG_checker' atau 'mrtg')."""
    parts = LAUNCHER_DIR.parts
    lower_parts = [p.lower() for p in parts]
    if "htdocs" in lower_parts:
        idx = lower_parts.index("htdocs")
        rel = "/".join(parts[idx + 1 :])
        if rel:
            return rel
    return LAUNCHER_DIR.name


def is_port_truly_free(port: int) -> bool:
    """Memastikan port benar-benar kosong di 0.0.0.0 / 127.0.0.1 / ::1 di Windows."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.25)
                if sock.connect_ex((host, port)) == 0:
                    return False
        except OSError:
            pass

    for family, host in (
        (socket.AF_INET, "0.0.0.0"),
        (socket.AF_INET, "127.0.0.1"),
        (socket.AF_INET6, "::1"),
    ):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                sock.bind((host, port))
        except OSError as exc:
            if family == socket.AF_INET6 and getattr(exc, "winerror", None) in (10047, 10049):
                continue
            return False

    return True


def pick_empty_port(cfg: dict) -> int:
    raw_pref = str(cfg.get("streamlit_port", "auto")).strip().lower()
    start_port = int(cfg.get("port_scan_start", 8512))

    if raw_pref.isdigit() and int(raw_pref) > 0:
        preferred = int(raw_pref)
        if is_port_truly_free(preferred):
            return preferred
        start_port = preferred + 1

    for candidate in range(start_port, start_port + 300):
        if is_port_truly_free(candidate):
            return candidate

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("0.0.0.0", 0))
        return int(sock.getsockname()[1])


def fetch_github_bytes(repo: str, branch: str, rel_path: str, token: str) -> bytes:
    clean_repo = repo.strip().strip("/")
    clean_path = rel_path.lstrip("/")
    clean_token = token.strip()

    if clean_token:
        url = f"https://api.github.com/repos/{clean_repo}/contents/{clean_path}?ref={branch}"
        headers = {
            "User-Agent": "MRTG-Bundle-Loader/3.0",
            "Accept": "application/vnd.github.raw+json",
            "Authorization": f"Bearer {clean_token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
    else:
        url = f"https://raw.githubusercontent.com/{clean_repo}/{branch}/{clean_path}"
        headers = {
            "User-Agent": "MRTG-Bundle-Loader/3.0",
            "Cache-Control": "no-cache",
        }

    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def load_bundle_to_temp_dir(cfg: dict, temp_root: Path) -> Path:
    repo = str(cfg.get("github_repo", "prasojob10-spec/MRTG")).strip()
    branch = str(cfg.get("github_branch", "main")).strip() or "main"
    token = str(cfg.get("github_token", "") or os.environ.get("GITHUB_TOKEN", "")).strip()
    bundle_name = str(cfg.get("bundle_file", "mrtg_bundle.zip")).strip()
    entry_name = str(cfg.get("app_entry_file", "streamlit_app.py")).strip()

    vis_label = "GitHub Private" if token else "GitHub"
    print(f"[1/3] Memanggil program dari {vis_label} ({repo})...")
    print(f"[INFO] Membuka paket ZIP di dalam repo: {bundle_name}")

    try:
        bundle_bytes = fetch_github_bytes(repo, branch, bundle_name, token=token)
        with zipfile.ZipFile(io.BytesIO(bundle_bytes), "r") as zf:
            zf.extractall(temp_root)
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and not token:
            raise RuntimeError(
                f"HTTP 404 dari GitHub ({repo}). Jika repo bersifat Private seperti netconfig, "
                f"isi 'github_token' pada '{CONFIG_FILE}'."
            ) from exc
        raise RuntimeError(f"HTTP {exc.code} saat menarik {bundle_name} dari GitHub.") from exc
    except Exception as exc:
        raise RuntimeError(f"Gagal memuat paket ZIP dari GitHub: {exc}") from exc

    app_path = temp_root / entry_name
    if not app_path.is_file():
        # Cari jika berada di dalam subfolder ZIP
        matches = list(temp_root.rglob(entry_name))
        if matches:
            app_path = matches[0]
        else:
            raise RuntimeError(f"File '{entry_name}' tidak ditemukan di dalam '{bundle_name}'.")

    print("[2/3] Program berhasil dimuat ke memori sementara (Aman, tidak ada source code di htdocs).")
    return app_path


def main() -> int:
    cleanup_legacy_htdocs_cache()
    atexit.register(clear_active_port_file)

    cfg = load_launcher_config()
    if cfg.get("auto_install_dependencies", True):
        try:
            ensure_dependencies()
        except Exception as exc:
            print(f"[WARN] Instalasi library otomatis: {exc}")

    SAFE_USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    # Gunakan direktori sementara di %TEMP% OS yang otomatis dihapus bersih saat aplikasi ditutup
    with tempfile.TemporaryDirectory(prefix="mrtg_mem_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        try:
            app_path = load_bundle_to_temp_dir(cfg, tmp_dir)
        except RuntimeError as exc:
            print(f"\n[ERROR] {exc}")
            input("\nTekan Enter untuk keluar...")
            return 1

        port = pick_empty_port(cfg)
        lan_ip = detect_lan_ip()
        web_subpath = detect_htdocs_subpath()

        try:
            ACTIVE_PORT_FILE.write_text(str(port), encoding="utf-8")
        except OSError:
            pass

        print(
            f"[3/3] Akses dari laptop ini    : http://localhost/{web_subpath}  atau  http://127.0.0.1:{port}"
        )
        print(
            f"      Akses dari jaringan lokal : http://{lan_ip}/{web_subpath}  atau  http://{lan_ip}:{port}"
        )
        print("      (Jangan tutup jendela ini selama aplikasi digunakan)")

        env = os.environ.copy()
        env["MRTG_CONFIG_DIR"] = str(SAFE_USER_CONFIG_DIR)
        env["MRTG_LAUNCHED_FROM_GITHUB"] = "1"

        headless_flag = "false" if cfg.get("open_browser_on_start", False) else "true"
        cmd = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(app_path),
            "--server.address",
            "0.0.0.0",
            "--server.port",
            str(port),
            "--server.headless",
            headless_flag,
        ]

        try:
            return subprocess.call(cmd, cwd=str(app_path.parent), env=env)
        except KeyboardInterrupt:
            return 0
        finally:
            clear_active_port_file()


if __name__ == "__main__":
    raise SystemExit(main())
