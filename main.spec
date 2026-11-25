# PyInstaller spec: builds dist/SplatForge3D/ with two executables
#
#   SplatForge3D.exe        windowed GUI (pipeline + 3D preview)
#   SplatForge3DWorker.exe  console helper that runs Gaussian train.py
#
# Both share one _internal/ folder (torch, CUDA kernels, Qt, tools).
# Build with:  python build.py

import os
from pathlib import Path

ROOT = Path(SPECPATH)
GAUSSIAN = ROOT / "tools" / "gaussian"

# =========================
# DATA FILES
# =========================
datas = [
    (str(ROOT / "tools" / "colmap"), "tools/colmap"),
    (str(ROOT / "tools" / "ffmpeg"), "tools/ffmpeg"),
]

# only the Python sources train.py needs (not SIBR viewers, assets,
# or the CUDA submodule sources/build folders)
for folder in ["arguments", "scene", "gaussian_renderer", "utils", "lpipsPyTorch"]:
    for source in (GAUSSIAN / folder).rglob("*.py"):
        target = Path("tools/gaussian") / source.parent.relative_to(GAUSSIAN)
        datas.append((str(source), target.as_posix()))

for name in ["train.py", "LICENSE.md"]:
    datas.append((str(GAUSSIAN / name), "tools/gaussian"))

# =========================
# KATALOG ARCA
# =========================
CATALOG = ROOT / "catalog"
datas.append((str(CATALOG / "arca.json"), "catalog"))

for cover in (CATALOG / "covers").glob("*"):
    if cover.suffix.lower() in (".jpg", ".jpeg", ".png"):
        datas.append((str(cover), "catalog/covers"))

# Tiap model cukup dibawa iterasi tertinggi dan cameras.json-nya. Dari
# iterasi itu hanya satu file: object.ply (objek saja) bila ada, karena itu
# yang ditampilkan core/catalog.py, selain itu point_cloud.ply.
for model in (CATALOG / "models").glob("*"):
    plys = []
    for folder in model.glob("point_cloud/iteration_*"):
        suffix = folder.name.rsplit("_", 1)[-1]
        if not suffix.isdigit():
            continue
        for name in ("object.ply", "point_cloud.ply"):
            if (folder / name).is_file():
                plys.append((int(suffix), folder / name))
                break
    if not plys:
        continue
    ply = max(plys)[1]
    target = f"catalog/models/{model.name}"
    datas.append((str(ply), f"{target}/point_cloud/{ply.parent.name}"))
    if (model / "cameras.json").exists():
        datas.append((str(model / "cameras.json"), target))

excludes = [
    "tensorboard",
    "torch.utils.tensorboard",
    "matplotlib",
    "tkinter",
    "IPython",
    "jupyter",
    "pytest",
    "utils",  # project-level utils/ would shadow Gaussian's utils package
]

# =========================
# GUI
# =========================
gui = Analysis(
    [str(ROOT / "app" / "main.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=[
        "app.viewer.splat_renderer",
        "diff_gaussian_rasterization",
        "diff_gaussian_rasterization._C",
        "plyfile",
    ],
    excludes=excludes,
)

# =========================
# TRAINING WORKER
# =========================
worker = Analysis(
    [str(ROOT / "app" / "gaussian_worker.py")],
    pathex=[str(ROOT)],
    hiddenimports=[
        "simple_knn._C",
        "fused_ssim",
        "fused_ssim_cuda",
        "diff_gaussian_rasterization._C",
    ],
    excludes=excludes,
)

gui_pyz = PYZ(gui.pure)
worker_pyz = PYZ(worker.pure)

gui_exe = EXE(
    gui_pyz,
    gui.scripts,
    [],
    exclude_binaries=True,
    name="SplatForge3D",
    console=False,
    debug=False,
    strip=False,
    upx=False,  # UPX breaks CUDA / torch DLLs
)

worker_exe = EXE(
    worker_pyz,
    worker.scripts,
    [],
    exclude_binaries=True,
    name="SplatForge3DWorker",
    console=True,  # launched hidden (CREATE_NO_WINDOW), output is piped
    debug=False,
    strip=False,
    upx=False,
)

coll = COLLECT(
    gui_exe,
    gui.binaries,
    gui.datas,
    worker_exe,
    worker.binaries,
    worker.datas,
    strip=False,
    upx=False,
    name="SplatForge3D",
)
