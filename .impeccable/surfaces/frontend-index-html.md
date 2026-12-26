---
version: 1
slug: "frontend-index-html"
primary_target: "frontend/index.html"
related_targets: ["frontend/styles.css","frontend/app.js"]
---

# Surface Brief — FindFace Lokal Workspace

- **Scope:** Full local web application (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, plus backend pagination support in `backend/main.py`)
- **Mode:** Operate
- **Audience:** Pengguna pribadi dan tim kecil di Windows pada kondisi cahaya campuran siang & malam yang mengelola arsip ribuan foto lokal.
- **Job:** Mendaftarkan orang (1–5 foto bahan + crop), memindai folder lokal, meninjau & mengoreksi wajah di galeri besar (7.400+ foto) dengan navigasi halaman & pemilih jumlah (`50`, `100`, `200`, `Tampilkan semua`) di toolbar atas, lalu menyortir otomatis ke folder tujuan.
- **Proof:** Data lokal asli (`data/findface.db`: 7.402 foto, orang terdaftar, subfolder kegiatan nyata, tombol Explorer native, model ONNX lokal).
- **Constraints:** 100% offline/lokal (font self-hosted di `frontend/fonts/`), Bahasa Indonesia, HTML/CSS/JS murni tanpa build step, pertahankan semua fitur eksisting.

## Direction contract

- **THESIS:** FindFace Lokal dirombak sebagai ruang kerja kurasi arsip bergaya *Galeri Kunsthalle* yang tegas, bebas silau, dan cepat dipindai — menolak gaya kloning galeri abu-abu standar berpil biru dan bayangan lembut dekoratif.
- **OWN-WORLD:** Sidebar arang gelap solid (`#14171A`) menopang kanvas alabaster hangat-dingin bebas silau (`#F2F3F0`) dengan permukaan panel `#FAFBF9`, garis pembatas 1px presisi (`#D8DBD6`), aksen kobalt sinyal (`#1D4ED8`) khusus aksi utama & seleksi aktif, hijau zamrud (`#15803D`) untuk kecocokan terverifikasi, tipografi *Schibsted Grotesk* bertabular angka, dan *JetBrains Mono* khusus path file serta dimensi piksel.
- **STORY:** Pengguna langsung melihat status arsip (total foto, cocok wajah, wajah terdeteksi, orang terdaftar), memilih 1+ orang dari strip potret atas, mengganti jendela tampilan (`50`, `100` default, `200`, `Semua`) serta berpindah halaman tepat di toolbar atas tanpa menggulir ke bawah, memeriksa & mengoreksi wajah langsung di Lightbox, lalu mengekspor ke folder terstruktur.
- **FIRST VIEWPORT:** Shell 2-kolom desktop (`248px` rail kiri gelap berisi merek, 4 menu berpenghitung tabular, kontrol akurasi kemiripan, status model AI; kolom utama berisi topbar pencarian + tombol *Pindai Foto* & *Daftarkan Orang*, pita telemetri 4 metrik tergaris 1px, strip filter orang horizontal berpotret tajam, toolbar galeri terpadu berisi filter folder + segmen `50 | 100 | 200 | Semua` + navigasi halaman atas, lalu grup folder kegiatan pertama dengan header bergaris bawah tegas 1.5px dan grid foto 4:3).
- **FORM:** Galeri Kunsthalle (Swiss Exhibition Catalog & Kunsthalle Signage), posisi daftar terurut #3, `seed:1a0a47c83fc23f42`, diperkuat dengan disiplin garis 1px presisi, segmen kontrol tabular atas, pengkodean lencana status wajah yang jelas, keterbacaan instan strip orang, dan telemetri satu pandang di pita atas.
- **FINISH:** "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
