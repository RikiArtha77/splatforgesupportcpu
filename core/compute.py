"""
Mode komputasi aplikasi.

  Normal  butuh VGA NVIDIA (CUDA). Training dan preview berjalan di VGA.
  Lambat  hanya memakai CPU, untuk komputer/laptop tanpa VGA NVIDIA.
          Resolusi dan jumlah Gaussian dibatasi agar selesai dalam waktu wajar.

Deteksi VGA memanggil driver NVIDIA langsung, tanpa memuat torch, agar
jendela aplikasi tetap terbuka seketika.
"""

import ctypes
import importlib.util
from dataclasses import dataclass, replace
from typing import Optional

from core.config import IS_FROZEN


NORMAL = "normal"
SLOW = "slow"

# PyTorch bawaan aplikasi dibangun untuk CUDA 11.8
MIN_CUDA_VERSION = 11080

CUDA_EXTENSIONS = ("diff_gaussian_rasterization", "simple_knn", "fused_ssim")


@dataclass(frozen=True)
class ComputeMode:
    key: str
    label: str
    device: str
    colmap_use_gpu: bool
    default_iterations: int
    default_save_every: int
    max_frame_size: int
    max_sift_features: int       # 0 = bawaan COLMAP
    max_train_image_side: int    # 0 = tanpa batas
    max_gaussians: int           # 0 = tanpa batas


MODES = {
    NORMAL: ComputeMode(
        key=NORMAL,
        label="Normal (VGA NVIDIA)",
        device="cuda",
        colmap_use_gpu=True,
        default_iterations=5000,
        default_save_every=2500,
        max_frame_size=1600,
        max_sift_features=0,
        max_train_image_side=1280,
        max_gaussians=0,
    ),
    SLOW: ComputeMode(
        key=SLOW,
        label="Lambat (CPU, tanpa VGA)",
        device="cpu",
        colmap_use_gpu=False,
        default_iterations=1500,
        default_save_every=500,
        max_frame_size=1000,
        max_sift_features=4096,
        max_train_image_side=360,
        max_gaussians=30000,
    ),
}


# =========================
# PRESET KUALITAS
# =========================
# Waktu training sebanding dengan jumlah piksel gambar latih x jumlah iterasi.
# Diukur pada RTX 3050 Laptop (6 GB), 95 frame: backward rasterizer memakan
# ~90% waktu per iterasi, 58 ms pada sisi 1280 px vs 89 ms pada 1585 px.
# COLMAP tetap memakai frame 1600 px, jadi akurasi kamera tidak berkurang;
# yang dibatasi hanya resolusi training.
FAST = "fast"
BALANCED = "balanced"
DETAIL = "detail"


@dataclass(frozen=True)
class QualityLevel:
    iterations: int
    train_side: int         # sisi terpanjang gambar latih (px), 0 = tanpa batas
    max_gaussians: int      # 0 = tanpa batas


@dataclass(frozen=True)
class QualityPreset:
    key: str
    label: str
    tooltip: str
    normal: QualityLevel
    slow: QualityLevel

    def level(self, mode):
        return self.slow if mode.key == SLOW else self.normal


QUALITY_PRESETS = {
    FAST: QualityPreset(
        key=FAST,
        label="Cepat",
        tooltip="Untuk mencoba video atau perangkat yang mudah panas. "
                "Kira-kira 2-3x lebih cepat dari Detail, detail halus sedikit berkurang.",
        normal=QualityLevel(iterations=3000, train_side=1024, max_gaussians=0),
        slow=QualityLevel(iterations=1000, train_side=300, max_gaussians=20000),
    ),
    BALANCED: QualityPreset(
        key=BALANCED,
        label="Seimbang (disarankan)",
        tooltip="Hasil tajam dengan waktu dan beban perangkat yang wajar. "
                "Cocok untuk sebagian besar arca.",
        normal=QualityLevel(iterations=5000, train_side=1280, max_gaussians=0),
        slow=QualityLevel(iterations=1500, train_side=360, max_gaussians=30000),
    ),
    DETAIL: QualityPreset(
        key=DETAIL,
        label="Detail",
        tooltip="Resolusi training penuh dan iterasi lebih banyak untuk hasil akhir "
                "katalog. Paling lama dan paling membebani VGA/CPU.",
        normal=QualityLevel(iterations=7000, train_side=1600, max_gaussians=0),
        slow=QualityLevel(iterations=2500, train_side=480, max_gaussians=50000),
    ),
}


