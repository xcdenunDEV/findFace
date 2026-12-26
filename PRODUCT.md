# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Pengguna pribadi dan tim kecil yang mengelola arsip foto lokal (kegiatan, acara, dokumentasi) di komputer Windows, bekerja di lingkungan cahaya campuran siang maupun malam. Tugas utamanya adalah mendaftarkan wajah orang yang dicari, memindai folder foto lokal, meninjau dan mengoreksi hasil pencocokan wajah di galeri, lalu menyortir foto-foto tersebut ke struktur folder rapi secara otomatis.

## Product Purpose

FindFace Lokal adalah aplikasi web lokal (`127.0.0.1:8000`) yang 100% offline dan gratis untuk mendeteksi, mengelompokkan, dan menyortir koleksi foto lokal berdasarkan wajah orang yang terdaftar menggunakan model AI ONNX lokal (YuNet + ArcFace/SFace). Keberhasilan berarti pengguna dapat menemukan foto seseorang dari ribuan file secara cepat, memverifikasi atau mengoreksi wajah langsung dari galeri tanpa mengganggu alur kerja, dan mengekspornya ke folder tujuan dengan struktur yang akurat dan aman.

## Positioning

Pengenalan wajah dan penyortiran foto 100% lokal di komputer pengguna tanpa unggah cloud, tanpa biaya API, dengan pencocokan ulang instan saat foto bahan atau ambang akurasi diubah, serta ekspor otomatis ke struktur folder `[Folder Tujuan] \ [Nama Orang] \ [Nama Folder Sumber Foto] \ nama_foto.jpg`.

## Operating Context

- Berjalan lokal di Windows melalui `run.py` / `start.bat` (FastAPI backend + SQLite + static HTML/CSS/JS frontend).
- Menangani koleksi foto besar secara rekursif (terindeks dalam `data/findface.db` dengan thumbnail dan potongan wajah lokal).
- Digunakan di lingkungan kerja campuran siang dan malam oleh individu atau tim kecil.
- Terintegrasi langsung dengan dialog pemilih folder native Windows dan pembukaan lokasi file/folder di Windows Explorer.

## Capabilities and Constraints

- **100% Offline & Lokal:** Tidak bergantung pada CDN eksternal wajib untuk fungsi maupun aset kritis; seluruh aset dan font harus dapat bekerja lokal/self-hosted.
- **Stack:** Backend FastAPI Python + frontend HTML, CSS, dan JavaScript murni (tanpa framework berat atau build step eksternal).
- **Bahasa:** Seluruh antarmuka dan pesan sistem dalam Bahasa Indonesia.
- **Empat Menu Utama:**
  1. **Galeri Foto:** Filter multi-orang (mode `Salah Satu (OR)` dan `Bersama (AND)`), filter folder sumber & subfolder kegiatan, filter hanya foto cocok wajah, pencarian nama file/folder, pengelompokan foto per subfolder kegiatan, kontrol jumlah tampilan (`50`, `100` [default], `200`, `Tampilkan semua`) dan navigasi halaman di toolbar atas galeri (tanpa paginasi bawah), serta **Lightbox** dengan kotak deteksi wajah interaktif (daftar langsung wajah baru, tandai manual ke orang terdaftar, jadikan foto bahan tambahan, tolak kecocokan, buka di Windows Explorer).
  2. **Orang & Wajah:** Manajemen profil orang (1–5 foto bahan wajah per orang), modal unggah drag-and-drop, serta pemotong wajah interaktif berbasis HTML5 Canvas (rasio 1:1 & bebas, putar 90°, pratinjau langsung).
  3. **Folder & Pindai:** Tambah folder sumber lokal via input path atau Windows Folder Picker, pemindaian rekursif dengan cache cerdas, banner progres langsung, metrik pemindaian, cocokkan ulang cepat, serta kontrol slider ambang akurasi kemiripan.
  4. **Sortir ke Folder:** Pilih orang, pilih folder tujuan, filter folder sumber opsional, mode `Salin (Copy)` aman atau `Pindah (Move)`, opsi pertahankan sub-tingkatan folder, pratinjau pohon struktur folder sebelum eksekusi, hasil ekspor, dan riwayat sorting.
- **Keamanan Data:** Pemindaian hanya membaca file foto asli; tidak mengubah atau menghapus file sumber kecuali pengguna secara eksplisit memilih mode `Pindah (Move)` saat sortir dengan konfirmasi.

## Brand Commitments

- Nama produk: **FindFace Lokal**.
- Semua fitur inti, alur kerja Bahasa Indonesia, dan sifat 100% offline/lokal wajib dipertahankan.

## Evidence on Hand

- Basis data lokal aktif dengan indeks foto, thumbnail, potongan wajah, dan referensi di `data/findface.db`, `data/thumbs/`, `data/faces/`, `data/references/`.
- Implementasi aplikasi penuh di `backend/` dan `frontend/`.

## Product Principles

- **Kecepatan & Kejelasan Arsip Besar:** Menjelajahi ratusan hingga ribuan foto harus terasa ringan, jelas konteks foldernya, dan bebas navigasi berulang ke dasar halaman.
- **Privasi & Kemandirian Lokal:** Semua pemrosesan, model AI, dan antarmuka bekerja sepenuhnya di mesin lokal tanpa ketergantungan jaringan eksternal.
- **Kontrol Penuh atas Akurasi:** Pengguna selalu dapat melihat bukti kecocokan (kotak wajah & persentase), memperbaiki salah deteksi, menambah foto bahan, dan menyesuaikan ambang kemiripan secara instan.
- **Aman terhadap File Asli:** Operasi baca/indeks dan mode sortir default menjaga keutuhan berkas foto sumber.
