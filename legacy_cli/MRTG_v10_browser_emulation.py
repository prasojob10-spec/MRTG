import getpass
import os
import time
from bs4 import BeautifulSoup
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

    # Ekstrak CSRF Token Login
    soup_login = BeautifulSoup(init_res.text, "html.parser")
    csrf_token = ""
    token_element = soup_login.find("input", {"name": "__csrf_magic"})
    if token_element:
        csrf_token = token_element.get("value", "")

    # Payload Login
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
        print("[-] Login Gagal! Periksa kembali Username atau Password Cacti Anda.")
        return None

    print("[+] Login Berhasil! Memulai mesin emulasi browser...\n")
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

        try:
            # LANGKAH 1: Ambil form utuh langsung dari halaman server (Refresh Session)
            # Ini memastikan token dan struktur form selalu valid di mata Cacti
            page_res = session.get(GRAPH_URL, verify=False, timeout=10)
            page_soup = BeautifulSoup(page_res.text, "html.parser")
            
            # Cari formulir pencarian grafik Cacti
            form = page_soup.find("form", id="form_graph_view")
            if not form:
                form = page_soup.find("form") # Fallback jika ID form berbeda
            
            form_data = {}
            if form:
                # Kloning seluruh inputan form secara mekanis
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
            
            # LANGKAH 2: Masukkan target pencarian (seperti manusia mengetik di form)
            if "filter" in form_data: form_data["filter"] = crt_code
            if "search" in form_data: form_data["search"] = crt_code
            if "host_id" in form_data: form_data["host_id"] = "-1" # Device: Any
            if "graph_template_id" in form_data: form_data["graph_template_id"] = "-1"
            if "action" not in form_data: form_data["action"] = "preview"
            
            # Fallback jika form gagal dikloning (darurat)
            if not form_data:
                csrf_backup = page_soup.find("input", {"name": "__csrf_magic"})
                form_data = {
                    "__csrf_magic": csrf_backup.get("value", "") if csrf_backup else "",
                    "action": "preview",
                    "filter": crt_code,
                    "host_id": "-1",
                    "graph_template_id": "-1"
                }

            # LANGKAH 3: Submit Form (Tekan Enter)
            search_res = session.post(GRAPH_URL, data=form_data, verify=False, timeout=10)
            html_result = search_res.text.lower()
            
            # LANGKAH 4: Analisis Hasil berdasarkan Gambar dari User
            # Deteksi Teks Bar Hijau "No Graphs Found"
            if "no graphs found" in html_result or "no records found" in html_result:
                status = "BELUM DIBUAT"
                print("❌ BELUM DIBUAT")
            else:
                # Hapus form/input pencarian agar tidak menebak kata kunci yang nyangkut di search bar
                soup_result = BeautifulSoup(search_res.text, "html.parser")
                for el in soup_result(["form", "input", "select", "option", "script", "style"]):
                    el.decompose()
                
                # Cek teks judul yang tersisa (Judul Grafik)
                clean_text = soup_result.get_text().lower()
                
                if crt_code.lower() in clean_text:
                    status = "SUDAH DIBUAT"
                    print("✅ SUDAH DIBUAT")
                else:
                    status = "BELUM DIBUAT"
                    print("❌ BELUM DIBUAT")

        except Exception as e:
            status = f"ERROR ({str(e)})"
            print("⚠️ ERROR Pengecekan")

        results.append({"Customer_ID": crt_code, "Status_MRTG": status})
        time.sleep(1)  # Istirahat 1 detik untuk menjaga kestabilan Cacti

    return results


if __name__ == "__main__":
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    print("=== CACTI MRTG EXCEL CHECKER (ULTIMATE BROWSER EMULATION V10) ===")

    if not os.path.exists(INPUT_EXCEL):
        print(f"[-] File tidak ditemukan di lokasi: '{INPUT_EXCEL}'")
        exit()

    try:
        df = pd.read_excel(INPUT_EXCEL, header=None)
        list_crt = []
        kolom_ditemukan = None

        for col in df.columns:
            sampel_data = df[col].dropna().astype(str).tolist()
            if any(val.strip().upper().startswith("CRT") for val in sampel_data):
                kolom_ditemukan = col
                list_crt = [v.strip() for v in sampel_data if v.strip().upper().startswith("CRT")]
                break

        if kolom_ditemukan is not None and len(list_crt) > 0:
            print(f"[+] Berhasil mendeteksi kolom CRT pada Kolom Indeks ke-{kolom_ditemukan}.")
            print(f"[+] Total data CRT yang siap dicek: {len(list_crt)} data.")
        else:
            print("[-] Gagal menemukan kolom CRT.")
            exit()
    except Exception as e:
        print(f"[-] Gagal membaca file Excel: {e}")
        exit()

    print(f"Username: {USERNAME}")
    cacti_password = getpass.getpass("Masukkan Password Cacti Anda: ")

    if not cacti_password:
        print("[-] Password tidak boleh kosong.")
    else:
        hasil_cek = check_cacti_graphs(list_crt, cacti_password)

        if hasil_cek:
            print("\n[+] Mengonversi dan menyimpan hasil pencarian...")
            df_output = pd.DataFrame(hasil_cek)
            df_output.to_excel(OUTPUT_EXCEL, index=False)
            print(f"[🏆] Selesai! Hasil pengecekan akurat telah disimpan di: '{OUTPUT_EXCEL}'")