def apply_quality(mode, preset):
    """ComputeMode dengan resolusi, batas Gaussian dan iterasi dari preset."""

    level = preset.level(mode)
    return replace(
        mode,
        default_iterations=level.iterations,
        default_save_every=max(100, level.iterations // 2),
        max_train_image_side=level.train_side,
        max_gaussians=level.max_gaussians,
    )


def training_schedule(iterations):
    """
    Argumen train.py yang menyesuaikan jadwal training dengan jumlah iterasi.

    Nilai bawaan Gaussian Splatting disetel untuk 30.000 iterasi. Pada run
    pendek (3.000-10.000) jadwal itu tidak pernah selesai: learning rate posisi
    hampir tidak turun (Gaussian masih "bergetar" saat disimpan), densifikasi
    berjalan sampai iterasi terakhir sehingga Gaussian baru tidak sempat
    dirapikan, dan SH derajat 3 baru aktif di iterasi 3.000. Di sini semua
    jadwal diskalakan proporsional; untuk 30.000 hasilnya sama dengan bawaan.
    """

    iterations = max(int(iterations), 100)

    def step(value):
        return max(100, int(round(value / 100.0)) * 100)

    densify_until = step(iterations * 0.5)
    densify_from = min(500, step(iterations * 0.05))
    # reset opasitas butuh waktu pulih; run sangat pendek dilewati saja
    opacity_reset = min(3000, max(1000, step(iterations * 0.2)))
    sh_interval = min(1000, max(50, iterations // 4))

    return [
        "--position_lr_max_steps", str(iterations),
        "--densify_from_iter", str(densify_from),
        "--densify_until_iter", str(densify_until),
        "--opacity_reset_interval", str(opacity_reset),
        "--sh_increase_interval", str(sh_interval),
    ]


@dataclass(frozen=True)
class GpuInfo:
    name: str
    memory_gb: float


def detect_gpu() -> Optional[GpuInfo]:
    """VGA NVIDIA pertama yang bisa dipakai PyTorch aplikasi ini, atau None."""

    try:
        cuda = ctypes.WinDLL("nvcuda.dll")
    except (OSError, AttributeError):
        return None

    try:
        if cuda.cuInit(0) != 0:
            return None

        version = ctypes.c_int(0)
        if cuda.cuDriverGetVersion(ctypes.byref(version)) != 0 or version.value < MIN_CUDA_VERSION:
            return None

        count = ctypes.c_int(0)
        if cuda.cuDeviceGetCount(ctypes.byref(count)) != 0 or count.value < 1:
            return None

        name = ctypes.create_string_buffer(256)
        if cuda.cuDeviceGetName(name, len(name), 0) != 0:
            return None

        memory = ctypes.c_size_t(0)
        if cuda.cuDeviceTotalMem_v2(ctypes.byref(memory), 0) != 0:
            return None

    except (OSError, AttributeError):
        return None

    return GpuInfo(name.value.decode(errors="replace"), memory.value / 1024 ** 3)


def cuda_extensions_installed():
    """Saat dijalankan dari source, ekstensi CUDA mungkin belum dikompilasi setup.bat."""

    if IS_FROZEN:
        return True

    return all(importlib.util.find_spec(name) is not None for name in CUDA_EXTENSIONS)


def normal_mode_available(gpu):
    return gpu is not None and cuda_extensions_installed()
