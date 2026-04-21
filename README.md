# repliz scheduler python

CLI Python untuk menggantikan script PowerShell scheduler, khusus untuk **Mode 2** dan **Mode 3**.
Cocok dijalankan di laptop, VPS, atau Termux Android.

## Fitur
- Mode 1 dihapus total.
- Maia dihapus total.
- Upload ke storage S3-compatible tetap dipakai.
- Schedule ke Repliz tetap dipakai.
- Metadata diambil dari 1 file `.txt` di root output.
- Upload cache disimpan di `upload_cache.json`.
- Failed log disimpan di `failed.json`.

## Struktur root output
Script hanya memindai folder yang ditentukan oleh `paths.outputRoot` di `config.json`.

Contoh:
- laptop Linux/macOS: `/home/dimas/videos`
- Windows: `D:/videos`
- Termux: `/storage/emulated/0/Download/videos`
- relatif ke folder project: `./videos`

Di folder itu harus ada:
- **12 file video** dengan ekstensi `.mp4` atau `.mov`
- **1 file `.txt`** untuk metadata

### Format file txt
```text
Title : Judul posting
Description : Deskripsi posting
baris kedua deskripsi kalau perlu
```

Description mendukung multiline.

## Mode 2
Mode 2 memakai tepat **12 video** dan mapping akun tetap:
- video 1-3 -> akun nomor 3
- video 4-6 -> akun nomor 4
- video 7-9 -> akun nomor 5
- video 10-12 -> akun nomor 6

Urutan video berdasarkan **alfabetis nama file**.

Jam schedule tetap:
- 08:00
- 11:00
- 16:00

Total hasil: **12 schedule**.

## Mode 3
Mode 3 memakai tepat **12 video** dan **1 akun** yang dipilih manual.

Preset interval:
- preset 1: 08:00 sampai 19:00
- preset 2: 09:00 sampai 20:00

## Instalasi
### Laptop / server
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp config.example.json config.json
python main.py
```

### Termux
```bash
pkg update -y
pkg install -y python git
termux-setup-storage
pip install -r requirements.txt
cp config.example.json config.json
python main.py
```

## Catatan config
Isi `config.json` berdasarkan endpoint dan credential milikmu.
Tidak perlu field thumbnail.

## Catatan perilaku
- Jika URL video masih valid di `upload_cache.json`, upload akan dilewati.
- Jika upload atau schedule gagal, detailnya masuk ke `failed.json`.
- Preview akan ditampilkan sebelum eksekusi final.
