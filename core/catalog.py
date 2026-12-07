"""
Lapisan data katalog arca resmi.

Semua teks katalog ada di catalog/arca.json, jadi mengubah isi katalog tidak
perlu menyentuh kode tampilan. File pendukung dicari berdasarkan `id` arca:

  catalog/covers/<id>.jpg                                 foto sampul (opsional)
  catalog/models/<id>/cameras.json                        sudut pandang awal
  catalog/models/<id>/point_cloud/iteration_N/object.ply        model 3D objek saja
  catalog/models/<id>/point_cloud/iteration_N/point_cloud.ply   model 3D scene penuh

Isi folder models/<id>/ cukup disalin dari folder output/ hasil pipeline.
Bila object.ply ada (opsi "Objek utama saja"), itu yang ditampilkan.
Panduan lengkap: bagian 10 di docs/Dokumentasi_Kode_SplatForge3D.docx

Katalog ini HANYA diubah developer. Aplikasi tidak pernah menulis ke sini
(model milik pengguna ada di core/user_catalog.py), dan aplikasi terpasang
memeriksa setiap file terhadap segel yang dibuat main.spec saat build: file
yang diubah atau ditambahkan di luar build tidak ditampilkan.
"""

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from core import config

try:
    # Dibuat main.spec saat build: {path relatif di catalog/: (sha256, ukuran)}
    from catalog_seal import FILES as SEALED_FILES
except ImportError:
    # Dijalankan dari source: developer bebas mengubah folder catalog/
    SEALED_FILES = None


COVER_EXTENSIONS = (".jpg", ".jpeg", ".png")
# Urutan pilihan model di satu folder iterasi: objek saja dulu, lalu scene penuh
MODEL_FILES = ("object.ply", "point_cloud.ply")
REQUIRED_FIELDS = ("id", "nama", "kerajaan", "tahun", "lokasi", "sejarah")

# File sebesar ini ke bawah dicek SHA-256-nya; yang lebih besar (model .ply
# ratusan MB) cukup dicek ukurannya agar katalog tetap cepat dibuka.
FULL_HASH_LIMIT = 16 * 1024 * 1024

TAMPERED_MESSAGE = (
    "Katalog arca resmi telah diubah di luar aplikasi. "
    "Pasang ulang SplatForge3D untuk memulihkannya."
)


class CatalogError(Exception):
    """arca.json tidak ada atau isinya tidak valid."""


def developer_mode():
    """True saat dijalankan dari source: katalog resmi boleh diubah."""
    return SEALED_FILES is None


@lru_cache(maxsize=None)
def _matches_seal(path):
    relative = Path(path).relative_to(config.CATALOG_DIR).as_posix()
    expected = SEALED_FILES.get(relative)
    if expected is None:
        return False

    digest, size = expected
    try:
        if Path(path).stat().st_size != size:
            return False
        if size > FULL_HASH_LIMIT:
            return True
        return hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    except OSError:
        return False


def is_official_file(path):
    """File katalog resmi ini dibuat developer (tidak diubah setelah build)."""
    if SEALED_FILES is None:
        return Path(path).is_file()
    return Path(path).is_file() and _matches_seal(str(path))


@dataclass(frozen=True)
class Arca:
    id: str
    nama: str
    kerajaan: str
    tahun: str
    lokasi: str
    sejarah: str

    # Katalog resmi: tidak dapat diubah dari aplikasi.
    editable = False

    @property
    def cover_path(self):
        """Path foto sampul, atau None kalau belum ada."""
        for extension in COVER_EXTENSIONS:
            path = config.CATALOG_DIR / "covers" / f"{self.id}{extension}"
            if is_official_file(path):
                return path
        return None

    @property
    def model_path(self):
        """Path .ply dengan iterasi tertinggi, atau None kalau belum ada."""
        return latest_iteration_ply(config.CATALOG_DIR / "models" / self.id, accept=is_official_file)


def latest_iteration_ply(model_dir, accept=Path.is_file):
    """
    Model di point_cloud/iteration_N/ dengan N terbesar: object.ply bila ada,
    selain itu point_cloud.ply. `accept` menyaring file yang boleh dipakai.
    """
    candidates = []

    for folder in Path(model_dir).glob("point_cloud/iteration_*"):
        suffix = folder.name.rsplit("_", 1)[-1]
        if not suffix.isdigit():
            continue
        for name in MODEL_FILES:
            if accept(folder / name):
                candidates.append((int(suffix), folder / name))
                break

    return max(candidates)[1] if candidates else None


def load_catalog():
    """Baca arca.json dan kembalikan daftar objek Arca."""
    path = config.CATALOG_DIR / "arca.json"

    if path.is_file() and not is_official_file(path):
        raise CatalogError(TAMPERED_MESSAGE)

    try:
        with open(path, encoding="utf-8") as f:
            entries = json.load(f)["arca"]
    except OSError as e:
        raise CatalogError(f"File katalog tidak dapat dibuka: {e}") from e
    except (ValueError, KeyError, TypeError) as e:
        raise CatalogError(f"Format arca.json tidak valid: {e}") from e

    catalog = []

    for number, entry in enumerate(entries, start=1):
        missing = [field for field in REQUIRED_FIELDS if not entry.get(field)]
        if missing:
            raise CatalogError(f"Arca ke-{number} belum mengisi: {', '.join(missing)}")
        catalog.append(Arca(**{field: entry[field] for field in REQUIRED_FIELDS}))

    return catalog
