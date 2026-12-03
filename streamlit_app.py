from __future__ import annotations

import datetime
import io
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
import pandas as pd
import requests
import streamlit as st
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==============================================================================
# KONFIGURASI LOKAL & DEFAULT
# ==============================================================================
APP_VERSION = "2.0.0"
DEFAULT_CACTI_URL = "https://mrtg2.fiberstar.co.id/cacti"
DEFAULT_CACTI_USER = "noc"

# Direktori konfigurasi lokal di PC Database (tidak tertimpa saat tarik kode GitHub)
CONFIG_DIR = Path(os.environ.get("MRTG_CONFIG_DIR", Path(__file__).resolve().parent))
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
DB_CONFIG_PATH = CONFIG_DIR / "db_config.json"

DEFAULT_APP_CONFIG: dict[str, Any] = {
    "db_host": "127.0.0.1",
    "db_port": 3306,
    "db_user": "root",
    "db_password": "",
    "db_name": "mrtg_checker_db",
    "cacti_base_url": DEFAULT_CACTI_URL,
    "cacti_username": DEFAULT_CACTI_USER,
    "request_delay": 1.0,
}


def load_local_config() -> dict[str, Any]:
    cfg = DEFAULT_APP_CONFIG.copy()
    if DB_CONFIG_PATH.is_file():
        try:
            saved = json.loads(DB_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update(saved)
        except Exception:
            pass
    return cfg


def save_local_config(cfg: dict[str, Any]) -> None:
    DB_CONFIG_PATH.write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


# ==============================================================================
# ADAPTER DATABASE MYSQL / MARIADB (PyMySQL / MySQL-Connector)
# ==============================================================================
def detect_mysql_driver() -> str | None:
    try:
        import pymysql  # noqa: F401
        return "pymysql"
    except ImportError:
        pass
    try:
        import mysql.connector  # noqa: F401
        return "mysql.connector"
    except ImportError:
        return None


def open_mysql_connection(cfg: dict[str, Any], include_db: bool = True):
    driver = detect_mysql_driver()
    if driver == "pymysql":
        import pymysql
        kwargs: dict[str, Any] = {
            "host": cfg["db_host"],
            "port": int(cfg["db_port"]),
            "user": cfg["db_user"],
            "password": cfg["db_password"],
            "charset": "utf8mb4",
            "connect_timeout": 6,
            "autocommit": True,
            "cursorclass": pymysql.cursors.DictCursor,
        }
        if include_db and cfg.get("db_name"):
            kwargs["database"] = cfg["db_name"]
        return pymysql.connect(**kwargs), driver

    if driver == "mysql.connector":
        import mysql.connector
        kwargs = {
            "host": cfg["db_host"],
            "port": int(cfg["db_port"]),
            "user": cfg["db_user"],
            "password": cfg["db_password"],
            "connection_timeout": 6,
            "autocommit": True,
        }
        if include_db and cfg.get("db_name"):
            kwargs["database"] = cfg["db_name"]
        return mysql.connector.connect(**kwargs), driver

    raise RuntimeError(
        "Driver Python MySQL belum terpasang. Silakan pasang 'pymysql' di tab Pengaturan Database."
    )


def get_dict_cursor(conn, driver: str):
    if driver == "pymysql":
        return conn.cursor()
    return conn.cursor(dictionary=True)


def init_mysql_schema(cfg: dict[str, Any]) -> tuple[bool, str]:
    """Membuat database dan tabel secara otomatis jika belum tersedia."""
    db_name = str(cfg.get("db_name", "mrtg_checker_db")).strip()
    if not db_name.replace("_", "").isalnum():
        return False, "Nama database hanya boleh berisi huruf, angka, dan garis bawah (_)."

    try:
        conn, driver = open_mysql_connection(cfg, include_db=False)
        try:
            cur = get_dict_cursor(conn, driver)
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            cur.execute(f"USE `{db_name}`")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS `mrtg_customers` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `crt_code` VARCHAR(50) NOT NULL,
                    `wo_number` VARCHAR(50) DEFAULT NULL,
                    `customer_name` VARCHAR(255) DEFAULT NULL,
                    `site_description` VARCHAR(500) DEFAULT NULL,
                    `service_type` VARCHAR(100) DEFAULT NULL,
                    `bandwidth` VARCHAR(50) DEFAULT NULL,
                    `wo_start_time` VARCHAR(50) DEFAULT NULL,
                    `wo_end_time` VARCHAR(50) DEFAULT NULL,
                    `pic_engineer` VARCHAR(100) DEFAULT NULL,
                    `status_mrtg` VARCHAR(50) NOT NULL DEFAULT 'BELUM DICEK',
                    `error_detail` TEXT DEFAULT NULL,
                    `cacti_url` VARCHAR(255) DEFAULT NULL,
                    `checked_by` VARCHAR(100) DEFAULT NULL,
                    `last_checked_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    UNIQUE KEY `uk_crt_code` (`crt_code`),
                    KEY `idx_status_mrtg` (`status_mrtg`),
                    KEY `idx_wo_number` (`wo_number`),
                    KEY `idx_pic_engineer` (`pic_engineer`),
                    KEY `idx_last_checked_at` (`last_checked_at`)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS `mrtg_check_logs` (
                    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
                    `batch_id` VARCHAR(64) NOT NULL,
                    `source_name` VARCHAR(255) DEFAULT NULL,
                    `crt_code` VARCHAR(50) NOT NULL,
                    `wo_number` VARCHAR(50) DEFAULT NULL,
                    `customer_name` VARCHAR(255) DEFAULT NULL,
                    `status_mrtg` VARCHAR(50) NOT NULL,
                    `checked_by` VARCHAR(100) DEFAULT NULL,
                    `checked_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    KEY `idx_batch_id` (`batch_id`),
                    KEY `idx_log_crt_code` (`crt_code`),
                    KEY `idx_checked_at` (`checked_at`)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.close()
        finally:
            conn.close()
        return True, f"Database `{db_name}` dan seluruh tabel siap digunakan."
    except Exception as exc:
        return False, f"Gagal menginisialisasi database: {exc}"


def check_db_health(cfg: dict[str, Any]) -> tuple[bool, str]:
    driver = detect_mysql_driver()
    if not driver:
        return False, "Driver PyMySQL belum terpasang"
    try:
        conn, drv = open_mysql_connection(cfg, include_db=True)
        try:
            cur = get_dict_cursor(conn, drv)
            cur.execute("SELECT 1 AS ok")
            cur.fetchone()
            cur.execute("SHOW TABLES LIKE 'mrtg_customers'")
            has_table = cur.fetchone() is not None
            cur.close()
        finally:
            conn.close()
        if not has_table:
            return False, "Database terhubung, tetapi tabel belum diinisialisasi"
        return True, f"Terhubung ke MySQL ({cfg['db_host']}:{cfg['db_port']}/{cfg['db_name']})"
    except Exception as exc:
        return False, str(exc)


def save_results_to_mysql(
    cfg: dict[str, Any],
    records: list[dict[str, Any]],
    source_name: str,
    checked_by: str,
) -> tuple[bool, str, int]:
    """Menyimpan / memperbarui status master pelanggan (UPSERT) sekaligus mencatat log."""
    if not records:
        return False, "Tidak ada data untuk disimpan.", 0

    ok_init, msg_init = init_mysql_schema(cfg)
    if not ok_init:
        return False, msg_init, 0

    batch_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6].upper()
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    upsert_sql = """
        INSERT INTO `mrtg_customers` (
            `crt_code`, `wo_number`, `customer_name`, `site_description`,
            `service_type`, `bandwidth`, `wo_start_time`, `wo_end_time`,
            `pic_engineer`, `status_mrtg`, `error_detail`, `cacti_url`,
            `checked_by`, `last_checked_at`
        ) VALUES (
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s
        )
        ON DUPLICATE KEY UPDATE
            `wo_number` = COALESCE(NULLIF(VALUES(`wo_number`), ''), `wo_number`),
            `customer_name` = COALESCE(NULLIF(VALUES(`customer_name`), ''), `customer_name`),
            `site_description` = COALESCE(NULLIF(VALUES(`site_description`), ''), `site_description`),
            `service_type` = COALESCE(NULLIF(VALUES(`service_type`), ''), `service_type`),
            `bandwidth` = COALESCE(NULLIF(VALUES(`bandwidth`), ''), `bandwidth`),
            `wo_start_time` = COALESCE(NULLIF(VALUES(`wo_start_time`), ''), `wo_start_time`),
            `wo_end_time` = COALESCE(NULLIF(VALUES(`wo_end_time`), ''), `wo_end_time`),
            `pic_engineer` = COALESCE(NULLIF(VALUES(`pic_engineer`), ''), `pic_engineer`),
            `status_mrtg` = VALUES(`status_mrtg`),
            `error_detail` = VALUES(`error_detail`),
            `cacti_url` = VALUES(`cacti_url`),
            `checked_by` = VALUES(`checked_by`),
            `last_checked_at` = VALUES(`last_checked_at`)
    """

    log_sql = """
        INSERT INTO `mrtg_check_logs` (
            `batch_id`, `source_name`, `crt_code`, `wo_number`,
            `customer_name`, `status_mrtg`, `checked_by`, `checked_at`
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """

    def clean_val(val: Any) -> str | None:
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return None
        s = str(val).strip()
        return None if not s or s.lower() in {"nan", "none", "nat"} else s

    saved_count = 0
    try:
        conn, driver = open_mysql_connection(cfg, include_db=True)
        try:
            cur = get_dict_cursor(conn, driver)
            for row in records:
                crt = clean_val(row.get("crt_code"))
                if not crt:
                    continue
                status = clean_val(row.get("status_mrtg")) or "BELUM DICEK"
                wo = clean_val(row.get("wo_number"))
                cust = clean_val(row.get("customer_name"))

                cur.execute(
                    upsert_sql,
                    (
                        crt,
                        wo,
                        cust,
                        clean_val(row.get("site_description")),
                        clean_val(row.get("service_type")),
                        clean_val(row.get("bandwidth")),
                        clean_val(row.get("wo_start_time")),
                        clean_val(row.get("wo_end_time")),
                        clean_val(row.get("pic_engineer")),
                        status,
                        clean_val(row.get("error_detail")),
                        clean_val(row.get("cacti_url")),
                        checked_by,
                        now_str,
                    ),
                )
                cur.execute(
                    log_sql,
                    (batch_id, source_name, crt, wo, cust, status, checked_by, now_str),
                )
                saved_count += 1
            cur.close()
        finally:
            conn.close()
        return True, f"Berhasil menyimpan {saved_count} data ke MySQL (Batch `{batch_id}`).", saved_count
    except Exception as exc:
        return False, f"Gagal menyimpan ke MySQL: {exc}", saved_count


