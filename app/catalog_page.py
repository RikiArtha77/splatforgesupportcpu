"""
Halaman "Katalog Arca". Terdiri dari tiga tampilan dalam satu QStackedWidget:

  grid    daftar kartu semua arca
  detail  lokasi, tahun, dan sejarah satu arca
  model   model 3D satu arca
"""

from PyQt6.QtCore import QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.viewer.preview_quality import PreviewQualitySelector
from app.viewer.splat_viewer import SplatViewer
from core.catalog import CatalogError, load_catalog


CARD_MIN_WIDTH = 300
GRID_GAP = 20
EXCERPT_LENGTH = 120
NO_MODEL_HINT = "Model 3D arca ini belum tersedia"

# Warna sampul pengganti saat foto belum ada (terang, gelap)
COVER_COLORS = [
    ("#a5532f", "#5f2a1a"),
    ("#4a7666", "#1f3d34"),
    ("#b98a36", "#6b4a14"),
    ("#46648c", "#1f3049"),
    ("#84496f", "#432339"),
]

# Selector memakai objectName agar gaya katalog tidak bocor ke halaman lain.
STYLE = """
#catalogSurface { background: #f4efe6; }
#catalogSurface QLabel { color: #3a322b; background: transparent; }
#catalogSurface QScrollArea { border: none; background: #f4efe6; }

QLabel#pageTitle { font-family: Georgia; font-size: 30px; font-weight: bold; color: #2b2622; }
QLabel#pageSubtitle { font-size: 14px; color: #7a6d5f; }
QLabel#detailTitle { font-family: Georgia; font-size: 32px; font-weight: bold; color: #2b2622; }
QLabel#sectionTitle { font-family: Georgia; font-size: 18px; font-weight: bold; color: #2b2622; }
QLabel#cardTitle { font-family: Georgia; font-size: 18px; font-weight: bold; color: #2b2622; }
QLabel#caption { font-size: 11px; font-weight: bold; color: #a5532f; }
QLabel#value { font-size: 13px; color: #3a322b; }
QLabel#excerpt { font-size: 13px; color: #6a5e51; }
QLabel#body { font-size: 15px; color: #3a322b; }
QLabel#chip {
    font-size: 11px; font-weight: bold; color: #7c3d22;
    background: #efdfcf; border-radius: 6px; padding: 3px 9px;
}

QFrame#card { background: #fffdf9; border: 1px solid #e3d9c9; border-radius: 12px; }
QFrame#card:hover { border: 1px solid #a5532f; }
QFrame#panel { background: #fffdf9; border: 1px solid #e3d9c9; border-radius: 12px; }

QPushButton#primary {
    background: #a5532f; color: #ffffff; border: none; border-radius: 7px;
    padding: 9px 14px; font-weight: bold;
}
QPushButton#primary:hover { background: #8d4426; }
QPushButton#primary:disabled { background: #d8cdbf; color: #8b7f72; }
QPushButton#secondary {
    background: transparent; color: #7c3d22; border: 1px solid #c9a98f;
    border-radius: 7px; padding: 9px 14px; font-weight: bold;
}
QPushButton#secondary:hover { background: #efdfcf; }

#catalogSurface QComboBox {
    background: #fffdf9; color: #7c3d22; border: 1px solid #c9a98f;
    border-radius: 7px; padding: 8px 12px; font-weight: bold;
}
#catalogSurface QComboBox::drop-down { border: none; background: transparent; width: 24px; }
#catalogSurface QComboBox QAbstractItemView {
    background: #fffdf9; color: #3a322b;
    selection-background-color: #efdfcf; selection-color: #3a322b;
}
"""


def make_label(text="", name=None, wrap=True):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    if name:
        label.setObjectName(name)
    return label


def make_button(text, name, handler=None):
    button = QPushButton(text)
    button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if handler:
        button.clicked.connect(handler)
    return button


def make_surface():
    """QWidget polos berlatar katalog."""
    widget = QWidget()
    widget.setObjectName("catalogSurface")
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    return widget


def make_scroll(content):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(content)
    return scroll


def excerpt(text):
    """Potongan pendek paragraf pertama, dipotong di batas kata."""
    first = text.split("\n", 1)[0]
    if len(first) <= EXCERPT_LENGTH:
        return first
    return first[:EXCERPT_LENGTH].rsplit(" ", 1)[0] + "…"


