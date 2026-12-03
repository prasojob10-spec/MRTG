"""
Launcher Pemanggil Aplikasi Cacti MRTG Graph Checker untuk PC Database.
Konsep kerja (seperti netconfig):
1. File utama aplikasi disimpan di GitHub.
2. Di PC Database cukup jalankan file launcher ini (via Start_MRTG_GUI.bat).
3. Launcher otomatis mengecek dependency Python, menarik kode terbaru dari GitHub
   (via Raw GitHub URL atau git pull), menjaga konfigurasi MySQL lokal tetap aman,
   lalu menjalankan GUI Streamlit.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

LAUNCHER_DIR = Path(__file__).resolve().parent
CONFIG_FILE = LAUNCHER_DIR / "launcher_config.json"
RUNTIME_DIR = LAUNCHER_DIR / "_runtime_app"

REQUIRED_PACKAGES: list[tuple[str, str]] = [
    ("streamlit", "streamlit>=1.40.0"),
    ("pandas", "pandas"),
    ("openpyxl", "openpyxl"),
    ("requests", "requests"),
    ("bs4", "beautifulsoup4"),
    ("urllib3", "urllib3"),
    ("pymysql", "pymysql"),
]


def load_launcher_config() -> dict:
    default_cfg = {
        "github_repo": "prasojob10-spec/MRTG",
        "github_branch": "main",
        "github_token": "",
        "app_entry_file": "streamlit_app.py",
        "theme_config_file": ".streamlit/config.toml",
        "streamlit_port": 8501,
        "allow_lan_access": False,
        "auto_install_dependencies": True,
    }
    if CONFIG_FILE.is_file():
        try:
            loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                default_cfg.update(loaded)
        except Exception as exc:
            print(f"[!] Gagal membaca launcher_config.json, memakai default: {exc}")
    else:
        CONFIG_FILE.write_text(json.dumps(default_cfg, indent=2), encoding="utf-8")
    return default_cfg


def ensure_dependencies() -> None:
    missing: list[str] = []
    for mod_name, pip_spec in REQUIRED_PACKAGES:
        if importlib.util.find_spec(mod_name) is None:
            missing.append(pip_spec)

    if not missing:
        return

    print(f"[+] Memasang library Python yang dibutuhkan: {', '.join(missing)} ...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])
    print("[+] Seluruh library siap.\n")


def build_raw_github_url(repo: str, branch: str, rel_path: str) -> str:
    clean_repo = repo.strip().strip("/")
    clean_path = rel_path.lstrip("/")
    return f"https://raw.githubusercontent.com/{clean_repo}/{branch}/{clean_path}"


def download_from_github(url: str, dest: Path, token: str = "") -> bool:
    headers = {
        "User-Agent": "MRTG-Checker-Launcher/2.0",
        "Cache-Control": "no-cache",
    }
    if token.strip():
        headers["Authorization"] = f"token {token.strip()}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            content = resp.read()
        if not content:
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return True
    except urllib.error.HTTPError as exc:
        print(f"[-] HTTP {exc.code} saat mengunduh {url}")
        return False
    except Exception as exc:
        print(f"[-] Gagal mengunduh dari GitHub ({url}): {exc}")
        return False


def try_git_pull_if_repo(target_dir: Path) -> bool:
    if (target_dir / ".git").exists() and shutil.which("git"):
        print(f"[+] Mendeteksi repositori Git di '{target_dir}', menjalankan git pull...")
        res = subprocess.run(
            ["git", "pull"],
            cwd=target_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            print(f"[+] Git pull selesai: {res.stdout.strip()}")
            return True
        print(f"[!] Git pull gagal: {res.stderr.strip()}")
    return False


def resolve_app_script(cfg: dict) -> Path:
    repo = str(cfg.get("github_repo", "")).strip()
    branch = str(cfg.get("github_branch", "main")).strip() or "main"
    token = str(cfg.get("github_token", "")).strip()
    entry_rel = str(cfg.get("app_entry_file", "streamlit_app.py")).strip()
    theme_rel = str(cfg.get("theme_config_file", ".streamlit/config.toml")).strip()

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    cached_entry = RUNTIME_DIR / entry_rel
    cached_theme = RUNTIME_DIR / theme_rel

    # 1. Jika dijalankan di dalam clone repo Git, coba git pull terlebih dahulu
    repo_root_candidate = LAUNCHER_DIR.parent
    if try_git_pull_if_repo(LAUNCHER_DIR) and (LAUNCHER_DIR / entry_rel).is_file():
        return LAUNCHER_DIR / entry_rel
    if try_git_pull_if_repo(repo_root_candidate) and (repo_root_candidate / entry_rel).is_file():
        return repo_root_candidate / entry_rel

    # 2. Tarik file terbaru langsung via Raw GitHub URL
    repo_configured = bool(repo) and "USERNAME_GITHUB" not in repo
    if repo_configured:
        raw_app_url = build_raw_github_url(repo, branch, entry_rel)
        print(f"[+] Menarik aplikasi terbaru dari GitHub: {raw_app_url}")
        if download_from_github(raw_app_url, cached_entry, token=token):
            print("[+] Berhasil memperbarui streamlit_app.py dari GitHub.")
            if theme_rel:
                raw_theme_url = build_raw_github_url(repo, branch, theme_rel)
                download_from_github(raw_theme_url, cached_theme, token=token)
            return cached_entry
        print("[!] Gagal menarik versi baru dari GitHub, mencari cache lokal...")
    else:
        print(
            "[i] 'github_repo' di launcher_config.json belum diisi username/repo GitHub Anda.\n"
            "    Silakan sesuaikan 'github_repo' setelah kode di-upload ke GitHub."
        )

    # 3. Fallback ke cache terakhir di PC Database atau folder induk (mode uji lokal)
    if cached_entry.is_file():
        print(f"[+] Menggunakan cache aplikasi lokal: {cached_entry}")
        return cached_entry

    local_same_dir = LAUNCHER_DIR / entry_rel
    if local_same_dir.is_file():
        return local_same_dir

    local_parent_dir = repo_root_candidate / entry_rel
    if local_parent_dir.is_file():
        print(f"[+] Menggunakan file lokal untuk pengujian: {local_parent_dir}")
        return local_parent_dir

    raise FileNotFoundError(
        "File aplikasi streamlit_app.py tidak ditemukan baik dari GitHub maupun cache lokal.\n"
        f"Pastikan 'github_repo' pada '{CONFIG_FILE}' sudah benar dan koneksi internet aktif."
    )


def main() -> int:
    print("============================================================")
    print("   CACTI MRTG GRAPH CHECKER - PC DATABASE GITHUB LAUNCHER   ")
    print("============================================================\n")

    cfg = load_launcher_config()

    if cfg.get("auto_install_dependencies", True):
        try:
            ensure_dependencies()
        except Exception as exc:
            print(f"[!] Peringatan instalasi otomatis library: {exc}")

    try:
        app_path = resolve_app_script(cfg)
    except FileNotFoundError as exc:
        print(f"\n[ERROR] {exc}")
        input("\nTekan Enter untuk keluar...")
        return 1

    port = int(cfg.get("streamlit_port", 8501))
    allow_lan = bool(cfg.get("allow_lan_access", False))

    env = os.environ.copy()
    # Simpan db_config.json tetap di folder Launcher PC Database
    env["MRTG_CONFIG_DIR"] = str(LAUNCHER_DIR)
    env["MRTG_LAUNCHED_FROM_GITHUB"] = "1"

    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(app_path),
        "--server.port",
        str(port),
    ]
    if allow_lan:
        cmd.extend(["--server.address", "0.0.0.0"])

    print(f"\n[+] Menjalankan GUI pada port {port}...")
    print("[i] Biarkan jendela ini terbuka selama aplikasi digunakan. Tekan Ctrl+C untuk berhenti.\n")

    try:
        return subprocess.call(cmd, cwd=str(app_path.parent), env=env)
    except KeyboardInterrupt:
        print("\n[+] Aplikasi dihentikan oleh pengguna.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