def fetch_customers_from_mysql(cfg: dict[str, Any]) -> pd.DataFrame:
    conn, driver = open_mysql_connection(cfg, include_db=True)
    try:
        cur = get_dict_cursor(conn, driver)
        cur.execute(
            """
            SELECT
                `id`, `crt_code`, `status_mrtg`, `wo_number`, `customer_name`,
                `site_description`, `service_type`, `bandwidth`, `pic_engineer`,
                `wo_start_time`, `wo_end_time`, `checked_by`, `last_checked_at`,
                `cacti_url`, `error_detail`
            FROM `mrtg_customers`
            ORDER BY `last_checked_at` DESC, `id` DESC
            """
        )
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()

    if not rows:
        return pd.DataFrame(
            columns=[
                "id", "crt_code", "status_mrtg", "wo_number", "customer_name",
                "site_description", "service_type", "bandwidth", "pic_engineer",
                "wo_start_time", "wo_end_time", "checked_by", "last_checked_at",
                "cacti_url", "error_detail",
            ]
        )
    return pd.DataFrame(rows)


def fetch_logs_from_mysql(cfg: dict[str, Any], limit: int = 500) -> pd.DataFrame:
    conn, driver = open_mysql_connection(cfg, include_db=True)
    try:
        cur = get_dict_cursor(conn, driver)
        cur.execute(
            """
            SELECT
                `batch_id`, `source_name`, `crt_code`, `wo_number`,
                `customer_name`, `status_mrtg`, `checked_by`, `checked_at`
            FROM `mrtg_check_logs`
            ORDER BY `checked_at` DESC, `id` DESC
            LIMIT %s
            """,
            (int(limit),),
        )
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()

    if not rows:
        return pd.DataFrame(
            columns=[
                "batch_id", "source_name", "crt_code", "wo_number",
                "customer_name", "status_mrtg", "checked_by", "checked_at",
            ]
        )
    return pd.DataFrame(rows)


def delete_customers_by_crt(cfg: dict[str, Any], crt_codes: list[str]) -> tuple[bool, str]:
    if not crt_codes:
        return False, "Tidak ada kode CRT yang dipilih."
    try:
        conn, driver = open_mysql_connection(cfg, include_db=True)
        try:
            cur = get_dict_cursor(conn, driver)
            placeholders = ", ".join(["%s"] * len(crt_codes))
            cur.execute(
                f"DELETE FROM `mrtg_customers` WHERE `crt_code` IN ({placeholders})",
                tuple(crt_codes),
            )
            cur.close()
        finally:
            conn.close()
        return True, f"Berhasil menghapus {len(crt_codes)} data pelanggan dari database."
    except Exception as exc:
        return False, f"Gagal menghapus data: {exc}"


def update_manual_status_by_crt(
    cfg: dict[str, Any],
    crt_codes: list[str],
    new_status: str,
    actor: str,
) -> tuple[bool, str]:
    if not crt_codes:
        return False, "Tidak ada kode CRT yang dipilih."
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        conn, driver = open_mysql_connection(cfg, include_db=True)
        try:
            cur = get_dict_cursor(conn, driver)
            placeholders = ", ".join(["%s"] * len(crt_codes))
            params = [new_status, actor, now_str, *crt_codes]
            cur.execute(
                f"""
                UPDATE `mrtg_customers`
                SET `status_mrtg` = %s, `checked_by` = %s, `last_checked_at` = %s
                WHERE `crt_code` IN ({placeholders})
                """,
                tuple(params),
            )
            cur.close()
        finally:
            conn.close()
        return True, f"Status {len(crt_codes)} data berhasil diubah menjadi {new_status}."
    except Exception as exc:
        return False, f"Gagal mengubah status: {exc}"


