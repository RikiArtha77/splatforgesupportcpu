# Folder Katalog Arca (resmi)

Tempat menaruh file hasil pipeline agar tampil di tab **Arca Nusantara** pada
halaman Katalog aplikasi.

> **Hanya developer yang dapat mengubah katalog ini.** Aplikasi tidak punya
> tombol ubah/hapus untuk arca resmi. Saat build, `main.spec` mencatat
> sidik jari (SHA-256 + ukuran) setiap file katalog ke modul `catalog_seal`
> yang ikut terkompilasi di dalam exe. Aplikasi terpasang menolak file yang
> diubah atau ditambahkan setelah build: `arca.json` yang diubah memunculkan
> pesan "Katalog arca resmi telah diubah di luar aplikasi", sampul/model
> yang tidak cocok tidak ditampilkan. Untuk mengubah katalog: edit folder ini
> di source, lalu buat rilis baru dengan `python build.py`.
>
> Saat dijalankan dari source (`run.bat`), segel tidak ada sehingga folder
> ini bebas diubah. Halaman Katalog menandainya dengan "Mode developer".

Model milik pengguna **tidak** disimpan di sini, melainkan di tab
**Koleksi Saya** (`<workspace>/koleksi/`, lihat `core/user_catalog.py`).
Nama folder/file **harus sama dengan `id`** arca di `arca.json`.

```
catalog/
├── arca.json                     teks katalog (nama, kerajaan, tahun, lokasi, sejarah)
├── covers/
│   └── <id>.jpg                  foto sampul (.jpg / .jpeg / .png), opsional
└── models/
    └── <id>/
        ├── cameras.json          sudut pandang awal
        └── point_cloud/
            └── iteration_N/
                ├── object.ply        model objek saja (dipakai bila ada)
                └── point_cloud.ply   model scene penuh
```


1. Jalankan pipeline sampai selesai. Hasilnya ada di
   `workspace/projects/<nama_proyek>/output/`.
2. Salin `cameras.json` dan folder `point_cloud/` dari folder `output/` itu ke
   `catalog/models/<id>/`. Cukup iterasi tertinggi saja; file lain
   (`cfg_args`, `events.out.*`, `input.ply`, dst.) tidak diperlukan.
3. (Opsional) Taruh foto sampul di `catalog/covers/<id>.jpg`.
4. Buka ulang halaman Katalog. Tombol lihat 3D aktif bila model ditemukan.

Folder yang sudah disiapkan:

| id                    | Arca                              |
|-----------------------|-----------------------------------|
| `prajnaparamita`      | Arca Prajnaparamita               |
| `bhairawa`            | Arca Bhairawa                     |
| `dwarapala-singosari` | Arca Dwarapala Singosari          |
| `durga-kutri`         | Arca Durga Mahisasuramardini      |
| `buddha-mendut`       | Arca Buddha Candi Mendut          |

Arca baru: tambahkan entri di `arca.json`, lalu buat folder
`models/<id>/` dengan `id` yang sama.

Saat build (`main.spec`), hanya iterasi tertinggi (`object.ply` bila ada,
selain itu `point_cloud.ply`), `cameras.json`, dan foto sampul yang ikut
dibundel ke dalam exe.
