"""
Koleksi Saya: model 3D yang ditambahkan pengguna sendiri.

Berbeda dengan katalog arca resmi (core/catalog.py) yang hanya diubah
developer, koleksi ini bebas ditambah, diubah, dan dihapus pengguna. Setiap
model disalin ke foldernya sendiri, jadi tetap bisa dibuka meski folder hasil
proses aslinya dipindah atau dihapus:

  <workspace>/koleksi/<id>/
    koleksi.json                              nama, keterangan, tanggal, sumber
    cover.jpg | cover.png                     foto sampul (opsional)
    cameras.json                              sudut pandang awal (bila ada)
    point_cloud/iteration_N/object.ply        model (atau point_cloud.ply)
    point_cloud/iteration_N/object.json       info objek (bila object.ply)

Semua penulisan dijaga agar hanya terjadi di dalam USER_CATALOG_DIR, sehingga
katalog resmi tidak mungkin tersentuh dari sini.
"""

import json
import shutil
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from core import config
from core.catalog import COVER_EXTENSIONS, MODEL_FILES, latest_iteration_ply
from core.project import sanitize_folder_name


META_NAME = "koleksi.json"
COVER_NAME = "cover"
NAME_MAX = 80
TEMP_PREFIX = ".baru_"

MONTHS = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)


class UserCatalogError(Exception):
    """Model tidak dapat ditambahkan, diubah, atau dihapus."""


@dataclass(frozen=True)
class KoleksiItem:
    id: str
    nama: str
    keterangan: str
    dibuat: str      # ISO, untuk urutan
    sumber: str      # nama proyek / file asal, untuk ditampilkan

    editable = True

    @property
    def folder(self):
        return config.USER_CATALOG_DIR / self.id

    @property
    def cover_path(self):
        for extension in COVER_EXTENSIONS:
            path = self.folder / f"{COVER_NAME}{extension}"
            if path.is_file():
                return path
        return None

    @property
    def model_path(self):
        return latest_iteration_ply(self.folder)

    @property
    def tanggal(self):
        """Tanggal ditambahkan, misalnya "1 Desember 2026"."""
        try:
            moment = datetime.fromisoformat(self.dibuat)
        except ValueError:
            return self.dibuat
        return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}"


@dataclass(frozen=True)
class PipelineResult:
    """Satu hasil proses di folder projects/ yang bisa ditambahkan ke koleksi."""
    project: str
    ply_path: Path
    modified: float

    @property
    def label(self):
        iteration = self.ply_path.parent.name.replace("iteration_", "iterasi ")
        kind = "objek utama" if self.ply_path.name == "object.ply" else "scene penuh"
        return f"{self.project}  ·  {iteration}  ·  {kind}"


# =========================
# BACA
# =========================
def load_user_catalog():
    """Semua model di Koleksi Saya, yang terbaru dulu."""
    items = []

    if not config.USER_CATALOG_DIR.is_dir():
        return items

    for folder in config.USER_CATALOG_DIR.iterdir():
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        try:
            with open(folder / META_NAME, encoding="utf-8") as f:
                meta = json.load(f)
            items.append(KoleksiItem(
                id=folder.name,
                nama=str(meta.get("nama") or folder.name),
                keterangan=str(meta.get("keterangan") or ""),
                dibuat=str(meta.get("dibuat") or ""),
                sumber=str(meta.get("sumber") or ""),
            ))
        except (OSError, ValueError, AttributeError):
            continue  # folder rusak/setengah jadi tidak ikut ditampilkan

    return sorted(items, key=lambda item: item.dibuat, reverse=True)


def find_pipeline_results():
    """
    Hasil terakhir setiap proyek di folder projects/, yang terbaru dulu,
    agar pengguna tidak perlu mencari file .ply folder demi folder.
    """
    results = []

    if not config.PROJECTS_DIR.is_dir():
        return results

    for project in config.PROJECTS_DIR.iterdir():
        if not project.is_dir():
            continue
        ply = latest_iteration_ply(project / "output")
        if ply is None:
            continue
        try:
            modified = ply.stat().st_mtime
        except OSError:
            continue
        results.append(PipelineResult(project.name, ply, modified))

    return sorted(results, key=lambda result: result.modified, reverse=True)


def suggested_name(ply_path):
    """Nama awal di formulir: nama proyek, atau nama file .ply."""
    ply = Path(ply_path)
    name = _source_name(ply)
    if name == ply.name:
        name = ply.stem
    return name.replace("_", " ").strip()[:NAME_MAX]