# ==============================================================================
# PARSER EXCEL PINTAR (MENDUKUNG FORMAT TANPA HEADER & DENGAN HEADER)
# ==============================================================================
def clean_cell_str(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    if isinstance(val, (datetime.datetime, pd.Timestamp)):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    s = str(val).strip()
    return "" if s.lower() in {"nan", "nat", "none"} else s


def parse_customer_excel(file_source: Any, deduplicate: bool = True) -> tuple[pd.DataFrame, str]:
    """
    Membaca file Excel pelanggan secara cerdas:
    - Otomatis mendeteksi kolom yang berisi kode 'CRT...'
    - Mendukung format export WO FiberStar 11 kolom tanpa header (seperti data_customer.xlsx)
    - Mendukung file Excel dengan baris judul kolom (header) maupun hanya 1 kolom CRT
    """
    raw_df = pd.read_excel(file_source, header=None)
    if raw_df.empty:
        raise ValueError("File Excel kosong.")

    crt_col_idx: int | None = None
    for col in raw_df.columns:
        col_vals = raw_df[col].dropna().astype(str).str.strip().str.upper()
        if (col_vals.str.startswith("CRT")).any():
            crt_col_idx = int(col)
            break

    if crt_col_idx is None:
        raise ValueError("Tidak ditemukan kolom yang berisi kode pelanggan berawalan 'CRT'.")

    # Cek apakah baris pertama adalah header atau langsung data CRT
    first_row_crt_val = clean_cell_str(raw_df.iloc[0, crt_col_idx]).upper()
    has_header = not first_row_crt_val.startswith("CRT")

    headers: dict[int, str] = {}
    start_row = 0
    if has_header:
        start_row = 1
        for col in raw_df.columns:
            headers[int(col)] = clean_cell_str(raw_df.iloc[0, col]).lower()

    data_df = raw_df.iloc[start_row:].reset_index(drop=True)

    # Deteksi kolom pendukung berdasarkan nama header atau pola data WO FiberStar
    wo_col = None
    cust_col = None
    site_col = None
    service_col = None
    bw_col = None
    start_col = None
    end_col = None
    pic_col = None

    for col in data_df.columns:
        c_idx = int(col)
        if c_idx == crt_col_idx:
            continue
        h_name = headers.get(c_idx, "")
        sample_vals = [clean_cell_str(v) for v in data_df[col].dropna().head(10).tolist()]
        upper_samples = [v.upper() for v in sample_vals if v]

        if wo_col is None and (
            "wo" in h_name or any(v.startswith("WO") and len(v) >= 8 for v in upper_samples)
        ):
            wo_col = c_idx
        elif bw_col is None and (
            "bandwidth" in h_name
            or "kapasitas" in h_name
            or "bw" == h_name
            or (
                upper_samples
                and all(
                    any(v.endswith(suf) for suf in ("M", "G", "K", "MBPS", "GBPS"))
                    and any(ch.isdigit() for ch in v)
                    for v in upper_samples[:5]
                )
            )
        ):
            bw_col = c_idx
        elif "customer" in h_name or "pelanggan" in h_name or "nama" in h_name:
            if cust_col is None:
                cust_col = c_idx
        elif "site" in h_name or "lokasi" in h_name or "deskripsi" in h_name or "aktivitas" in h_name:
            if site_col is None:
                site_col = c_idx
        elif "layanan" in h_name or "service" in h_name or "produk" in h_name:
            if service_col is None:
                service_col = c_idx
        elif "pic" in h_name or "engineer" in h_name or "user" in h_name:
            if pic_col is None:
                pic_col = c_idx

    # Fallback pola standar 11 kolom export WO FiberStar (tanpa header)
    if not has_header and raw_df.shape[1] >= 11 and crt_col_idx == 2:
        wo_col = wo_col if wo_col is not None else 1
        cust_col = cust_col if cust_col is not None else 3
        site_col = site_col if site_col is not None else 4
        service_col = service_col if service_col is not None else 5
        bw_col = bw_col if bw_col is not None else 6
        start_col = 7
        end_col = 8
        pic_col = 10

    parsed_rows: list[dict[str, Any]] = []
    seen_crts: set[str] = set()

    for _, row in data_df.iterrows():
        crt_val = clean_cell_str(row.iloc[crt_col_idx])
        if not crt_val or not crt_val.upper().startswith("CRT"):
            continue
        crt_norm = crt_val.upper()
        if deduplicate and crt_norm in seen_crts:
            continue
        seen_crts.add(crt_norm)

        parsed_rows.append(
            {
                "crt_code": crt_norm,
                "wo_number": clean_cell_str(row.iloc[wo_col]) if wo_col is not None else "",
                "customer_name": clean_cell_str(row.iloc[cust_col]) if cust_col is not None else "",
                "site_description": clean_cell_str(row.iloc[site_col]) if site_col is not None else "",
                "service_type": clean_cell_str(row.iloc[service_col]) if service_col is not None else "",
                "bandwidth": clean_cell_str(row.iloc[bw_col]) if bw_col is not None else "",
                "wo_start_time": clean_cell_str(row.iloc[start_col]) if start_col is not None else "",
                "wo_end_time": clean_cell_str(row.iloc[end_col]) if end_col is not None else "",
                "pic_engineer": clean_cell_str(row.iloc[pic_col]) if pic_col is not None else "",
            }
        )

    result_df = pd.DataFrame(parsed_rows)
    info_msg = (
        f"Kolom CRT terdeteksi otomatis pada kolom ke-{crt_col_idx + 1} "
        f"({'dengan header' if has_header else 'format langsung tanpa header'}). "
        f"Total siap dicek: {len(result_df)} kode CRT."
    )
    return result_df, info_msg


# ==============================================================================
# ENGINE PENGECEKAN CACTI V10 (ULTIMATE BROWSER FORM EMULATION)
# ==============================================================================
def build_cacti_preview_url(base_url: str, crt_code: str) -> str:
    clean_base = base_url.rstrip("/")
    return (
        f"{clean_base}/graph_view.php?action=preview"
        f"&host_id=-1&graph_template_id=-1&filter={crt_code}"
    )


def create_authenticated_cacti_session(
    base_url: str,
    username: str,
    password: str,
) -> tuple[requests.Session | None, str]:
    clean_base = base_url.rstrip("/")
    login_url = f"{clean_base}/index.php"

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        }
    )

    try:
        init_res = session.get(login_url, verify=False, timeout=15)
    except Exception as exc:
        return None, f"Gagal menghubungi server Cacti ({login_url}): {exc}"

    soup_login = BeautifulSoup(init_res.text, "html.parser")
    csrf_token = ""
    token_element = soup_login.find("input", {"name": "__csrf_magic"})
    if token_element:
        csrf_token = token_element.get("value", "")

    login_payload: dict[str, str] = {
        "login_username": username,
        "login_password": password,
        "action": "login",
    }
    if csrf_token:
        login_payload["__csrf_magic"] = csrf_token

    try:
        login_res = session.post(login_url, data=login_payload, verify=False, timeout=15)
    except Exception as exc:
        return None, f"Gagal mengirim autentikasi ke Cacti: {exc}"

    lower_body = login_res.text.lower()
    if (
        "invalid user name/password" in lower_body
        or "access denied" in lower_body
        or ("login_password" in lower_body and "action" in lower_body and "login" in lower_body)
    ):
        return None, "Login gagal! Periksa kembali username atau password Cacti Anda."

    return session, "Autentikasi ke server Cacti berhasil."


