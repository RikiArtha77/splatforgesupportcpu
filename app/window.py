import os
from pathlib import Path

from PyQt6.QtCore import QSettings, QTimer, Qt
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QMenu,
    QStackedWidget,
    QWidget,
    QPushButton,
    QLabel,
    QFileDialog,
    QPlainTextEdit,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QGroupBox,
    QSpinBox,
    QProgressBar,
    QMessageBox,
    QTabWidget,
)

from core.compute import MODES, NORMAL, SLOW, detect_gpu, normal_mode_available
from core.config import APP_NAME, PROJECTS_DIR
from core.version import APP_VERSION
from app.catalog_page import CatalogPage
from app.update_dialog import UpdateDialog
from app.viewer.preview_quality import PreviewQualitySelector
from app.viewer.splat_viewer import SplatViewer
from app.workers.pipeline_worker import PipelineWorker
from app.workers.update_worker import UpdateCheckWorker
from services.update_service import clear_downloads, launch_installer


UPDATE_CHECK_DELAY_MS = 2000

SHELL_STYLE = """
#navBar { background: #2b2622; }
#navBar QLabel { color: #b5a999; }
#navBar QPushButton {
    background: transparent; color: #d8cdbf; border: none; border-radius: 6px;
    padding: 8px 16px; font-weight: bold;
}
#navBar QPushButton:hover { background: #3f3730; }
#navBar QPushButton:checked { background: #a5532f; color: #ffffff; }
#updateBanner { background: #f6e3c8; }
#updateBanner QLabel { color: #5a3a14; font-weight: bold; }
#updateBanner QPushButton {
    background: #a5532f; color: #ffffff; border: none; border-radius: 5px; padding: 5px 12px;
}
#updateBanner QPushButton#dismiss { background: transparent; color: #5a3a14; }
"""