def add_info(layout, caption, value):
    """Baris info: judul kecil di atas, isi di bawahnya."""
    layout.addWidget(make_label(caption.upper(), "caption"))
    label = make_label(value, "value")
    layout.addWidget(label)
    layout.addSpacing(6)
    return label


class CoverView(QWidget):
    """Sampul arca: foto bila ada, kalau tidak gambar pengganti bermotif gapura."""

    RADIUS = 9

    def __init__(self, parent=None):
        super().__init__(parent)
        self.arca = None
        self.colors = COVER_COLORS[0]
        self.pixmap = None

    def set_arca(self, arca, index):
        self.arca = arca
        self.colors = COVER_COLORS[index % len(COVER_COLORS)]
        path = arca.cover_path
        pixmap = QPixmap(str(path)) if path else None
        self.pixmap = pixmap if pixmap and not pixmap.isNull() else None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), self.RADIUS, self.RADIUS)
        painter.setClipPath(clip)

        if self.pixmap:
            self._draw_photo(painter)
        else:
            self._draw_placeholder(painter)

    def _draw_photo(self, painter):
        # potong bagian tengah foto agar memenuhi area tanpa gepeng
        scaled = self.pixmap.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        x = (scaled.width() - self.width()) / 2
        y = (scaled.height() - self.height()) / 2
        factor = self.pixmap.width() / scaled.width()
        source = QRectF(x * factor, y * factor, self.width() * factor, self.height() * factor)
        painter.drawPixmap(QRectF(self.rect()), self.pixmap, source)

    def _draw_placeholder(self, painter):
        width, height = self.width(), self.height()

        gradient = QLinearGradient(0, 0, width, height)
        gradient.setColorAt(0, QColor(self.colors[0]))
        gradient.setColorAt(1, QColor(self.colors[1]))
        painter.fillRect(self.rect(), gradient)

        # bingkai berbentuk lengkung pintu candi
        arch_height = height * 0.72
        arch_width = min(arch_height * 0.72, width * 0.6)
        left = (width - arch_width) / 2
        top = (height - arch_height) / 2 - 6
        path = QPainterPath()
        path.moveTo(left, top + arch_height)
        path.lineTo(left, top + arch_width / 2)
        path.arcTo(left, top, arch_width, arch_width, 180, -180)
        path.lineTo(left + arch_width, top + arch_height)
        path.closeSubpath()

        painter.setPen(QPen(QColor(255, 255, 255, 120), 1.5))
        painter.setBrush(QColor(0, 0, 0, 35))
        painter.drawPath(path)

        if not self.arca:
            return

        letter = self.arca.nama.replace("Arca ", "")[:1]
        font = QFont("Georgia")
        font.setPixelSize(int(arch_width * 0.46))
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 225))
        painter.drawText(QRectF(left, top + arch_height * 0.14, arch_width, arch_height * 0.8),
                         Qt.AlignmentFlag.AlignCenter, letter)

        font = QFont("Segoe UI")
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 185))
        painter.drawText(QRectF(0, height - 24, width, 18), Qt.AlignmentFlag.AlignCenter, "Foto belum tersedia")


