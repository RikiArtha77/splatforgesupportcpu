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
from dataclasses import dataclass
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
        default_iterations=3000,
        default_save_every=1000,
        max_frame_size=1600,
        max_sift_features=0,
        max_train_image_side=0,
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