class MainWindow(QWidget):

    def __init__(self):
        super().__init__()

        self.video_path = None
        self.worker = None
        self.result_dir = None

        self.settings = QSettings(APP_NAME, APP_NAME)
        self.update_check = None
        self.update_check_manual = False
        self.available_update = None

        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1280, 780)

        # =========================
        # VIDEO
        # =========================
        self.video_label = QLabel("No video selected")
        self.video_label.setWordWrap(True)

        self.upload_button = QPushButton("Upload Video")
        self.upload_button.clicked.connect(self.select_video)

        video_box = QGroupBox("1. Video")
        video_layout = QVBoxLayout(video_box)
        video_layout.addWidget(self.video_label)
        video_layout.addWidget(self.upload_button)

        # =========================
        # SETTINGS
        # =========================
        self.gpu = detect_gpu()
        self.normal_available = normal_mode_available(self.gpu)

        self.mode_input = QComboBox()
        for mode in MODES.values():
            self.mode_input.addItem(mode.label, mode.key)

        if not self.normal_available:
            self.mode_input.model().item(self.mode_input.findData(NORMAL)).setEnabled(False)

        self.mode_hint = QLabel()
        self.mode_hint.setWordWrap(True)
        self.mode_hint.setStyleSheet("color: gray;")

        self.fps_input = QSpinBox()
        self.fps_input.setRange(1, 30)
        self.fps_input.setValue(2)
        self.fps_input.setToolTip(
            "Frames taken per second of video. 30-150 frames in total works best."
        )

        self.iteration_input = QSpinBox()
        self.iteration_input.setRange(100, 100000)
        self.iteration_input.setSingleStep(500)
        self.iteration_input.setValue(3000)
        self.iteration_input.setToolTip(
            "More iterations = sharper result but longer training (7000 is a good balance)."
        )

        self.save_iteration_input = QSpinBox()
        self.save_iteration_input.setRange(100, 100000)
        self.save_iteration_input.setSingleStep(500)
        self.save_iteration_input.setValue(1000)
        self.save_iteration_input.setToolTip(
            "Save an intermediate result every N iterations (the final one is always saved)."
        )

        settings_box = QGroupBox("2. Settings")
        settings_layout = QFormLayout(settings_box)
        settings_layout.addRow("Mode", self.mode_input)
        settings_layout.addRow(self.mode_hint)
        settings_layout.addRow("Frames per second", self.fps_input)
        settings_layout.addRow("Iterations", self.iteration_input)
        settings_layout.addRow("Save every", self.save_iteration_input)

        self.mode_input.currentIndexChanged.connect(self.compute_mode_changed)

        # A saved "normal" cannot be honoured on a computer without a usable VGA
        default_mode = NORMAL if self.normal_available else SLOW
        saved_mode = self.settings.value("compute/mode", default_mode, type=str)
        if saved_mode not in MODES or (saved_mode == NORMAL and not self.normal_available):
            saved_mode = default_mode

        self.mode_input.setCurrentIndex(self.mode_input.findData(saved_mode))
        self.compute_mode_changed()

        # =========================
        # RUN
        # =========================
        self.start_button = QPushButton("Start Pipeline")
        self.start_button.clicked.connect(self.start_pipeline)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_pipeline)

        self.progress = QProgressBar()
        self.progress.setValue(0)

        self.status_label = QLabel("Idle")
        self.status_label.setWordWrap(True)

        run_box = QGroupBox("3. Process")
        run_layout = QVBoxLayout(run_box)
        buttons = QHBoxLayout()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.cancel_button)
        run_layout.addLayout(buttons)
        run_layout.addWidget(self.progress)
        run_layout.addWidget(self.status_label)

        # =========================
        # RESULT
        # =========================
        self.open_ply_button = QPushButton("Open .ply Result...")
        self.open_ply_button.clicked.connect(self.open_ply)

        self.open_folder_button = QPushButton("Open Result Folder")
        self.open_folder_button.setEnabled(False)
        self.open_folder_button.clicked.connect(self.open_result_folder)

        self.reset_view_button = QPushButton("Reset View")
        self.background_button = QPushButton("Toggle Background")

        result_box = QGroupBox("4. Result")
        result_layout = QVBoxLayout(result_box)
        result_layout.addWidget(self.open_ply_button)
        result_layout.addWidget(self.open_folder_button)
        result_layout.addWidget(self.reset_view_button)
        result_layout.addWidget(self.background_button)

        help_label = QLabel(
            "Preview controls:\n"
            "Left drag - orbit\n"
            "Right drag - pan\n"
            "Wheel - zoom\n"
            "Double click / R - reset view\n"
            "B - toggle background"
        )
        help_label.setStyleSheet("color: gray;")

        controls = QVBoxLayout()
        controls.addWidget(video_box)
        controls.addWidget(settings_box)
        controls.addWidget(run_box)
        controls.addWidget(result_box)
        controls.addWidget(help_label)
        controls.addStretch()

        control_panel = QWidget()
        control_panel.setLayout(controls)
        control_panel.setFixedWidth(320)

        # =========================
        # PREVIEW + LOGS
        # =========================
        self.viewer = SplatViewer()
        self.viewer.message_signal.connect(self.status_label.setText)
        self.reset_view_button.clicked.connect(self.viewer.reset_view)
        self.background_button.clicked.connect(self.viewer.toggle_background)

        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(20000)
        self.logs.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        preview_options = QHBoxLayout()
        preview_options.addStretch()
        preview_options.addWidget(PreviewQualitySelector())

        self.preview_tab = QWidget()
        preview_layout = QVBoxLayout(self.preview_tab)
        preview_layout.addLayout(preview_options)
        preview_layout.addWidget(self.viewer, stretch=1)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.preview_tab, "3D Preview")
        self.tabs.addTab(self.logs, "Log")

        # =========================
        # LAYOUT
        # =========================
        self.pipeline_page = QWidget()
        pipeline_layout = QHBoxLayout(self.pipeline_page)
        pipeline_layout.addWidget(control_panel)
        pipeline_layout.addWidget(self.tabs, stretch=1)

        self.catalog_page = CatalogPage()

        self.pages = QStackedWidget()
        self.pages.addWidget(self.pipeline_page)
        self.pages.addWidget(self.catalog_page)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_nav_bar())
        layout.addWidget(self._build_update_banner())
        layout.addWidget(self.pages, stretch=1)

        self.setStyleSheet(SHELL_STYLE)

        # Sisa installer dari update sebelumnya sudah tidak diperlukan.
        clear_downloads()

        if self.settings.value("update/auto_check", True, type=bool):
            QTimer.singleShot(UPDATE_CHECK_DELAY_MS, self.check_for_updates)

    # ====================================
    # NAVIGATION
    # ====================================
    def _build_nav_bar(self):

        bar = QFrame()
        bar.setObjectName("navBar")

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)

        for text, page in [("Rekonstruksi 3D", self.pipeline_page), ("Katalog Arca", self.catalog_page)]:
            button = QPushButton(text)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setChecked(page is self.pipeline_page)
            button.clicked.connect(lambda _, target=page: self.pages.setCurrentWidget(target))
            self.nav_group.addButton(button)
            layout.addWidget(button)

        layout.addStretch()
        layout.addWidget(QLabel(f"Versi {APP_VERSION}"))

        menu = QMenu(self)
        menu.addAction("Cek Pembaruan Sekarang", lambda: self.check_for_updates(manual=True))
        menu.addSeparator()

        auto_check = menu.addAction("Cek otomatis saat aplikasi dibuka")
        auto_check.setCheckable(True)
        auto_check.setChecked(self.settings.value("update/auto_check", True, type=bool))
        auto_check.toggled.connect(lambda on: self.settings.setValue("update/auto_check", on))

        update_button = QPushButton("Pembaruan")
        update_button.setMenu(menu)
        layout.addWidget(update_button)

        return bar

    def _build_update_banner(self):

        self.update_banner = QFrame()
        self.update_banner.setObjectName("updateBanner")
        self.update_banner.hide()

        self.update_banner_label = QLabel()

        view_button = QPushButton("Lihat Pembaruan")
        view_button.clicked.connect(lambda: self.show_update_dialog(self.available_update))

        dismiss_button = QPushButton("Nanti")
        dismiss_button.setObjectName("dismiss")
        dismiss_button.clicked.connect(self.update_banner.hide)

        layout = QHBoxLayout(self.update_banner)
        layout.setContentsMargins(16, 6, 12, 6)
        layout.addWidget(self.update_banner_label)
        layout.addStretch()
        layout.addWidget(view_button)
        layout.addWidget(dismiss_button)

        return self.update_banner

    # ====================================
    # UPDATE
    # ====================================
    def check_for_updates(self, manual=False):

        if self.update_check and self.update_check.isRunning():
            return

        self.update_check_manual = manual
        self.update_check = UpdateCheckWorker()
        self.update_check.result_signal.connect(self.update_check_finished)
        self.update_check.start()

    def update_check_finished(self, info, error):

        manual = self.update_check_manual

        # Cek otomatis tidak boleh mengganggu, misalnya saat sedang offline.
        if error:
            if manual:
                QMessageBox.warning(self, "Pembaruan", error)
            return

        if info is None:
            if manual:
                QMessageBox.information(self, "Pembaruan", f"Anda sudah memakai versi terbaru ({APP_VERSION}).")
            return

        if manual:
            self.show_update_dialog(info)
            return

        if info.version == self.settings.value("update/skipped_version", "", type=str):
            return

        self.available_update = info
        self.update_banner_label.setText(f"SplatForge3D {info.version} tersedia.")
        self.update_banner.show()

    def show_update_dialog(self, info):

        if self.worker and self.worker.isRunning():
            QMessageBox.information(
                self,
                "Pembaruan",
                "Pipeline sedang berjalan. Pasang pembaruan setelah prosesnya selesai."
            )
            return

        self.update_banner.hide()

        dialog = UpdateDialog(info, self)
        dialog.exec()

        if dialog.skip_version:
            self.settings.setValue("update/skipped_version", info.version)

        if dialog.installer_path:
            self.install_update(dialog.installer_path)

    def install_update(self, installer_path):

        try:
            launch_installer(installer_path)
        except OSError as e:
            QMessageBox.critical(self, "Pembaruan Gagal", f"Installer tidak dapat dijalankan:\n{e}")
            return

        QApplication.instance().quit()

    # ====================================
    # COMPUTE MODE
    # ====================================
    def current_mode(self):

        return MODES[self.mode_input.currentData()]

    def compute_mode_changed(self):

        mode = self.current_mode()

        self.settings.setValue("compute/mode", mode.key)
        self.iteration_input.setValue(mode.default_iterations)
        self.save_iteration_input.setValue(mode.default_save_every)

        if mode.key == NORMAL:
            hint = f"Memakai VGA {self.gpu.name} ({self.gpu.memory_gb:.0f} GB)."
        else:
            hint = (
                "Memakai CPU saja. Training jauh lebih lama, resolusi dan detail "
                f"dibatasi ({mode.max_train_image_side} px, maks. {mode.max_gaussians:,} Gaussian)."
            )
            if self.gpu is None:
                hint += " VGA NVIDIA tidak terdeteksi, Mode Normal tidak tersedia."
            elif not self.normal_available:
                hint += " Ekstensi CUDA belum dikompilasi, jalankan setup.bat untuk Mode Normal."

        self.mode_hint.setText(hint)

    # ====================================
    # SELECT VIDEO
    # ====================================
    def select_video(self):

        file, _ = QFileDialog.getOpenFileName(
            self,
            "Select Video",
            "",
            "Video Files (*.mp4 *.mov *.avi *.mkv *.webm *.m4v);;All Files (*)"
        )

        if file:
            self.video_path = file
            self.video_label.setText(file)

    # ====================================
    # START PIPELINE
    # ====================================
    def start_pipeline(self):

        if not self.video_path:

            QMessageBox.warning(
                self,
                "Warning",
                "Please select a video first."
            )

            return

        iterations = self.iteration_input.value()
        fps = self.fps_input.value()
        save_iterations = self.save_iteration_input.value()

        self.logs.clear()
        self.tabs.setCurrentWidget(self.logs)

        self.set_running(True)

        self.progress.setValue(0)

        # =========================
        # CREATE WORKER
        # =========================
        self.worker = PipelineWorker(
            self.video_path,
            fps,
            iterations,
            save_iterations,
            self.current_mode()
        )

        # =========================
        # CONNECT SIGNALS
        # =========================
        self.worker.log_signal.connect(
            self.update_logs
        )

        self.worker.progress_signal.connect(
            self.update_progress
        )

        self.worker.status_signal.connect(
            self.status_label.setText
        )

        self.worker.finished_signal.connect(
            self.pipeline_finished
        )

        # =========================
        # START THREAD
        # =========================
        self.worker.start()

    def cancel_pipeline(self):

        if self.worker and self.worker.isRunning():
            self.status_label.setText("Cancelling...")
            self.cancel_button.setEnabled(False)
            self.worker.cancel()

    def set_running(self, running):

        self.start_button.setEnabled(not running)
        self.upload_button.setEnabled(not running)
        self.open_ply_button.setEnabled(not running)
        self.mode_input.setEnabled(not running)
        self.cancel_button.setEnabled(running)

    # ====================================
    # UPDATE LOGS
    # ====================================
    def update_logs(self, text):

        self.logs.appendPlainText(text)

    # ====================================
    # UPDATE PROGRESS
    # ====================================
    def update_progress(self, value):

        self.progress.setValue(value)

    # ====================================
    # FINISHED
    # ====================================
    def pipeline_finished(self, success, message, ply_path):

        self.set_running(False)

        if self.worker and self.worker.pipeline.project:
            self.result_dir = self.worker.pipeline.project.root
            self.open_folder_button.setEnabled(True)

        if not success:
            self.status_label.setText(message.splitlines()[0])
            self.logs.appendPlainText(message)
            if "cancelled" not in message.lower():
                QMessageBox.critical(self, "Pipeline Failed", message)
            return

        self.progress.setValue(100)
        self.logs.appendPlainText("Pipeline Finished")

        self.show_result(ply_path)

    # ====================================
    # RESULT / PREVIEW
    # ====================================
    def show_result(self, ply_path):

        self.tabs.setCurrentWidget(self.preview_tab)

        try:
            self.viewer.load_ply(ply_path)
        except Exception as e:
            QMessageBox.critical(self, "Preview Failed", f"Could not open the 3D preview:\n{e}")
            return

        # <project>/output/point_cloud/iteration_N/point_cloud.ply
        ply_path = Path(ply_path)
        if ply_path.parent.parent.name == "point_cloud":
            self.result_dir = ply_path.parents[3]
        else:
            self.result_dir = ply_path.parent
        self.open_folder_button.setEnabled(True)

    def open_ply(self):

        file, _ = QFileDialog.getOpenFileName(
            self,
            "Open Gaussian Splat",
            str(PROJECTS_DIR),
            "Gaussian Splat (*.ply)"
        )

        if not file:
            return

        self.show_result(file)

    def open_path(self, path):

        if not Path(path).is_file():
            return

        if path.lower().endswith(".ply"):
            self.show_result(path)
        else:
            self.video_path = path
            self.video_label.setText(path)

    def open_result_folder(self):

        if self.result_dir and Path(self.result_dir).exists():
            os.startfile(str(self.result_dir))

    def closeEvent(self, event):

        if self.worker and self.worker.isRunning():

            answer = QMessageBox.question(
                self,
                "Pipeline Running",
                "The pipeline is still running. Stop it and quit?"
            )

            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

            self.worker.cancel()
            self.worker.wait(10000)

        if self.update_check and self.update_check.isRunning():
            self.update_check.wait()

        event.accept()