class ArcaCard(QFrame):
    """Satu kartu di grid. Klik kartu membuka detail."""

    detail_requested = pyqtSignal(object)
    model_requested = pyqtSignal(object)

    def __init__(self, arca, index):
        super().__init__()
        self.arca = arca
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        cover = CoverView()
        cover.setFixedHeight(190)
        cover.set_arca(arca, index)

        chip = make_label(arca.kerajaan, "chip", wrap=False)

        detail_button = make_button("Lihat Detail", "secondary", lambda: self.detail_requested.emit(arca))
        model_button = make_button("Lihat Model 3D", "primary", lambda: self.model_requested.emit(arca))
        if arca.model_path is None:
            model_button.setEnabled(False)
            model_button.setToolTip(NO_MODEL_HINT)

        chip_row = QHBoxLayout()
        chip_row.addWidget(chip)
        chip_row.addStretch()

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(detail_button)
        buttons.addWidget(model_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(6)
        layout.addWidget(cover)
        layout.addSpacing(4)
        layout.addLayout(chip_row)
        layout.addWidget(make_label(arca.nama, "cardTitle"))
        layout.addSpacing(2)
        add_info(layout, "Lokasi", arca.lokasi)
        add_info(layout, "Tahun", arca.tahun)
        layout.addWidget(make_label(excerpt(arca.sejarah), "excerpt"))
        layout.addStretch()
        layout.addSpacing(6)
        layout.addLayout(buttons)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.detail_requested.emit(self.arca)


class CardGrid(QWidget):
    """Grid kartu yang jumlah kolomnya menyesuaikan lebar jendela."""

    def __init__(self, cards):
        super().__init__()
        self.cards = cards
        self.columns = 0
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(GRID_GAP)

    def resizeEvent(self, event):
        super().resizeEvent(event)

        # Lebar kartu tidak boleh lebih kecil dari isinya (tombol, label).
        card_width = max(CARD_MIN_WIDTH, *(card.minimumSizeHint().width() for card in self.cards))
        columns = max(1, min(len(self.cards), (self.width() + GRID_GAP) // (card_width + GRID_GAP)))
        if columns == self.columns:
            return

        self.columns = columns
        for card in self.cards:
            self.grid.removeWidget(card)
        for index, card in enumerate(self.cards):
            self.grid.addWidget(card, index // columns, index % columns)
        for column in range(len(self.cards)):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)


class CatalogPage(QWidget):

    PAGE_MARGIN = 28

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current = None
        self.indexes = {}

        self.setObjectName("catalogSurface")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE + theme.SCROLLBAR_STYLE)

        self.stack = QStackedWidget()
        self.grid_view = self._build_grid()
        self.detail_view = self._build_detail()
        self.model_view = self._build_model()
        self.stack.addWidget(self.grid_view)
        self.stack.addWidget(self.detail_view)
        self.stack.addWidget(self.model_view)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

    # =========================
    # GRID
    # =========================
    def _build_grid(self):
        try:
            catalog = load_catalog()
            error = None
        except CatalogError as e:
            catalog = []
            error = str(e)

        self.indexes = {arca.id: index for index, arca in enumerate(catalog)}

        cards = []
        for index, arca in enumerate(catalog):
            card = ArcaCard(arca, index)
            card.detail_requested.connect(self.show_detail)
            card.model_requested.connect(self.show_model)
            cards.append(card)

        content = make_surface()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(self.PAGE_MARGIN, 24, self.PAGE_MARGIN, 28)
        layout.setSpacing(4)
        layout.addWidget(make_label("Katalog Arca Nusantara", "pageTitle"))

        subtitle = error or f"{len(catalog)} koleksi arca. Pilih arca untuk membaca sejarahnya atau melihat model 3D-nya."
        layout.addWidget(make_label(subtitle, "pageSubtitle"))
        layout.addSpacing(16)
        if cards:
            layout.addWidget(CardGrid(cards))
        layout.addStretch()

        return make_scroll(content)

    def show_grid(self):
        self.stack.setCurrentWidget(self.grid_view)

    # =========================
    # DETAIL
    # =========================
    def _build_detail(self):
        self.detail_cover = CoverView()
        self.detail_cover.setMinimumSize(340, 460)
        self.detail_cover.setMaximumWidth(460)

        self.detail_chip = make_label("", "chip", wrap=False)
        self.detail_title = make_label("", "detailTitle")
        self.detail_body = make_label("", "body")

        self.detail_model_button = make_button("Lihat Model 3D", "primary", self._show_current_model)
        self.detail_hint = make_label("", "excerpt")

        chip_row = QHBoxLayout()
        chip_row.addWidget(self.detail_chip)
        chip_row.addStretch()

        info = QFrame()
        info.setObjectName("panel")
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(16, 14, 16, 8)
        info_layout.setSpacing(4)
        self.detail_location = add_info(info_layout, "Lokasi", "")
        self.detail_year = add_info(info_layout, "Tahun", "")

        action_row = QHBoxLayout()
        action_row.addWidget(self.detail_model_button)
        action_row.addWidget(self.detail_hint, 1)

        text = QVBoxLayout()
        text.setSpacing(10)
        text.addLayout(chip_row)
        text.addWidget(self.detail_title)
        text.addSpacing(4)
        text.addWidget(info)
        text.addSpacing(6)
        text.addWidget(make_label("Sejarah", "sectionTitle"))
        text.addWidget(self.detail_body)
        text.addSpacing(8)
        text.addLayout(action_row)
        text.addStretch()

        cover_column = QVBoxLayout()
        cover_column.addWidget(self.detail_cover)
        cover_column.addStretch()

        row = QHBoxLayout()
        row.setSpacing(32)
        row.addLayout(cover_column, 2)
        row.addLayout(text, 3)

        back_row = QHBoxLayout()
        back_row.addWidget(make_button("← Kembali ke Katalog", "secondary", self.show_grid))
        back_row.addStretch()

        content = make_surface()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(self.PAGE_MARGIN, 20, self.PAGE_MARGIN, 28)
        layout.setSpacing(18)
        layout.addLayout(back_row)
        layout.addLayout(row)
        layout.addStretch()

        return make_scroll(content)

    def show_detail(self, arca):
        self.current = arca

        self.detail_cover.set_arca(arca, self.indexes[arca.id])
        self.detail_chip.setText(arca.kerajaan)
        self.detail_title.setText(arca.nama)
        self.detail_location.setText(arca.lokasi)
        self.detail_year.setText(arca.tahun)
        self.detail_body.setText(arca.sejarah)

        available = arca.model_path is not None
        self.detail_model_button.setEnabled(available)
        self.detail_hint.setText("" if available else NO_MODEL_HINT)

        self.detail_view.verticalScrollBar().setValue(0)
        self.stack.setCurrentWidget(self.detail_view)

    # =========================
    # MODEL 3D
    # =========================
    def _build_model(self):
        self.viewer = SplatViewer()
        self.model_title = make_label("", "sectionTitle", wrap=False)
        self.model_status = make_label("", "excerpt")

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        toolbar.addWidget(make_button("← Kembali", "secondary", self._back_to_detail))
        toolbar.addWidget(self.model_title)
        toolbar.addStretch()
        toolbar.addWidget(PreviewQualitySelector(arrow_color="#7c3d22"))
        toolbar.addWidget(make_button("Reset Tampilan", "secondary", self.viewer.reset_view))
        toolbar.addWidget(make_button("Ganti Latar", "secondary", self.viewer.toggle_background))

        self.model_location = make_label("", "value")
        self.model_year = make_label("", "value")

        side = QFrame()
        side.setObjectName("panel")
        side.setFixedWidth(270)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(16, 16, 16, 16)
        side_layout.setSpacing(4)
        side_layout.addWidget(make_label("LOKASI", "caption"))
        side_layout.addWidget(self.model_location)
        side_layout.addSpacing(8)
        side_layout.addWidget(make_label("TAHUN", "caption"))
        side_layout.addWidget(self.model_year)
        side_layout.addSpacing(8)
        side_layout.addWidget(make_label("KONTROL", "caption"))
        side_layout.addWidget(make_label(
            "Geser kiri: putar\nGeser kanan: pindah\nRoda mouse: perbesar\nKlik ganda / R: reset\nB: ganti latar",
            "value",
        ))
        side_layout.addStretch()
        side_layout.addWidget(self.model_status)

        self.viewer.message_signal.connect(self.model_status.setText)

        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self.viewer, 1)
        body.addWidget(side)

        page = make_surface()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(12)
        layout.addLayout(toolbar)
        layout.addLayout(body, 1)

        return page

    def _show_current_model(self):
        if self.current:
            self.show_model(self.current)

    def _back_to_detail(self):
        self.show_detail(self.current)

    def show_model(self, arca):
        path = arca.model_path
        if path is None:
            QMessageBox.information(self, arca.nama, NO_MODEL_HINT)
            return

        self.current = arca
        self.model_title.setText(arca.nama)
        self.model_location.setText(arca.lokasi)
        self.model_year.setText(arca.tahun)
        self.model_status.setText("")
        self.stack.setCurrentWidget(self.model_view)

        # Beri Qt waktu menggambar halaman dulu; memuat model memblokir sebentar.
        QTimer.singleShot(50, lambda: self._load_model(path))

    def _load_model(self, path):
        try:
            self.viewer.load_ply(path)
        except Exception as e:
            QMessageBox.critical(self, "Gagal Membuka Model", f"Model 3D tidak dapat dibuka:\n{e}")