def check_single_crt_v10(
    session: requests.Session,
    base_url: str,
    crt_code: str,
) -> tuple[str, str]:
    """
    Mengecek satu kode CRT ke Cacti menggunakan metode Browser Form Emulation V10.
    Mengembalikan tuple: (status_mrtg, error_detail).
    """
    clean_base = base_url.rstrip("/")
    graph_url = f"{clean_base}/graph_view.php"

    try:
        # Langkah 1: Ambil form utuh langsung dari halaman server (refresh session & CSRF)
        page_res = session.get(graph_url, verify=False, timeout=15)
        page_soup = BeautifulSoup(page_res.text, "html.parser")

        form = page_soup.find("form", id="form_graph_view") or page_soup.find("form")
        form_data: dict[str, str] = {}

        if form:
            for input_tag in form.find_all(["input", "select"]):
                name = input_tag.get("name")
                if not name:
                    continue
                if input_tag.name == "select":
                    selected = input_tag.find("option", selected=True)
                    if selected:
                        form_data[name] = selected.get("value", "")
                    else:
                        opt = input_tag.find("option")
                        form_data[name] = opt.get("value", "") if opt else ""
                elif input_tag.get("type") in ["checkbox", "radio"]:
                    if input_tag.has_attr("checked"):
                        form_data[name] = input_tag.get("value", "on")
                else:
                    form_data[name] = input_tag.get("value", "")

        # Langkah 2: Isi parameter filter pencarian seperti input user di Cacti
        if "filter" in form_data:
            form_data["filter"] = crt_code
        if "search" in form_data:
            form_data["search"] = crt_code
        if "host_id" in form_data:
            form_data["host_id"] = "-1"
        if "graph_template_id" in form_data:
            form_data["graph_template_id"] = "-1"
        if "action" not in form_data:
            form_data["action"] = "preview"

        if not form_data:
            csrf_backup = page_soup.find("input", {"name": "__csrf_magic"})
            form_data = {
                "__csrf_magic": csrf_backup.get("value", "") if csrf_backup else "",
                "action": "preview",
                "filter": crt_code,
                "host_id": "-1",
                "graph_template_id": "-1",
            }

        # Langkah 3: Submit form pencarian
        search_res = session.post(graph_url, data=form_data, verify=False, timeout=15)
        html_result = search_res.text.lower()

        # Langkah 4: Evaluasi indikator hasil grafik Cacti
        if "no graphs found" in html_result or "no records found" in html_result:
            return "BELUM DIBUAT", ""

        soup_result = BeautifulSoup(search_res.text, "html.parser")
        for el in soup_result(["form", "input", "select", "option", "script", "style"]):
            el.decompose()

        clean_text = soup_result.get_text().lower()
        if crt_code.lower() in clean_text:
            return "SUDAH DIBUAT", ""
        return "BELUM DIBUAT", ""

    except Exception as exc:
        return "ERROR", str(exc)


def export_dataframe_to_excel_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    export_df = df.copy()
    rename_map = {
        "crt_code": "Customer_ID (CRT)",
        "status_mrtg": "Status_MRTG",
        "wo_number": "No_WO",
        "customer_name": "Nama_Pelanggan",
        "site_description": "Deskripsi_Site",
        "service_type": "Layanan",
        "bandwidth": "Bandwidth",
        "pic_engineer": "PIC_Engineer",
        "wo_start_time": "Waktu_Mulai_WO",
        "wo_end_time": "Waktu_Selesai_WO",
        "checked_by": "Dicek_Oleh",
        "last_checked_at": "Waktu_Cek_MRTG",
        "cacti_url": "Link_Cacti",
        "error_detail": "Detail_Error",
    }
    cols_present = [c for c in rename_map if c in export_df.columns]
    if cols_present:
        export_df = export_df[cols_present].rename(columns=rename_map)

    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        export_df.to_excel(writer, index=False, sheet_name="Hasil_MRTG")
    return buf.getvalue()


def run_batch_check_ui(
    items_df: pd.DataFrame,
    cacti_url: str,
    cacti_user: str,
    cacti_password: str,
    delay_sec: float,
    auto_save_db: bool,
    app_cfg: dict[str, Any],
    source_label: str,
) -> list[dict[str, Any]] | None:
    if items_df.empty:
        st.warning("Tidak ada daftar kode CRT untuk dicek.", icon=":material/warning:")
        return None
    if not cacti_password:
        st.error(
            "Masukkan password Cacti terlebih dahulu pada panel sebelah kiri (Sidebar).",
            icon=":material/lock:",
        )
        return None

    status_box = st.status("Menghubungkan & autentikasi ke server Cacti...", expanded=True)
    with status_box:
        st.write(f"Target server: `{cacti_url}` (user: `{cacti_user}`)")
        session, auth_msg = create_authenticated_cacti_session(
            cacti_url, cacti_user, cacti_password
        )
        if session is None:
            status_box.update(label="Autentikasi Cacti gagal", state="error", expanded=True)
            st.error(auth_msg, icon=":material/error:")
            return None
        st.write(":green-badge[Login Berhasil] Memulai pemeriksaan grafik pelanggan...")

    progress_bar = st.progress(0.0, text="Mempersiapkan antrean pengecekan...")
    live_kpi_slot = st.empty()
    live_log_slot = st.empty()

    total = len(items_df)
    results: list[dict[str, Any]] = []
    cnt_sudah = 0
    cnt_belum = 0
    cnt_err = 0

    for idx, (_, row) in enumerate(items_df.iterrows(), start=1):
        crt_code = clean_cell_str(row.get("crt_code", "")).upper()
        if not crt_code:
            continue

        progress_bar.progress(
            (idx - 1) / total,
            text=f"Mengecek [{idx}/{total}]: {crt_code} ...",
        )

        status_mrtg, err_detail = check_single_crt_v10(session, cacti_url, crt_code)
        if status_mrtg == "SUDAH DIBUAT":
            cnt_sudah += 1
        elif status_mrtg == "BELUM DIBUAT":
            cnt_belum += 1
        else:
            cnt_err += 1

        now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rec = {
            "crt_code": crt_code,
            "status_mrtg": status_mrtg,
            "wo_number": clean_cell_str(row.get("wo_number", "")),
            "customer_name": clean_cell_str(row.get("customer_name", "")),
            "site_description": clean_cell_str(row.get("site_description", "")),
            "service_type": clean_cell_str(row.get("service_type", "")),
            "bandwidth": clean_cell_str(row.get("bandwidth", "")),
            "wo_start_time": clean_cell_str(row.get("wo_start_time", "")),
            "wo_end_time": clean_cell_str(row.get("wo_end_time", "")),
            "pic_engineer": clean_cell_str(row.get("pic_engineer", "")),
            "cacti_url": build_cacti_preview_url(cacti_url, crt_code),
            "checked_by": cacti_user,
            "last_checked_at": now_ts,
            "error_detail": err_detail,
        }
        results.append(rec)

        with live_kpi_slot.container(horizontal=True):
            st.metric("Selesai dicek", f"{idx} / {total}", border=True)
            st.metric("Sudah dibuat", cnt_sudah, border=True)
            st.metric("Belum dibuat", cnt_belum, border=True)
            st.metric("Error", cnt_err, border=True)

        preview_tail = pd.DataFrame(results[-8:])[
            ["crt_code", "status_mrtg", "customer_name", "wo_number", "last_checked_at"]
        ]
        live_log_slot.dataframe(preview_tail, hide_index=True)

        if idx < total and delay_sec > 0:
            time.sleep(delay_sec)

    progress_bar.progress(1.0, text=f"Pengecekan selesai ({total} kode CRT).")
    status_box.update(
        label=f"Pengecekan selesai — {cnt_sudah} sudah dibuat, {cnt_belum} belum dibuat",
        state="complete",
        expanded=False,
    )

    if auto_save_db:
        ok_save, save_msg, _ = save_results_to_mysql(
            app_cfg, results, source_name=source_label, checked_by=cacti_user
        )
        if ok_save:
            st.success(save_msg, icon=":material/database:")
        else:
            st.warning(
                f"Pengecekan berhasil, namun penyimpanan otomatis ke MySQL gagal: {save_msg}",
                icon=":material/warning:",
            )

    return results


