"""
Lapisan data katalog arca.

Semua teks katalog ada di catalog/arca.json, jadi mengubah isi katalog tidak
perlu menyentuh kode tampilan. File pendukung dicari berdasarkan `id` arca:

  catalog/covers/<id>.jpg                                 foto sampul (opsional)
  catalog/models/<id>/cameras.json                        sudut pandang awal
  catalog/models/<id>/point_cloud/iteration_N/object.ply        model 3D objek saja
  catalog/models/<id>/point_cloud/iteration_N/point_cloud.ply   model 3D scene penuh

Isi folder models/<id>/ cukup disalin dari folder output/ hasil pipeline.
Bila object.ply ada (opsi "Objek utama saja"), itu yang ditampilkan.
Panduan lengkap: bagian 10 di docs/Dokumentasi_Kode_SplatForge3D.docx
"""

import json
from dataclasses import dataclass
from pathlib import Path

from core import config


COVER_EXTENSIONS = (".jpg", ".jpeg", ".png")
# Urutan pilihan model di satu folder iterasi: objek saja dulu, lalu scene penuh
MODEL_FILES = ("object.ply", "point_cloud.ply")
REQUIRED_FIELDS = ("id", "nama", "kerajaan", "tahun", "lokasi", "sejarah")


class CatalogError(Exception):
    """arca.json tidak ada atau isinya tidak valid."""


@dataclass(frozen=True)
class Arca:
    id: str
    nama: str
    kerajaan: str
    tahun: str
    lokasi: str
    sejarah: str

    @property
    def cover_path(self):
        """Path foto sampul, atau None kalau belum ada."""
        for extension in COVER_EXTENSIONS:
            path = config.CATALOG_DIR / "covers" / f"{self.id}{extension}"
            if path.is_file():
                return path
        return None

    @property
    def model_path(self):
        """Path .ply dengan iterasi tertinggi, atau None kalau belum ada."""
        return latest_iteration_ply(config.CATALOG_DIR / "models" / self.id)


def latest_iteration_ply(model_dir):
    """
    Model di point_cloud/iteration_N/ dengan N terbesar: object.ply bila ada,
    selain itu point_cloud.ply.
    """
    candidates = []

    for folder in Path(model_dir).glob("point_cloud/iteration_*"):
        suffix = folder.name.rsplit("_", 1)[-1]
        if not suffix.isdigit():
            continue
        for name in MODEL_FILES:
            if (folder / name).is_file():
                candidates.append((int(suffix), folder / name))
                break

    return max(candidates)[1] if candidates else None


def load_catalog():
    """Baca arca.json dan kembalikan daftar objek Arca."""
    path = config.CATALOG_DIR / "arca.json"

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
