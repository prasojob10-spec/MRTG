import getpass
import os
import time
import pandas as pd
import requests
import urllib3

# ==============================================================================
# CONFIGURATION
# ==============================================================================
CACTI_BASE_URL = "https://mrtg2.fiberstar.co.id/cacti"
LOGIN_URL = f"{CACTI_BASE_URL}/index.php"
GRAPH_URL = f"{CACTI_BASE_URL}/graph_view.php"

USERNAME = "noc"

# Lokasi File Input & Output (Absolute Path)
INPUT_EXCEL = r"D:\automation MRTG\data_customer.xlsx"
OUTPUT_EXCEL = r"D:\automation MRTG\hasil_pengecekan_cacti.xlsx"
# ==============================================================================


def check_cacti_graphs(customers, password):
    session = requests.Session()

    print("\n[+] Mengakses halaman login Cacti...")
    try:
        init_res = session.get(LOGIN_URL, verify=False, timeout=10)
    except Exception as e:
        print(f"[-] Gagal mengakses Cacti: {e}")
        return None

    # Ekstrak CSRF Token perlindungan Cacti jika ada
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(init_res.text, "html.parser")
    csrf_token = ""
    token_element = soup.find("input", {"name": "__csrf_magic"})
    if token_element:
        csrf_token = token_element.get("value", "")

    # Payload Autentikasi Login
    login_payload = {
        "login_username": USERNAME,
        "login_password": password,
        "action": "login",
    }
    if csrf_token:
        login_payload["__csrf_magic"] = csrf_token

    print("[+] Melakukan autentikasi...")
    login_res = session.post(LOGIN_URL, data=login_payload, verify=False)

    if "Invalid User Name/Password" in login_res.text or "login" in login_res.url:
        print(
            "[-] Login Gagal! Periksa kembali Username atau Password Cacti Anda."
        )
        return None

    print("[+] Login Berhasil! Memulai pengecekan data customer...\n")

    results = []

    for idx, crt_code in enumerate(customers, 1):
        crt_code = str(crt_code).strip()

        if not crt_code or crt_code == "nan":
            continue

        print(
            f"[*] [{idx}/{len(customers)}] Mengecek kode: {crt_code} ... ",
            end="",
            flush=True,
        )

        graph_found = False

        # Mencoba variasi parameter XHR/AJAX Cacti untuk menarik data grid grafik asli secara akurat
        ajax_parameters = [
            {
                "action": "ajax_graphs",
                "filter": crt_code,
                "host_id": "-1",
                "graph_template_id": "-1",
                "rows": "50",
            },
            {
                "action": "ajax_graphs",
                "search": crt_code,
                "host_id": "-1",
                "graph_template_id": "-1",
                "rows": "50",
            }
        ]

        for params in ajax_parameters:
            try:
                # Menembak langsung ke engine AJAX Cacti (Read-Only)
                ajax_res = session.get(
                    GRAPH_URL, params=params, verify=False, timeout=10
                )
                html_content = ajax_res.text.lower()

                # LOGIKA UTAMA: Cek kata kunci indikator berdasarkan gambar dari user
                if "no graphs found" in html_content or "no records found" in html_content:
                    # Jika server membalas dengan banner seperti di gambar_4.png, grafik pasti belum ada
                    graph_found = False
                    break
                elif crt_code.lower() in html_content:
                    # Karena respon AJAX tidak memuat form pencarian atas, jika kode CRT muncul di sini,
                    # itu artinya kode CRT tersebut valid tertulis pada judul grafik aktif (seperti gambar_3.png)
                    graph_found = True
                    break
            except Exception:
                continue

        # Penentuan Status Akhir
        if graph_found:
            status = "SUDAH DIBUAT"
            print("✅ SUDAH DIBUAT")
        else:
            status = "BELUM DIBUAT"
            print("❌ BELUM DIBUAT")

        results.append({"Customer_ID": crt_code, "Status_MRTG": status})
        time.sleep(1)  # Jeda aman 1 detik demi menjaga kestabilan server

    return results


if __name__ == "__main__":
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    print("=== CACTI MRTG EXCEL CHECKER (AJAX TARGET V8) ===")

    # 1. Validasi Keberadaan File Input
    if not os.path.exists(INPUT_EXCEL):
        print(
            f"[-] File tidak ditemukan di lokasi: '{INPUT_EXCEL}'\nPastikan lokasi dan nama file sudah benar."
        )
        exit()

    # 2. Pembacaan Excel secara otomatis & dinamis
    try:
        df = pd.read_excel(INPUT_EXCEL, header=None)
        list_crt = []
        kolom_ditemukan = None

        for col in df.columns:
            sampel_data = df[col].dropna().astype(str).tolist()
            if any(val.strip().upper().startswith("CRT") for val in sampel_data):
                kolom_ditemukan = col
                list_crt = [
                    v.strip()
                    for v in sampel_data
                    if v.strip().upper().startswith("CRT")
                ]
                break

        if kolom_ditemukan is not None and len(list_crt) > 0:
            print(
                f"[+] Berhasil mendeteksi kolom CRT pada Kolom Indeks ke-{kolom_ditemukan}."
            )
            print(f"[+] Total data CRT yang siap dicek: {len(list_crt)} data.")
        else:
            print(
                "[-] Gagal menemukan kolom yang berisi kode pelanggan 'CRT' di dalam Excel."
            )
            exit()

    except Exception as e:
        print(f"[-] Gagal membaca file Excel: {e}")
        exit()

    # 3. Input Password Tersembunyi
    print(f"Username: {USERNAME}")
    cacti_password = getpass.getpass("Masukkan Password Cacti Anda: ")

    if not cacti_password:
        print("[-] Password tidak boleh kosong.")
    else:
        # 4. Eksekusi
        hasil_cek = check_cacti_graphs(list_crt, cacti_password)

        if hasil_cek:
            # 5. Export Hasil ke File Excel Baru
            print("\n[+] Mengonversi dan menyimpan hasil pencarian...")
            df_output = pd.DataFrame(hasil_cek)
            df_output.to_excel(OUTPUT_EXCEL, index=False)
            print(
                f"[🏆] Selesai! Hasil pengecekan akurat telah disimpan di: '{OUTPUT_EXCEL}'"
            )