# ==============================================================================
# INISIALISASI HALAMAN & SESSION STATE
# ==============================================================================
st.set_page_config(
    page_title="Cacti MRTG Graph Checker",
    page_icon=":material/monitoring:",
    layout="wide",
)

if "app_cfg" not in st.session_state:
    st.session_state.app_cfg = load_local_config()
if "last_check_results" not in st.session_state:
    st.session_state.last_check_results = None
if "last_source_label" not in st.session_state:
    st.session_state.last_source_label = ""

cfg: dict[str, Any] = st.session_state.app_cfg
db_ok, db_status_msg = check_db_health(cfg)

# ==============================================================================
# SIDEBAR: KREDENSIAL CACTI & STATUS KONEKSI
# ==============================================================================
with st.sidebar:
    st.subheader(":material/router: Koneksi Cacti MRTG")
    cacti_url_input = st.text_input(
        "URL Cacti",
        value=cfg.get("cacti_base_url", DEFAULT_CACTI_URL),
        help="Alamat dasar Cacti, misal https://mrtg2.fiberstar.co.id/cacti",
    )
    cacti_user_input = st.text_input(
        "Username Cacti",
        value=cfg.get("cacti_username", DEFAULT_CACTI_USER),
    )
    cacti_pass_input = st.text_input(
        "Password Cacti",
        type="password",
        placeholder="Masukkan password Cacti...",
        help="Password hanya disimpan sementara selama sesi browser aktif.",
    )
    delay_input = st.slider(
        "Jeda antar pengecekan (detik)",
        min_value=0.3,
        max_value=3.0,
        value=float(cfg.get("request_delay", 1.0)),
        step=0.1,
        help="Jeda aman agar tidak membebani server Cacti.",
    )

    if st.button(":material/verified_user: Tes login Cacti", width="stretch"):
        if not cacti_pass_input:
            st.warning("Isi password Cacti terlebih dahulu.", icon=":material/warning:")
        else:
            with st.spinner("Menguji login ke server Cacti..."):
                sess, msg = create_authenticated_cacti_session(
                    cacti_url_input, cacti_user_input, cacti_pass_input
                )
            if sess is not None:
                cfg["cacti_base_url"] = cacti_url_input.strip()
                cfg["cacti_username"] = cacti_user_input.strip()
                cfg["request_delay"] = float(delay_input)
                save_local_config(cfg)
                st.success(msg, icon=":material/check_circle:")
            else:
                st.error(msg, icon=":material/error:")

    st.space("small")
    with st.container(border=True):
        st.markdown("**:material/database: Status Database PC**")
        if db_ok:
            st.badge("MySQL Terhubung", icon=":material/check_circle:", color="green")
            st.caption(f"`{cfg['db_user']}@{cfg['db_host']}:{cfg['db_port']}/{cfg['db_name']}`")
        else:
            st.badge("MySQL Belum Aktif", icon=":material/warning:", color="orange")
            st.caption(db_status_msg)
            st.caption("Atur koneksi pada tab **Pengaturan Database & GitHub**.")

    st.caption(f"Versi aplikasi v{APP_VERSION} • Engine V10")

# ==============================================================================
# HEADER UTAMA
# ==============================================================================
header_col1, header_col2 = st.columns([3, 1])
with header_col1:
    st.title(":material/monitoring: Cacti MRTG graph checker")
    st.caption(
        "Otomasi verifikasi pembuatan grafik MRTG pelanggan Cacti terintegrasi dengan database MySQL."
    )
with header_col2:
    with st.container(horizontal=True, horizontal_alignment="right"):
        if db_ok:
            st.badge("Database Siap", icon=":material/database:", color="green")
        else:
            st.badge("Mode Lokal", icon=":material/laptop_windows:", color="orange")
        if os.environ.get("MRTG_LAUNCHED_FROM_GITHUB") == "1":
            st.badge("GitHub Sync Aktif", icon=":material/cloud_done:", color="blue")

# ==============================================================================
# TAB UTAMA APLIKASI
# ==============================================================================
tab_check, tab_db, tab_logs, tab_settings = st.tabs(
    [
        ":material/fact_check: Cek graph MRTG",
        ":material/database: Data database MRTG",
        ":material/history: Riwayat pengecekan",
        ":material/settings: Pengaturan database & GitHub",
    ]
)

