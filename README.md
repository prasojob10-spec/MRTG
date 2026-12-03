# Cacti MRTG Graph Checker (GUI + MySQL + GitHub Launcher)

Aplikasi berbasis **Streamlit GUI** untuk mengecek apakah grafik pelanggan (`CRT...`) sudah dibuat di server Cacti MRTG atau belum, sekaligus menyimpan status master pelanggan & riwayat pengecekan ke database **MySQL / MariaDB** di PC Database.

---

## Arsitektur Sistem (Konsep GitHub -> PC Database)

```
[ Repositori GitHub ]
  ├── streamlit_app.py        <-- Kode utama aplikasi (selalu terpusat di GitHub)
  ├── .streamlit/config.toml  <-- Konfigurasi tema tampilan GUI
  ├── schema.sql              <-- Skema tabel MySQL / MariaDB
  └── requirements.txt
          │
          │ (Otomatis ditarik via Raw GitHub / git pull setiap dibuka)
          ▼
[ PC Database (XAMPP / Laragon / MySQL) ]
  └── Folder Launcher (Cukup 3 file kecil):
        ├── Start_MRTG_GUI.bat      <-- Klik 2x untuk menjalankan aplikasi
        ├── launcher.py             <-- Pemanggil kode terbaru dari GitHub
        ├── launcher_config.json    <-- Setting alamat repo GitHub Anda
        └── db_config.json          <-- Otomatis dibuat lokal (aman, tidak tertimpa update)
```

---

## Langkah 1: Upload Kode ke GitHub

Upload folder ini ke repositori GitHub Anda (file `.xlsx` dan `db_config.json` sudah otomatis dikecualikan oleh `.gitignore` agar data pelanggan & password database tetap aman):

```powershell
git init
git add .
git commit -m "Initial release Cacti MRTG GUI & GitHub Launcher"
git branch -M main
git remote add origin https://github.com/prasojob10-spec/MRTG.git
git push -u origin main
```

---

## Langkah 2: Setup di PC Database (Hanya Sekali)

1. Pastikan di **PC Database** sudah terpasang:
   - **Python 3.10+** (centang *Add Python to PATH* saat instalasi)
   - **MySQL / MariaDB** (misalnya dari **XAMPP**, **Laragon**, atau MySQL Server) dalam kondisi **Start / Running**.
2. Salin isi folder **`pc_database_launcher/`** ke PC Database (misalnya ke `D:\MRTG_Launcher\`):
   - `Start_MRTG_GUI.bat`
   - `launcher.py`
   - `launcher_config.json`
3. File `launcher_config.json` sudah terisi otomatis ke repositori `prasojob10-spec/MRTG`:
   ```json
   {
     "github_repo": "prasojob10-spec/MRTG",
     "github_branch": "main",
     "github_token": "",
     "app_entry_file": "streamlit_app.py",
     "theme_config_file": ".streamlit/config.toml",
     "streamlit_port": 8501,
     "allow_lan_access": false,
     "auto_install_dependencies": true
   }
   ```
   > **Tips:**
   > - Jika repositori GitHub Anda dibuat **Private**, isi `"github_token"` dengan *Personal Access Token* GitHub Anda.
   > - Jika ingin dashboard di PC Database bisa dibuka juga dari browser PC rekan satu jaringan LAN, ubah `"allow_lan_access": true`.

4. Klik 2x **`Start_MRTG_GUI.bat`** (Anda juga bisa membuat *Shortcut* ke Desktop).
   - Pertama kali dijalankan, launcher otomatis memasang library Python yang belum ada (`streamlit`, `pymysql`, `openpyxl`, dll.) dan menarik `streamlit_app.py` terbaru dari GitHub.
5. Di tampilan GUI browser yang terbuka:
   - Buka tab **Pengaturan database & GitHub**.
   - Sesuaikan Host (`127.0.0.1`), Port (`3306`), User (`root`), Password MySQL, dan nama database (`mrtg_checker_db`).
   - Klik tombol **Simpan & buat database + tabel otomatis**. Database dan tabel langsung siap dipakai tanpa perlu import manual di phpMyAdmin.

---

## Fitur Utama GUI

- **Engine Emulasi Cacti V10**: Mengambil sesi & CSRF token Cacti secara dinamis untuk hasil verifikasi `SUDAH DIBUAT` / `BELUM DIBUAT` yang akurat.
- **3 Mode Input Pengecekan**:
  1. **Upload File Excel (`.xlsx`)**: Mendeteksi otomatis kolom kode `CRT...` (baik format export WO tanpa header 11 kolom maupun Excel biasa) dan menyimpan informasi pendukung (`No WO`, `Nama Pelanggan`, `Site`, `Layanan`, `Bandwidth`, `PIC`).
  2. **Input Manual**: Tempel daftar kode `CRT` langsung untuk pengecekan cepat.
  3. **Tarik dari Database MySQL**: Cek ulang seluruh pelanggan yang statusnya masih `BELUM DIBUAT` di database tanpa perlu upload Excel lagi.
- **Master Database & Filter Interaktif**: Cari berdasarkan kode CRT, nomor WO, nama pelanggan, layanan, atau PIC; buka link grafik Cacti langsung dalam 1 klik; cek ulang baris tertentu; atau export ke Excel kapan saja.
- **Riwayat Audit Batch**: Mencatat log waktu pengecekan, sumber file, dan jumlah grafik per sesi pengecekan.