# =========================
# TULIS
# =========================
def add_item(ply_path, nama, keterangan="", cover=None):
    """
    Salin model (dan cameras.json/object.json bila ada) ke koleksi. Dibangun
    di folder sementara lalu di-rename, jadi tidak ada entri setengah jadi.
    Bisa lama untuk .ply besar: panggil dari thread lain.
    """
    ply = Path(ply_path)
    nama = _clean_name(nama)
    if not ply.is_file():
        raise UserCatalogError(f"File model tidak ditemukan:\n{ply}")
    _check_cover(cover)

    item_id = _unique_id(nama)
    temp = _guard(config.USER_CATALOG_DIR / f"{TEMP_PREFIX}{item_id}")
    shutil.rmtree(temp, ignore_errors=True)

    root, iteration = _model_layout(ply)
    model_name = ply.name if ply.name in MODEL_FILES else "point_cloud.ply"
    target = temp / "point_cloud" / iteration
    item = KoleksiItem(
        id=item_id,
        nama=nama,
        keterangan=keterangan.strip(),
        dibuat=datetime.now().isoformat(timespec="seconds"),
        sumber=_source_name(ply),
    )

    try:
        target.mkdir(parents=True)
        shutil.copyfile(ply, target / model_name)

        info = ply.with_name("object.json")
        if model_name == "object.ply" and info.is_file():
            shutil.copyfile(info, target / info.name)

        cameras = root / "cameras.json"
        if cameras.is_file():
            shutil.copyfile(cameras, temp / cameras.name)

        if cover:
            _copy_cover(cover, temp)

        _write_meta(temp, item)
        temp.rename(_guard(item.folder))
    except OSError as e:
        shutil.rmtree(temp, ignore_errors=True)
        raise UserCatalogError(f"Model tidak dapat disalin ke koleksi:\n{e}") from e

    return item


KEEP_COVER = object()


def update_item(item, nama, keterangan, cover=KEEP_COVER):
    """
    Ubah nama/keterangan. cover: KEEP_COVER (tidak berubah), None (hapus
    sampul), atau path foto baru.
    """
    updated = replace(item, nama=_clean_name(nama), keterangan=keterangan.strip())
    folder = _guard(item.folder)
    if cover and cover is not KEEP_COVER and Path(cover).resolve().parent == folder:
        cover = KEEP_COVER  # foto yang dipilih adalah sampul yang sudah ada
    if cover is not KEEP_COVER:
        _check_cover(cover)

    try:
        if cover is not KEEP_COVER:
            _remove_cover(folder)
            if cover:
                _copy_cover(cover, folder)
        _write_meta(folder, updated)
    except OSError as e:
        raise UserCatalogError(f"Perubahan tidak dapat disimpan:\n{e}") from e

    return updated


def delete_item(item):
    folder = _guard(item.folder)
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        pass
    except OSError as e:
        raise UserCatalogError(f"Model tidak dapat dihapus:\n{e}") from e


# =========================
# INTERNAL
# =========================
def _guard(path):
    """Pastikan path ada di dalam folder koleksi, bukan katalog resmi."""
    root = config.USER_CATALOG_DIR.resolve()
    resolved = Path(path).resolve()
    if resolved == root or root not in resolved.parents:
        raise UserCatalogError(f"Lokasi di luar Koleksi Saya ditolak: {path}")
    return resolved


def _clean_name(nama):
    nama = " ".join((nama or "").split())[:NAME_MAX]
    if not nama:
        raise UserCatalogError("Nama model belum diisi.")
    return nama


def _unique_id(nama):
    base = sanitize_folder_name(nama).lower() or "model"
    candidate, number = base, 2
    while (config.USER_CATALOG_DIR / candidate).exists():
        candidate = f"{base}_{number}"
        number += 1
    return candidate


def _model_layout(ply):
    """
    (folder akar hasil, nama folder iterasi). Hasil pipeline:
    <root>/point_cloud/iteration_N/<file>.ply; file lain dianggap iterasi 1.
    """
    iteration = ply.parent
    suffix = iteration.name.rsplit("_", 1)[-1]
    if iteration.parent.name == "point_cloud" and iteration.name.startswith("iteration_") and suffix.isdigit():
        return iteration.parent.parent, iteration.name
    return ply.parent, "iteration_1"


def _check_cover(cover):
    if cover and Path(cover).suffix.lower() not in COVER_EXTENSIONS:
        raise UserCatalogError("Foto sampul harus berformat JPG atau PNG.")
    if cover and not Path(cover).is_file():
        raise UserCatalogError(f"Foto sampul tidak ditemukan:\n{cover}")


def _source_name(ply):
    """Nama proyek hasil pipeline (<proyek>/output/...), selain itu nama file."""
    root, _ = _model_layout(ply)
    if root == ply.parent:
        return ply.name
    return root.parent.name if root.name == "output" else root.name


def _copy_cover(cover, folder):
    cover = Path(cover)
    extension = cover.suffix.lower()
    if extension == ".jpeg":
        extension = ".jpg"
    shutil.copyfile(cover, folder / f"{COVER_NAME}{extension}")


def _remove_cover(folder):
    for extension in COVER_EXTENSIONS:
        (folder / f"{COVER_NAME}{extension}").unlink(missing_ok=True)


def _write_meta(folder, item):
    meta = {
        "nama": item.nama,
        "keterangan": item.keterangan,
        "dibuat": item.dibuat,
        "sumber": item.sumber,
    }
    with open(folder / META_NAME, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
