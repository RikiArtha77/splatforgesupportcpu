"""
Dialog "Koleksi Saya": menambah model 3D milik pengguna, atau mengubah nama,
keterangan, dan sampul model yang sudah ada.

Hasil proses di folder projects/ langsung terdaftar di pilihan model, jadi
pengguna tidak perlu mencari file .ply folder demi folder.
"""

from pathlib import Path

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from app import theme
from app.widgets import ArrowComboBox
from core.config import PROJECTS_DIR
from core.user_catalog import (
    KEEP_COVER,
    NAME_MAX,
    UserCatalogError,
    add_item,
    find_pipeline_results,
    suggested_name,
    update_item,
)


STYLE = theme.DIALOG_STYLE + f"""
QLineEdit, QComboBox {{
    background: {theme.PANEL}; color: {theme.TEXT}; border: 1px solid {theme.BORDER_STRONG};
    border-radius: 8px; padding: 6px 10px; min-height: 20px;
    selection-background-color: {theme.ACCENT_SOFT}; selection-color: {theme.TEXT};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {theme.ACCENT}; }}
QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{ border: none; background: transparent; width: 26px; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QAbstractItemView {{
    background: {theme.PANEL}; color: {theme.TEXT}; border: 1px solid {theme.BORDER}; outline: none;
    selection-background-color: {theme.ACCENT_SOFT}; selection-color: {theme.ACCENT_TEXT};
}}
QLabel#fieldHint {{ color: {theme.FAINT}; font-size: 11px; }}
QLabel#dialogError {{ color: {theme.DANGER}; }}
"""

IMAGE_FILTER = "Gambar (*.jpg *.jpeg *.png)"


class AddWorker(QThread):
    """Menyalin model ke koleksi tanpa membekukan jendela."""

    done = pyqtSignal(object, str)

    def __init__(self, ply_path, nama, keterangan, cover):
        super().__init__()
        self.args = (ply_path, nama, keterangan, cover)

    def run(self):
        try:
            self.done.emit(add_item(*self.args), "")
        except UserCatalogError as e:
            self.done.emit(None, str(e))
        except Exception as e:  # jangan sampai thread mati diam-diam
            self.done.emit(None, f"Model tidak dapat ditambahkan:\n{e}")


def _caption(text):
    label = QLabel(text)
    label.setObjectName("dialogCaption")
    return label