# ------------------------------------------------------------------------------
# TAB 1: CEK GRAPH MRTG
# ------------------------------------------------------------------------------
with tab_check:
    source_mode = st.segmented_control(
        "Pilih sumber daftar kode pelanggan (CRT)",
        options=[
            "Upload file Excel",
            "Input manual kode CRT",
            "Tarik status BELUM DIBUAT dari database",
        ],
        default="Upload file Excel",
        required=True,
    )

    candidate_df = pd.DataFrame()
    current_source_name = ""

    if source_mode == "Upload file Excel":
        with st.container(border=True):
            up_col1, up_col2 = st.columns([3, 1])
            with up_col1:
                uploaded_excel = st.file_uploader(
                    "Pilih file Excel pelanggan (.xlsx / .xls)",
                    type=["xlsx", "xls"],
                    help="Mendukung format export WO FiberStar (tanpa header) maupun tabel Excel biasa yang memiliki kolom CRT.",
                )
            with up_col2:
                dedup_opt = st.toggle(
                    "Lewati CRT duplikat",
                    value=True,
                    help="Jika satu kode CRT muncul beberapa baris di Excel, cukup dicek 1 kali.",
                )
                local_default_excel = Path(__file__).resolve().parent / "data_customer.xlsx"
                use_sample = False
                if uploaded_excel is None and local_default_excel.is_file():
                    use_sample = st.checkbox(
                        "Gunakan data_customer.xlsx di folder lokal",
                        value=False,
                    )

            target_excel: Any = None
            if uploaded_excel is not None:
                target_excel = uploaded_excel
                current_source_name = uploaded_excel.name
            elif use_sample:
                target_excel = local_default_excel
                current_source_name = local_default_excel.name

            if target_excel is not None:
                try:
                    candidate_df, parse_info = parse_customer_excel(
                        target_excel, deduplicate=dedup_opt
                    )
                    st.caption(f":material/check_circle: {parse_info}")
                except Exception as exc:
                    st.error(f"Gagal membaca file Excel: {exc}", icon=":material/error:")

    elif source_mode == "Input manual kode CRT":
        with st.container(border=True):
            raw_text = st.text_area(
                "Masukkan satu atau banyak kode CRT (pisahkan dengan baris baru, koma, atau spasi)",
                height=130,
                placeholder="Contoh:\nCRT2604019799\nCRT2606008494\nCRT2005007825",
            )
            if raw_text.strip():
                tokens = [
                    tok.strip().upper()
                    for tok in raw_text.replace(",", "\n").replace(";", "\n").split()
                    if tok.strip()
                ]
                unique_tokens = list(dict.fromkeys(tokens))
                candidate_df = pd.DataFrame(
                    [{"crt_code": code} for code in unique_tokens]
                )
                current_source_name = "Input Manual"
                st.caption(f"Terdeteksi **{len(candidate_df)}** kode unik siap dicek.")

    else:
        with st.container(border=True):
            if not db_ok:
                st.warning(
                    "Database MySQL belum terhubung. Aktifkan koneksi di tab **Pengaturan database & GitHub**.",
                    icon=":material/warning:",
                )
            else:
                try:
                    all_db_df = fetch_customers_from_mysql(cfg)
                    pending_df = all_db_df[
                        all_db_df["status_mrtg"].isin(["BELUM DIBUAT", "ERROR", "BELUM DICEK"])
                    ].reset_index(drop=True)
                    candidate_df = pending_df
                    current_source_name = "Re-check Database MySQL"
                    st.caption(
                        f"Ditemukan **{len(candidate_df)}** pelanggan di database dengan status belum dibuat / error."
                    )
                except Exception as exc:
                    st.error(f"Gagal menarik data dari MySQL: {exc}", icon=":material/error:")

    if not candidate_df.empty:
        with st.container(border=True):
            st.subheader(f":material/list_alt: Pratinjau antrean ({len(candidate_df)} pelanggan)")
            preview_cols = [
                c
                for c in [
                    "crt_code",
                    "wo_number",
                    "customer_name",
                    "site_description",
                    "service_type",
                    "bandwidth",
                    "pic_engineer",
                ]
                if c in candidate_df.columns and candidate_df[c].astype(str).str.strip().any()
            ]
            st.dataframe(candidate_df[preview_cols or ["crt_code"]], hide_index=True, height=240)

            act_col1, act_col2 = st.columns([2, 1])
            with act_col1:
                auto_save_toggle = st.checkbox(
                    "Simpan & perbarui otomatis hasil pengecekan ke database MySQL",
                    value=db_ok,
                    disabled=not db_ok,
                    help="Jika aktif, begitu pengecekan selesai seluruh data langsung tersimpan ke tabel mrtg_customers.",
                )
            with act_col2:
                start_btn = st.button(
                    f":material/play_arrow: Mulai cek {len(candidate_df)} kode CRT",
                    type="primary",
                    width="stretch",
                )

            if start_btn:
                cfg["cacti_base_url"] = cacti_url_input.strip()
                cfg["cacti_username"] = cacti_user_input.strip()
                cfg["request_delay"] = float(delay_input)
                save_local_config(cfg)

                checked = run_batch_check_ui(
                    items_df=candidate_df,
                    cacti_url=cacti_url_input.strip(),
                    cacti_user=cacti_user_input.strip(),
                    cacti_password=cacti_pass_input,
                    delay_sec=float(delay_input),
                    auto_save_db=auto_save_toggle,
                    app_cfg=cfg,
                    source_label=current_source_name,
                )
                if checked is not None:
                    st.session_state.last_check_results = checked
                    st.session_state.last_source_label = current_source_name

    # Tampilkan hasil pengecekan terakhir pada sesi ini
    if st.session_state.last_check_results:
        res_df = pd.DataFrame(st.session_state.last_check_results)
        total_res = len(res_df)
        n_sudah = int((res_df["status_mrtg"] == "SUDAH DIBUAT").sum())
        n_belum = int((res_df["status_mrtg"] == "BELUM DIBUAT").sum())
        n_err = int((res_df["status_mrtg"] == "ERROR").sum())
        pct_ready = (n_sudah / total_res * 100.0) if total_res else 0.0

        with st.container(border=True):
            st.subheader(":material/analytics: Hasil pengecekan terakhir")
            with st.container(horizontal=True):
                st.metric("Total dicek", total_res, border=True)
                st.metric("Sudah dibuat", n_sudah, f"{pct_ready:.1f}%", border=True)
                st.metric(
                    "Belum dibuat",
                    n_belum,
                    f"-{n_belum} pending" if n_belum else "Lengkap",
                    delta_color="inverse" if n_belum else "normal",
                    border=True,
                )
                st.metric("Error koneksi", n_err, border=True)

            st.dataframe(
                res_df,
                column_config={
                    "crt_code": st.column_config.TextColumn("Kode CRT", pinned=True),
                    "status_mrtg": st.column_config.TextColumn("Status MRTG", pinned=True),
                    "wo_number": st.column_config.TextColumn("No. WO"),
                    "customer_name": st.column_config.TextColumn("Nama Pelanggan"),
                    "site_description": st.column_config.TextColumn("Site / Aktivitas"),
                    "service_type": st.column_config.TextColumn("Layanan"),
                    "bandwidth": st.column_config.TextColumn("Bandwidth"),
                    "pic_engineer": st.column_config.TextColumn("PIC"),
                    "last_checked_at": st.column_config.TextColumn("Waktu Cek"),
                    "cacti_url": st.column_config.LinkColumn(
                        "Graph Cacti", display_text="Buka Cacti"
                    ),
                    "wo_start_time": None,
                    "wo_end_time": None,
                },
                hide_index=True,
            )

            dl_col1, dl_col2 = st.columns(2)
            with dl_col1:
                excel_bytes = export_dataframe_to_excel_bytes(res_df)
                ts_file = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                st.download_button(
                    label=":material/download: Download hasil Excel (.xlsx)",
                    data=excel_bytes,
                    file_name=f"hasil_pengecekan_cacti_{ts_file}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    width="stretch",
                )
            with dl_col2:
                if st.button(
                    ":material/save: Simpan ulang hasil ini ke MySQL",
                    disabled=not db_ok,
                    width="stretch",
                ):
                    ok_s, msg_s, _ = save_results_to_mysql(
                        cfg,
                        st.session_state.last_check_results,
                        source_name=st.session_state.last_source_label or "Simpan Manual",
                        checked_by=cacti_user_input.strip() or DEFAULT_CACTI_USER,
                    )
                    if ok_s:
                        st.toast(msg_s, icon=":material/check_circle:")
                        st.success(msg_s, icon=":material/check_circle:")
                    else:
                        st.error(msg_s, icon=":material/error:")

