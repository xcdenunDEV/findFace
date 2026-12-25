# FindFace Lokal — Deteksi & Sortir Foto Wajah Instansi

Aplikasi web lokal (`localhost`) 100% gratis dan offline (tanpa API berbayar) untuk mendeteksi, mengelompokkan, dan menyortir dokumentasi foto instansi berdasarkan wajah orang yang didaftarkan.

## Fitur Utama
- **100% Lokal & Gratis**: Menggunakan model AI ONNX lokal (YuNet + ArcFace/SFace) yang berjalan langsung di CPU komputer ini tanpa koneksi cloud setelah model terunduh sekali.
- **Pendaftaran Orang (1–5 Foto Bahan)**: Daftarkan nama & jabatan orang beserta 1 hingga 5 foto bahan wajah (bisa beda sudut, pakai/tanpa kacamata) agar deteksi lebih akurat.
- **Pemindaian Rekursif + Cache Cerdas**: Pindai ribuan foto dari folder kegiatan beserta seluruh subfolder di dalamnya. Foto yang sudah dipindai tidak akan dipindai ulang. Menambah orang baru atau mengubah akurasi langsung mencocokkan ulang dalam hitungan milidetik.
- **Galeri ala Google Photos**: Filter berdasarkan 1 orang atau beberapa orang (mode *Salah Satu / OR* maupun *Bersama / AND*), filter per subfolder kegiatan, pencarian cepat, serta Lightbox dengan kotak wajah dan koreksi manual (*Bukan Orang Ini* / *Tandai Manual*).
- **Sortir Otomatis ke Folder**:
  ```
  [Folder Tujuan] \ [Nama Orang] \ [Nama Folder Sumber Foto] \ nama_foto.jpg
  ```
  Mendukung pratinjau struktur folder sebelum eksekusi, mode **Salin (Copy — aman)** atau **Pindah (Move)**, serta tombol buka langsung di Windows Explorer.

## Cara Menjalankan
1. Klik dua kali file **`start.bat`** di folder `G:\Dev\findFace`.
2. Browser akan terbuka otomatis ke alamat **`http://127.0.0.1:8000`**.
3. Langkah penggunaan:
   - Buka menu **Orang & Wajah** → klik **Daftarkan Orang Baru** → masukkan nama dan 1–5 foto bahan wajah.
   - Buka menu **Folder & Pindai** → pilih folder dokumentasi foto di komputer ini → klik **Tambahkan** & **Pindai**.
   - Lihat hasil di **Galeri Foto**, periksa/koreksi bila perlu, lalu buka **Sortir ke Folder** untuk menyalin foto ke folder sesuai struktur nama orang dan folder sumbernya.
