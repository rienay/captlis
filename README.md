# Captlis — AI Generator Skrip Viral (Versi Mobile-Friendly)

Versi ini sudah disesuaikan supaya:
- ✅ Enak dibuka & dipakai di HP (layout satu kolom, tombol besar, tidak ada elemen "nyangkut" saat scroll)
- ✅ Tidak bikin sakit mata (tema gelap dilembutkan, ada juga tema terang — tinggal pencet tombol 🌙/☀️ di pojok kanan atas)
- ✅ Bisa "didownload" / dipasang ke layar HP seperti aplikasi (PWA) via tombol "⬇️ Pasang"
- ✅ Bisa di-deploy gratis ke internet (Render.com)

Backend & logika generate kontennya **tidak diubah** — tetap pakai engine lokal gratis tanpa API key,
atau bisa disambungkan ke Google Gemini / Groq lewat tombol ⚙️ Pengaturan AI di aplikasi.

---

## 1. Coba dulu di komputer sendiri (opsional)

```bash
pip install -r requirements.txt
python app.py
```

Buka `http://127.0.0.1:5055` di browser.

---

## 2. Deploy GRATIS ke internet (Render.com) — paling direkomendasikan

Render punya paket gratis untuk web service seperti ini dan tidak memblokir koneksi keluar
(jadi fitur ambil info link produk & API AI tetap jalan).

**Langkah-langkah:**

1. Buat akun gratis di https://render.com (bisa pakai akun GitHub).
2. Upload folder project ini ke repository GitHub baru (lewat web GitHub: "Add file → Upload files",
   atau pakai `git` kalau sudah biasa).
3. Di dashboard Render, klik **New +** → **Web Service**.
4. Pilih repository GitHub yang tadi dibuat.
5. Render akan otomatis membaca file `render.yaml` di project ini dan mengisi pengaturan:
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `gunicorn app:app`
   - Plan: **Free**
6. Klik **Create Web Service** / **Apply**, tunggu proses build selesai (1–3 menit).
7. Setelah selesai, Render kasih link publik seperti `https://captlis-xxxx.onrender.com` — itu link aplikasi kamu.

**Catatan paket gratis Render:** server akan "tidur" otomatis kalau tidak ada yang buka selama ±15 menit,
dan nanti bangun lagi otomatis (tunggu sekitar 30–50 detik) begitu ada yang buka linknya lagi. Ini wajar
untuk hosting gratis dan tidak merusak data/pengaturan.

### Alternatif gratis lain
- **Railway.app** — caranya mirip, tinggal connect repo GitHub, Railway otomatis mendeteksi `Procfile`.
- ⚠️ **Hindari PythonAnywhere free tier** untuk app ini — paket gratisnya memblokir koneksi keluar ke
  domain selain yang di-whitelist, jadi fitur ambil info link produk & AI gratis (Pollinations/Gemini/Groq)
  tidak akan jalan.

---

## 3. "Download" aplikasi di HP (PWA — tanpa Play Store/App Store)

Setelah aplikasi online (sudah dideploy), buka linknya di HP, lalu:

**Android (Chrome):**
- Akan muncul tombol **"⬇️ Pasang"** otomatis di pojok kanan atas, tinggal tap.
- Atau manual: menu titik tiga (⋮) → **"Tambahkan ke layar utama" / "Instal aplikasi"**.

**iPhone (Safari):**
- Tombol "Pasang" tidak akan muncul (keterbatasan Safari), tapi caranya manual tetap mudah:
  tap ikon **Share/Bagikan** (kotak dengan panah ke atas) → **"Tambah ke Layar Utama"**.

Setelah dipasang, ikon Captlis akan muncul di home screen HP seperti aplikasi biasa, bisa dibuka
tanpa browser bar, dan tetap konek ke server yang sama.

---

## 4. Struktur file

```
captlis/
├── app.py                 # Backend Flask (API scrape & generate)
├── requirements.txt        # Daftar library Python
├── Procfile                # Perintah start untuk hosting
├── render.yaml              # Konfigurasi otomatis untuk Render.com
├── templates/
│   └── index.html          # Halaman utama (mobile-friendly + tema terang/gelap)
└── static/
    ├── manifest.json        # Konfigurasi PWA (supaya bisa "diinstall")
    ├── sw.js                # Service worker (syarat teknis PWA)
    └── icons/               # Ikon aplikasi
```

---

## 5. Kalau mau pakai AI beneran (bukan cuma formula lokal)

Buka tombol **⚙️ Pengaturan AI** di aplikasi, pilih engine, lalu masukkan API Key gratis:
- Google Gemini: dapatkan di https://aistudio.google.com/apikey (key diawali `AIza...`)
- Groq: dapatkan di https://console.groq.com/keys (key diawali `gsk_...`)

Tanpa API key pun aplikasi tetap jalan penuh pakai "Smart Viral Formula" (generator lokal gratis).