# ------------------------------------------------------------------------------
# TAB 2: DATA DATABASE MRTG (MONITORING & MANAJEMEN DATA DI PC DATABASE)
# ------------------------------------------------------------------------------
with tab_db:
    if not db_ok:
        st.info(
            "Koneksi database MySQL belum siap. Silakan buka tab **Pengaturan database & GitHub** "
            "untuk menghubungkan ke MySQL/MariaDB (XAMPP/Laragon) dan membuat tabel otomatis.",
            icon=":material/database:",
        )
    else:
        top_bar_col1, top_bar_col2 = st.columns([4, 1])
        with top_bar_col1:
            st.subheader(":material/storage: Master status MRTG pelanggan")
        with top_bar_col2:
            if st.button(":material/refresh: Muat ulang data", width="stretch"):
                st.rerun()

        try:
            db_df = fetch_customers_from_mysql(cfg)
        except Exception as exc:
            st.error(f"Gagal membaca tabel pelanggan: {exc}", icon=":material/error:")
            db_df = pd.DataFrame()

        if db_df.empty:
            st.caption(
                "Database masih kosong. Jalankan pengecekan pada tab **Cek graph MRTG** untuk mengisi database."
            )
        else:
            total_db = len(db_df)
            db_sudah = int((db_df["status_mrtg"] == "SUDAH DIBUAT").sum())
            db_belum = int((db_df["status_mrtg"] == "BELUM DIBUAT").sum())
            db_other = total_db - db_sudah - db_belum
            pct_db = (db_sudah / total_db * 100.0) if total_db else 0.0

            with st.container(horizontal=True):
                st.metric("Total pelanggan (CRT)", total_db, border=True)
                st.metric("Graph sudah dibuat", db_sudah, f"{pct_db:.1f}%", border=True)
                st.metric(
                    "Graph belum dibuat",
                    db_belum,
                    f"{db_belum} perlu tindak lanjut" if db_belum else "Nihil",
                    delta_color="inverse" if db_belum else "normal",
                    border=True,
                )
                st.metric("Status lain / error", db_other, border=True)

            # Grafik ringkas distribusi status & layanan
            chart_col1, chart_col2 = st.columns(2)
            with chart_col1:
                with st.container(border=True):
                    st.markdown("**:material/bar_chart: Komposisi status MRTG**")
                    status_counts = (
                        db_df["status_mrtg"]
                        .fillna("TIDAK DIKETAHUI")
                        .value_counts()
                        .rename_axis("Status")
                        .reset_index(name="Jumlah")
                    )
                    st.bar_chart(status_counts, x="Status", y="Jumlah", height=210)
            with chart_col2:
                with st.container(border=True):
                    st.markdown("**:material/hub: Distribusi per layanan**")
                    svc_series = db_df["service_type"].fillna("").replace("", "Lainnya")
                    svc_counts = (
                        svc_series.value_counts()
                        .head(8)
                        .rename_axis("Layanan")
                        .reset_index(name="Jumlah")
                    )
                    st.bar_chart(svc_counts, x="Layanan", y="Jumlah", height=210)

            # Filter pencarian database
            with st.container(border=True):
                f_col1, f_col2, f_col3, f_col4 = st.columns([2, 1.2, 1.2, 1.2])
                with f_col1:
                    q_search = st.text_input(
                        "Cari CRT / WO / Nama pelanggan / Site",
                        placeholder="Ketik kata kunci pencarian...",
                    )
                with f_col2:
                    status_opts = sorted(db_df["status_mrtg"].dropna().unique().tolist())
                    sel_status = st.multiselect(
                        "Filter status MRTG",
                        options=status_opts,
                        default=[],
                        placeholder="Semua status",
                    )
                with f_col3:
                    svc_opts = sorted(
                        [s for s in db_df["service_type"].dropna().unique().tolist() if str(s).strip()]
                    )
                    sel_svc = st.multiselect(
                        "Filter layanan",
                        options=svc_opts,
                        default=[],
                        placeholder="Semua layanan",
                    )
                with f_col4:
                    pic_opts = sorted(
                        [p for p in db_df["pic_engineer"].dropna().unique().tolist() if str(p).strip()]
                    )
                    sel_pic = st.multiselect(
                        "Filter PIC engineer",
                        options=pic_opts,
                        default=[],
                        placeholder="Semua PIC",
                    )

                filtered_df = db_df.copy()
                if q_search.strip():
                    kw = q_search.strip().lower()
                    mask = (
                        filtered_df["crt_code"].fillna("").str.lower().str.contains(kw, regex=False)
                        | filtered_df["wo_number"].fillna("").str.lower().str.contains(kw, regex=False)
                        | filtered_df["customer_name"].fillna("").str.lower().str.contains(kw, regex=False)
                        | filtered_df["site_description"].fillna("").str.lower().str.contains(kw, regex=False)
                    )
                    filtered_df = filtered_df[mask]
                if sel_status:
                    filtered_df = filtered_df[filtered_df["status_mrtg"].isin(sel_status)]
                if sel_svc:
                    filtered_df = filtered_df[filtered_df["service_type"].isin(sel_svc)]
                if sel_pic:
                    filtered_df = filtered_df[filtered_df["pic_engineer"].isin(sel_pic)]

                filtered_df = filtered_df.reset_index(drop=True)
                st.caption(
                    f"Menampilkan **{len(filtered_df)}** dari **{total_db}** data. "
                    "Centang baris pada tabel untuk melakukan cek ulang ke Cacti, ubah status, atau hapus."
                )

                selection_event = st.dataframe(
                    filtered_df,
                    on_select="rerun",
                    selection_mode="multi-row",
                    column_config={
                        "id": None,
                        "crt_code": st.column_config.TextColumn("Kode CRT", pinned=True),
                        "status_mrtg": st.column_config.TextColumn("Status MRTG", pinned=True),
                        "wo_number": st.column_config.TextColumn("No. WO"),
                        "customer_name": st.column_config.TextColumn("Nama Pelanggan"),
                        "site_description": st.column_config.TextColumn("Site / Aktivitas"),
                        "service_type": st.column_config.TextColumn("Layanan"),
                        "bandwidth": st.column_config.TextColumn("Bandwidth"),
                        "pic_engineer": st.column_config.TextColumn("PIC"),
                        "checked_by": st.column_config.TextColumn("Dicek Oleh"),
                        "last_checked_at": st.column_config.DatetimeColumn(
                            "Terakhir Dicek", format="YYYY-MM-DD HH:mm"
                        ),
                        "cacti_url": st.column_config.LinkColumn(
                            "Graph Cacti", display_text="Buka Cacti"
                        ),
                        "wo_start_time": None,
                        "wo_end_time": None,
                    },
                    hide_index=True,
                    height=400,
                )

                selected_rows_idx = selection_event.selection.rows if selection_event else []
                selected_subset = (
                    filtered_df.iloc[selected_rows_idx].reset_index(drop=True)
                    if selected_rows_idx
                    else pd.DataFrame()
                )

                btn_c1, btn_c2, btn_c3, btn_c4 = st.columns(4)
                with btn_c1:
                    dl_db_bytes = export_dataframe_to_excel_bytes(filtered_df)
                    st.download_button(
                        label=f":material/download: Export Excel ({len(filtered_df)} baris)",
                        data=dl_db_bytes,
                        file_name=f"database_mrtg_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        width="stretch",
                    )
                with btn_c2:
                    recheck_sel_btn = st.button(
                        f":material/sync: Cek ulang ke Cacti ({len(selected_subset)})",
                        disabled=selected_subset.empty,
                        width="stretch",
                    )
                with btn_c3:
                    mark_done_btn = st.button(
                        f":material/check_circle: Tandai SUDAH DIBUAT ({len(selected_subset)})",
                        disabled=selected_subset.empty,
                        width="stretch",
                    )
                with btn_c4:
                    del_sel_btn = st.button(
                        f":material/delete: Hapus terpilih ({len(selected_subset)})",
                        disabled=selected_subset.empty,
                        width="stretch",
                    )

                if recheck_sel_btn and not selected_subset.empty:
                    updated = run_batch_check_ui(
                        items_df=selected_subset,
                        cacti_url=cacti_url_input.strip(),
                        cacti_user=cacti_user_input.strip(),
                        cacti_password=cacti_pass_input,
                        delay_sec=float(delay_input),
                        auto_save_db=True,
                        app_cfg=cfg,
                        source_label="Re-check Baris Terpilih",
                    )
                    if updated is not None:
                        st.rerun()

                if mark_done_btn and not selected_subset.empty:
                    ok_u, msg_u = update_manual_status_by_crt(
                        cfg,
                        selected_subset["crt_code"].tolist(),
                        "SUDAH DIBUAT",
                        cacti_user_input.strip() or "manual",
                    )
                    if ok_u:
                        st.toast(msg_u, icon=":material/check_circle:")
                        st.rerun()
                    else:
                        st.error(msg_u, icon=":material/error:")

                if del_sel_btn and not selected_subset.empty:
                    ok_d, msg_d = delete_customers_by_crt(
                        cfg, selected_subset["crt_code"].tolist()
                    )
                    if ok_d:
                        st.toast(msg_d, icon=":material/delete:")
                        st.rerun()
                    else:
                        st.error(msg_d, icon=":material/error:")