class CollectionDialog(QDialog):
    """
    item=None  : tambah model baru (ply_path mengisi pilihan awal)
    item=<..>  : ubah model yang sudah ada
    Setelah exec() berhasil, self.item berisi KoleksiItem yang tersimpan.
    """

    def __init__(self, parent=None, item=None, ply_path=None):
        super().__init__(parent)
        self.original = item
        self.item = None
        self.worker = None
        self.cover = KEEP_COVER if item else None
        self.name_edited = item is not None

        editing = item is not None
        self.setWindowTitle("Ubah Model" if editing else "Tambah ke Koleksi Saya")
        self.setMinimumWidth(560)
        self.setStyleSheet(STYLE)

        title = QLabel("Ubah Model" if editing else "Tambah Model 3D")
        title.setObjectName("dialogTitle")

        intro = QLabel(
            "Ubah nama, keterangan, atau foto sampul model ini."
            if editing else
            "Model disalin ke Koleksi Saya sehingga bisa dibuka kapan saja dari "
            "halaman Katalog, tanpa perlu mencari folder hasil proses lagi."
        )
        intro.setObjectName("dialogDetail")
        intro.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(6)
        layout.addWidget(_caption("KOLEKSI SAYA"))
        layout.addWidget(title)
        layout.addWidget(intro)
        layout.addSpacing(10)

        if not editing:
            layout.addLayout(self._build_model_field(ply_path))
            layout.addSpacing(8)

        self.name_input = QLineEdit(item.nama if item else "")
        self.name_input.setMaxLength(NAME_MAX)
        self.name_input.setPlaceholderText("Misalnya: Arca Ganesha Candi Singosari")
        self.name_input.textEdited.connect(lambda _: setattr(self, "name_edited", True))
        layout.addWidget(_caption("NAMA"))
        layout.addWidget(self.name_input)
        layout.addSpacing(8)

        self.notes_input = QPlainTextEdit(item.keterangan if item else "")
        self.notes_input.setPlaceholderText("Lokasi, waktu perekaman, catatan lain...")
        self.notes_input.setFixedHeight(110)
        layout.addWidget(_caption("KETERANGAN (OPSIONAL)"))
        layout.addWidget(self.notes_input)
        layout.addSpacing(8)

        layout.addWidget(_caption("FOTO SAMPUL (OPSIONAL)"))
        layout.addLayout(self._build_cover_field())

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()

        self.error = QLabel("")
        self.error.setObjectName("dialogError")
        self.error.setWordWrap(True)
        self.error.hide()

        layout.addSpacing(10)
        layout.addWidget(self.progress)
        layout.addWidget(self.error)

        self.cancel_button = QPushButton("Batal")
        self.cancel_button.setObjectName("flat")
        self.cancel_button.clicked.connect(self.reject)

        self.save_button = QPushButton("Simpan Perubahan" if editing else "Tambah ke Koleksi")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)

        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        layout.addSpacing(6)
        layout.addLayout(buttons)

        if not editing:
            self._model_changed()

    # =========================
    # MODEL
    # =========================
    def _build_model_field(self, ply_path):
        self.model_input = ArrowComboBox()
        self.model_input.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for result in find_pipeline_results():
            self.model_input.addItem(result.label, str(result.ply_path))

        if ply_path:
            self._select_ply(ply_path)
        if self.model_input.count() == 0:
            self.model_input.addItem("Belum ada hasil proses, pilih file .ply", None)

        self.model_input.currentIndexChanged.connect(self._model_changed)

        browse = QPushButton("Pilih File .ply...")
        browse.clicked.connect(self._browse_ply)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.model_input, 1)
        row.addWidget(browse)

        self.model_hint = QLabel("")
        self.model_hint.setObjectName("fieldHint")
        self.model_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        field = QVBoxLayout()
        field.setSpacing(6)
        field.addWidget(_caption("MODEL 3D"))
        field.addLayout(row)
        field.addWidget(self.model_hint)
        return field

    def _select_ply(self, path):
        path = str(Path(path))
        index = self.model_input.findData(path)
        if index < 0:
            # hapus pengganti "belum ada hasil" bila masih ada
            empty = self.model_input.findData(None)
            if empty >= 0:
                self.model_input.removeItem(empty)
            self.model_input.insertItem(0, Path(path).name, path)
            index = 0
        self.model_input.setCurrentIndex(index)

    def _browse_ply(self):
        file, _ = QFileDialog.getOpenFileName(
            self, "Pilih Model 3D", str(PROJECTS_DIR), "Gaussian Splat (*.ply)"
        )
        if file:
            self._select_ply(file)

    def selected_ply(self):
        return self.model_input.currentData() if hasattr(self, "model_input") else None

    def _model_changed(self):
        ply = self.selected_ply()
        if ply is None:
            self.model_hint.setText("Hasil proses akan muncul di sini secara otomatis.")
            self.model_hint.setToolTip("")
            return

        self.model_hint.setText(
            self.model_hint.fontMetrics().elidedText(ply, Qt.TextElideMode.ElideMiddle, 500)
        )
        self.model_hint.setToolTip(ply)
        if not self.name_edited:
            self.name_input.setText(suggested_name(ply))

    # =========================
    # SAMPUL
    # =========================
    def _build_cover_field(self):
        self.cover_label = QLabel("")
        self.cover_label.setObjectName("dialogDetail")
        self.cover_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        choose = QPushButton("Pilih Foto...")
        choose.clicked.connect(self._browse_cover)

        self.remove_cover_button = QPushButton("Hapus")
        self.remove_cover_button.setObjectName("flat")
        self.remove_cover_button.clicked.connect(self._remove_cover)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.cover_label, 1)
        row.addWidget(choose)
        row.addWidget(self.remove_cover_button)

        self._show_cover()
        return row

    def _current_cover(self):
        if self.cover is KEEP_COVER:
            return self.original.cover_path
        return self.cover

    def _show_cover(self):
        cover = self._current_cover()
        if cover is None:
            self.cover_label.setText("Tanpa foto, sampul dibuat otomatis")
        elif self.cover is KEEP_COVER:
            self.cover_label.setText("Memakai foto sampul saat ini")
        else:
            self.cover_label.setText(Path(cover).name)
        self.cover_label.setToolTip(str(cover or ""))
        self.remove_cover_button.setVisible(cover is not None)

    def _browse_cover(self):
        file, _ = QFileDialog.getOpenFileName(self, "Pilih Foto Sampul", "", IMAGE_FILTER)
        if file:
            self.cover = file
            self._show_cover()

    def _remove_cover(self):
        self.cover = None
        self._show_cover()

    # =========================
    # SIMPAN
    # =========================
    def _save(self):
        self.error.hide()
        nama = self.name_input.text()
        keterangan = self.notes_input.toPlainText()

        if not nama.strip():
            self._fail("Nama model belum diisi.")
            self.name_input.setFocus()
            return

        if self.original:
            try:
                self.item = update_item(self.original, nama, keterangan, self.cover)
            except UserCatalogError as e:
                self._fail(str(e))
                return
            self.accept()
            return

        ply = self.selected_ply()
        if ply is None:
            self._fail("Pilih hasil proses atau file .ply terlebih dahulu.")
            return

        self._set_busy(True)
        self.worker = AddWorker(ply, nama, keterangan, self.cover)
        self.worker.done.connect(self._added)
        self.worker.start()

    def _added(self, item, error):
        self._set_busy(False)
        if item is None:
            self._fail(error)
            return
        self.item = item
        self.accept()

    def _set_busy(self, busy):
        for widget in self.findChildren(QPushButton) + [self.name_input, self.notes_input]:
            widget.setEnabled(not busy)
        if hasattr(self, "model_input"):
            self.model_input.setEnabled(not busy)
        self.progress.setVisible(busy)
        self.save_button.setText("Menyalin model..." if busy else "Tambah ke Koleksi")

    def _fail(self, message):
        self.error.setText(message)
        self.error.show()

    def reject(self):
        # model sedang disalin: tunggu sampai selesai
        if self.worker and self.worker.isRunning():
            return
        super().reject()

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            event.ignore()
            return
        super().closeEvent(event)