# ------------------------------------------------------------------------------
# TAB 3: RIWAYAT PENGECEKAN (AUDIT LOG BATCH)
# ------------------------------------------------------------------------------
with tab_logs:
    if not db_ok:
        st.info(
            "Hubungkan database MySQL terlebih dahulu untuk melihat riwayat aktivitas pengecekan.",
            icon=":material/history:",
        )
    else:
        st.subheader(":material/history: Log aktivitas pengecekan MRTG")
        try:
            logs_df = fetch_logs_from_mysql(cfg, limit=500)
        except Exception as exc:
            st.error(f"Gagal memuat riwayat pengecekan: {exc}", icon=":material/error:")
            logs_df = pd.DataFrame()

        if logs_df.empty:
            st.caption("Belum ada riwayat pengecekan yang tercatat.")
        else:
            batch_summary = (
                logs_df.groupby(["batch_id", "source_name", "checked_by"], dropna=False)
                .agg(
                    waktu_cek=("checked_at", "max"),
                    total_crt=("crt_code", "count"),
                    sudah_dibuat=("status_mrtg", lambda s: int((s == "SUDAH DIBUAT").sum())),
                    belum_dibuat=("status_mrtg", lambda s: int((s == "BELUM DIBUAT").sum())),
                )
                .reset_index()
                .sort_values("waktu_cek", ascending=False)
            )
            with st.container(border=True):
                st.markdown("**:material/inventory_2: Ringkasan per sesi batch**")
                st.dataframe(
                    batch_summary,
                    column_config={
                        "batch_id": st.column_config.TextColumn("ID Batch"),
                        "source_name": st.column_config.TextColumn("Sumber Data"),
                        "checked_by": st.column_config.TextColumn("User Cacti"),
                        "waktu_cek": st.column_config.DatetimeColumn(
                            "Waktu Eksekusi", format="YYYY-MM-DD HH:mm:ss"
                        ),
                        "total_crt": st.column_config.NumberColumn("Total Dicek"),
                        "sudah_dibuat": st.column_config.NumberColumn("Sudah Dibuat"),
                        "belum_dibuat": st.column_config.NumberColumn("Belum Dibuat"),
                    },
                    hide_index=True,
                )

            with st.container(border=True):
                st.markdown("**:material/receipt_long: Detail 500 log pengecekan terakhir**")
                st.dataframe(
                    logs_df,
                    column_config={
                        "batch_id": st.column_config.TextColumn("ID Batch"),
                        "source_name": st.column_config.TextColumn("Sumber"),
                        "crt_code": st.column_config.TextColumn("Kode CRT"),
                        "wo_number": st.column_config.TextColumn("No. WO"),
                        "customer_name": st.column_config.TextColumn("Nama Pelanggan"),
                        "status_mrtg": st.column_config.TextColumn("Hasil Status"),
                        "checked_by": st.column_config.TextColumn("User"),
                        "checked_at": st.column_config.DatetimeColumn(
                            "Waktu", format="YYYY-MM-DD HH:mm:ss"
                        ),
                    },
                    hide_index=True,
                    height=320,
                )

# ------------------------------------------------------------------------------
# TAB 4: PENGATURAN DATABASE & ARSITEKTUR GITHUB LAUNCHER
# ------------------------------------------------------------------------------
with tab_settings:
    set_col1, set_col2 = st.columns([1.4, 1])

    with set_col1:
        with st.container(border=True):
            st.subheader(":material/database: Konfigurasi MySQL / MariaDB di PC Database")
            st.caption(
                f"Konfigurasi ini disimpan khusus secara lokal di `{DB_CONFIG_PATH}` "
                "(aman, tidak ikut ter-upload ke GitHub dan tidak hilang saat aplikasi update dari GitHub)."
            )

            drv_now = detect_mysql_driver()
            if drv_now is None:
                st.warning(
                    "Library driver MySQL (`pymysql`) belum terpasang pada Python di PC ini.",
                    icon=":material/extension_off:",
                )
                if st.button(":material/download: Pasang otomatis library pymysql sekarang"):
                    with st.spinner("Memasang pymysql..."):
                        proc = subprocess.run(
                            [sys.executable, "-m", "pip", "install", "pymysql"],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                    if proc.returncode == 0:
                        st.success("Library pymysql berhasil dipasang! Memuat ulang...", icon=":material/check_circle:")
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.error(f"Gagal memasang pymysql:\n{proc.stderr}", icon=":material/error:")
            else:
                st.badge(f"Driver aktif: {drv_now}", icon=":material/check:", color="green")

            with st.form("mysql_settings_form"):
                f_host, f_port = st.columns([3, 1])
                with f_host:
                    new_host = st.text_input("Host MySQL", value=cfg.get("db_host", "127.0.0.1"))
                with f_port:
                    new_port = st.number_input(
                        "Port",
                        min_value=1,
                        max_value=65535,
                        value=int(cfg.get("db_port", 3306)),
                    )

                f_user, f_pass = st.columns(2)
                with f_user:
                    new_user = st.text_input("User MySQL", value=cfg.get("db_user", "root"))
                with f_pass:
                    new_pass = st.text_input(
                        "Password MySQL",
                        value=cfg.get("db_password", ""),
                        type="password",
                        help="Kosongkan jika memakai default XAMPP/Laragon (root tanpa password).",
                    )

                new_dbname = st.text_input(
                    "Nama Database",
                    value=cfg.get("db_name", "mrtg_checker_db"),
                )

                sub_c1, sub_c2 = st.columns(2)
                with sub_c1:
                    save_only_btn = st.form_submit_button(
                        ":material/save: Simpan pengaturan",
                        width="stretch",
                    )
                with sub_c2:
                    init_db_btn = st.form_submit_button(
                        ":material/build: Simpan & buat database + tabel otomatis",
                        type="primary",
                        width="stretch",
                    )

                if save_only_btn or init_db_btn:
                    cfg["db_host"] = new_host.strip()
                    cfg["db_port"] = int(new_port)
                    cfg["db_user"] = new_user.strip()
                    cfg["db_password"] = new_pass
                    cfg["db_name"] = new_dbname.strip()
                    save_local_config(cfg)

                    if init_db_btn:
                        ok_i, msg_i = init_mysql_schema(cfg)
                        if ok_i:
                            st.success(msg_i, icon=":material/check_circle:")
                            time.sleep(0.8)
                            st.rerun()
                        else:
                            st.error(msg_i, icon=":material/error:")
                    else:
                        st.success("Pengaturan koneksi berhasil disimpan.", icon=":material/check_circle:")
                        time.sleep(0.5)
                        st.rerun()

    with set_col2:
        with st.container(border=True):
            st.subheader(":material/cloud_sync: Info pemanggilan GitHub")
            st.table(
                {
                    ":material/code: File aplikasi aktif": f"`{Path(__file__).resolve()}`",
                    ":material/folder_managed: Folder config lokal": f"`{CONFIG_DIR}`",
                    ":material/cloud: Mode GitHub Launcher": (
                        ":green-badge[Aktif]"
                        if os.environ.get("MRTG_LAUNCHED_FROM_GITHUB") == "1"
                        else ":blue-badge[Mode Development Lokal]"
                    ),
                },
                border="horizontal",
            )
            st.caption(
                "Cara kerja di **PC Database**: cukup salin isi folder `pc_database_launcher` "
                "(`launcher.py`, `launcher_config.json`, dan `Start_MRTG_GUI.bat`) ke PC Database. "
                "Saat dijalankan, launcher otomatis menarik `streamlit_app.py` terbaru dari GitHub "
                "dan membuka dashboard ini."
            )
