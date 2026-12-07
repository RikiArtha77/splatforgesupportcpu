"""
Halaman "Katalog". Terdiri dari tiga tampilan dalam satu QStackedWidget:

  grid    daftar kartu, dalam dua bagian:
            Arca Nusantara  katalog resmi, hanya dapat diubah developer
            Koleksi Saya    model milik pengguna: tambah, ubah, hapus
  detail  info dan sejarah/keterangan satu item
  model   model 3D satu item

Item katalog resmi (core.catalog.Arca) dan item Koleksi Saya
(core.user_catalog.KoleksiItem) ditampilkan oleh widget yang sama; perbedaan
teksnya diatur fungsi item_chip / item_info / item_body di bawah.
"""

import os

from PyQt6.QtCore import QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QButtonGroup,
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
from app.collection_dialog import CollectionDialog
from core.catalog import Arca, CatalogError, developer_mode, load_catalog
from core.config import USER_CATALOG_DIR
from core.user_catalog import UserCatalogError, delete_item, load_user_catalog


CARD_MIN_WIDTH = 300
GRID_GAP = 20
EXCERPT_LENGTH = 120
NO_MODEL_HINT = "Model 3D arca ini belum tersedia"
MISSING_MODEL_HINT = "File model 3D tidak ditemukan di folder koleksi"

OFFICIAL, MINE = "resmi", "saya"
LOCK_NOTE = "Koleksi resmi · hanya dapat diubah oleh developer"
DEVELOPER_NOTE = "Mode developer · ubah katalog resmi lewat catalog/arca.json"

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
QPushButton#danger {
    background: transparent; color: #b3443a; border: 1px solid #e0b4ab;
    border-radius: 7px; padding: 9px 14px; font-weight: bold;
}
QPushButton#danger:hover { background: #f6e1dc; }
QPushButton#segment {
    background: transparent; color: #8b7f72; border: none;
    border-bottom: 3px solid transparent; padding: 8px 2px; font-size: 15px; font-weight: bold;
}
QPushButton#segment:hover { color: #2b2622; }
QPushButton#segment:checked { color: #2b2622; border-bottom: 3px solid #a5532f; }
QFrame#segmentLine { background: #e3d9c9; max-height: 1px; min-height: 1px; border: none; }
QLabel#lockNote {
    font-size: 12px; color: #6a5e51; background: #ebe2d4; border-radius: 6px; padding: 5px 10px;
}
QFrame#emptyState { background: #fffdf9; border: 1px dashed #c9a98f; border-radius: 12px; }
QLabel#emptyTitle { font-family: Georgia; font-size: 20px; font-weight: bold; color: #2b2622; }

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
    """Baris info: judul kecil di atas, isi di bawahnya. Kembalikan (judul, isi)."""
    caption_label = make_label(caption.upper(), "caption")
    value_label = make_label(value, "value")
    layout.addWidget(caption_label)
    layout.addWidget(value_label)
    layout.addSpacing(6)
    return caption_label, value_label


# =========================
# TEKS PER JENIS ITEM
# =========================
def item_chip(item):
    return item.kerajaan if isinstance(item, Arca) else "Koleksi Saya"


def item_info(item):
    """Dua baris info: [(judul, isi), (judul, isi)]."""
    if isinstance(item, Arca):
        return [("Lokasi", item.lokasi), ("Tahun", item.tahun)]
    return [("Ditambahkan", item.tanggal or "-"), ("Sumber", item.sumber or "-")]


def item_body(item):
    """(judul bagian, isi teks panjang)."""
    if isinstance(item, Arca):
        return "Sejarah", item.sejarah
    return "Keterangan", item.keterangan or "Belum ada keterangan."


def missing_model_hint(item):
    return NO_MODEL_HINT if isinstance(item, Arca) else MISSING_MODEL_HINT


def color_index(item, position):
    return position if isinstance(item, Arca) else position + 2


class CoverView(QWidget):
    """Sampul item: foto bila ada, kalau tidak gambar pengganti bermotif gapura."""

    RADIUS = 9

    def __init__(self, parent=None):
        super().__init__(parent)
        self.item = None
        self.colors = COVER_COLORS[0]
        self.pixmap = None

    def set_item(self, item, index):
        self.item = item
        self.colors = COVER_COLORS[index % len(COVER_COLORS)]
        path = item.cover_path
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

        if not self.item:
            return

        letter = self.item.nama.replace("Arca ", "")[:1].upper()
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


class ItemCard(QFrame):
    """Satu kartu di grid. Klik kartu membuka detail."""

    detail_requested = pyqtSignal(object)
    model_requested = pyqtSignal(object)

    def __init__(self, item, index):
        super().__init__()
        self.item = item
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        cover = CoverView()
        cover.setFixedHeight(190)
        cover.set_item(item, index)

        chip = make_label(item_chip(item), "chip", wrap=False)

        detail_button = make_button("Lihat Detail", "secondary", lambda: self.detail_requested.emit(item))
        model_button = make_button("Lihat Model 3D", "primary", lambda: self.model_requested.emit(item))
        if item.model_path is None:
            model_button.setEnabled(False)
            model_button.setToolTip(missing_model_hint(item))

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
        layout.addWidget(make_label(item.nama, "cardTitle"))
        layout.addSpacing(2)
        for caption, value in item_info(item):
            add_info(layout, caption, value)
        layout.addWidget(make_label(excerpt(item_body(item)[1]), "excerpt"))
        layout.addStretch()
        layout.addSpacing(6)
        layout.addLayout(buttons)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.detail_requested.emit(self.item)


class CardGrid(QWidget):
    """Grid kartu yang jumlah kolomnya menyesuaikan lebar jendela."""

    def __init__(self, cards):
        super().__init__()
        self.cards = cards
        self.columns = 0
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(GRID_GAP)
        # Susun langsung, jangan tunggu resize pertama: grid yang ditambahkan
        # ke halaman yang sudah tampil (Koleksi Saya) harus punya tinggi.
        self._arrange(3)

    def resizeEvent(self, event):
        super().resizeEvent(event)

        # Lebar kartu tidak boleh lebih kecil dari isinya (tombol, label).
        card_width = max(CARD_MIN_WIDTH, *(card.minimumSizeHint().width() for card in self.cards))
        columns = (self.width() + GRID_GAP) // (card_width + GRID_GAP)
        self._arrange(columns)

    def _arrange(self, columns):
        # Kolom minimal 3 agar satu-dua kartu tidak melebar memenuhi layar.
        slots = max(len(self.cards), 3)
        columns = max(1, min(slots, columns))
        if columns == self.columns:
            return

        self.columns = columns
        for card in self.cards:
            self.grid.removeWidget(card)
        for index, card in enumerate(self.cards):
            self.grid.addWidget(card, index // columns, index % columns)
        for column in range(max(slots, self.grid.columnCount())):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)


def clear_layout(layout):
    while layout.count():
        widget = layout.takeAt(0).widget()
        if widget:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


class CatalogPage(QWidget):

    PAGE_MARGIN = 28

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current = None
        self.positions = {}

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

        self.refresh_user()

    # =========================
    # GRID
    # =========================
    def _build_grid(self):
        self.segments = QButtonGroup(self)
        self.segments.setExclusive(True)
        self.segment_buttons = {}

        segment_row = QHBoxLayout()
        segment_row.setSpacing(26)
        for key, text in [(OFFICIAL, "Arca Nusantara"), (MINE, "Koleksi Saya")]:
            button = make_button(text, "segment", lambda _, k=key: self.show_section(k))
            button.setCheckable(True)
            self.segments.addButton(button)
            self.segment_buttons[key] = button
            segment_row.addWidget(button)
        segment_row.addStretch()

        line = QFrame()
        line.setObjectName("segmentLine")

        self.sections = QStackedWidget()
        self.section_widgets = {
            OFFICIAL: self._build_official_section(),
            MINE: self._build_user_section(),
        }
        for widget in self.section_widgets.values():
            self.sections.addWidget(widget)

        content = make_surface()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(self.PAGE_MARGIN, 24, self.PAGE_MARGIN, 28)
        layout.setSpacing(4)
        layout.addWidget(make_label("Katalog", "pageTitle"))
        layout.addSpacing(6)
        layout.addLayout(segment_row)
        layout.addWidget(line)
        layout.addSpacing(14)
        layout.addWidget(self.sections)
        layout.addStretch()

        self.show_section(OFFICIAL)
        return make_scroll(content)

    def _build_official_section(self):
        try:
            catalog = load_catalog()
            error = None
        except CatalogError as e:
            catalog = []
            error = str(e)

        self.segment_buttons[OFFICIAL].setText(f"Arca Nusantara ({len(catalog)})")

        cards = []
        for position, arca in enumerate(catalog):
            self.positions[arca] = position
            card = ItemCard(arca, color_index(arca, position))
            card.detail_requested.connect(self.show_detail)
            card.model_requested.connect(self.show_model)
            cards.append(card)

        subtitle = error or (
            f"{len(catalog)} koleksi arca. Pilih arca untuk membaca sejarahnya atau melihat model 3D-nya."
        )
        note_row = QHBoxLayout()
        note_row.addWidget(make_label(DEVELOPER_NOTE if developer_mode() else LOCK_NOTE, "lockNote", wrap=False))
        note_row.addStretch()

        section = make_surface()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(make_label(subtitle, "pageSubtitle"))
        layout.addSpacing(4)
        layout.addLayout(note_row)
        layout.addSpacing(16)
        if cards:
            layout.addWidget(CardGrid(cards))
        layout.addStretch()
        return section

    def _build_user_section(self):
        self.user_subtitle = make_label("", "pageSubtitle")

        add_button = make_button("+ Tambah Model", "primary", lambda: self.add_model())
        folder_button = make_button("Buka Folder Koleksi", "secondary", self._open_user_folder)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(self.user_subtitle, 1)
        header.addWidget(folder_button)
        header.addWidget(add_button)

        self.user_cards = QVBoxLayout()
        self.user_cards.setContentsMargins(0, 0, 0, 0)

        section = make_surface()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(header)
        layout.addSpacing(16)
        layout.addLayout(self.user_cards)
        layout.addStretch()
        return section

    def _build_empty_state(self):
        frame = QFrame()
        frame.setObjectName("emptyState")

        title = make_label("Koleksi Anda masih kosong", "emptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text = make_label(
            "Tambahkan hasil rekonstruksi 3D atau file .ply ke sini. Setelah itu model "
            "bisa dibuka kapan saja dari halaman ini, tanpa mencari folder satu per satu.",
            "excerpt",
        )
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setMaximumWidth(520)

        button_row = QHBoxLayout()
        button_row.addStretch()
        button_row.addWidget(make_button("+ Tambah Model", "primary", lambda: self.add_model()))
        button_row.addStretch()

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(24, 40, 24, 40)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(text, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(6)
        layout.addLayout(button_row)
        return frame

    def refresh_user(self):
        """Muat ulang Koleksi Saya dari disk."""
        items = load_user_catalog()

        clear_layout(self.user_cards)
        self.positions = {item: pos for item, pos in self.positions.items() if isinstance(item, Arca)}

        cards = []
        for position, item in enumerate(items):
            self.positions[item] = position
            card = ItemCard(item, color_index(item, position))
            card.detail_requested.connect(self.show_detail)
            card.model_requested.connect(self.show_model)
            cards.append(card)

        if cards:
            self.user_cards.addWidget(CardGrid(cards))
        else:
            self.user_cards.addWidget(self._build_empty_state())

        self.segment_buttons[MINE].setText(f"Koleksi Saya ({len(items)})")
        self.user_subtitle.setText(
            f"{len(items)} model milik Anda. Model di sini bisa ditambah, diubah, dan dihapus."
            if items else "Model 3D milik Anda sendiri, terpisah dari katalog arca resmi."
        )

    def show_section(self, key):
        self.segment_buttons[key].setChecked(True)
        self.sections.setCurrentWidget(self.section_widgets[key])

    def show_grid(self):
        self.stack.setCurrentWidget(self.grid_view)

    def show_user_collection(self):
        self.refresh_user()
        self.show_section(MINE)
        self.show_grid()

    def showEvent(self, event):
        super().showEvent(event)
        # folder koleksi bisa saja diubah dari Explorer selama halaman lain terbuka
        if self.stack.currentWidget() is self.grid_view:
            self.refresh_user()

    def _open_user_folder(self):
        USER_CATALOG_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(USER_CATALOG_DIR))

    # =========================
    # TAMBAH / UBAH / HAPUS (Koleksi Saya saja)
    # =========================
    def add_model(self, ply_path=None):
        """Buka dialog tambah model. Kembalikan item baru, atau None bila batal."""
        dialog = CollectionDialog(self.window(), ply_path=ply_path)
        if not dialog.exec() or dialog.item is None:
            return None
        self.show_user_collection()
        return dialog.item

    def _edit_current(self):
        item = self.current
        if item is None or not item.editable:
            return
        dialog = CollectionDialog(self.window(), item=item)
        if dialog.exec() and dialog.item:
            self.refresh_user()
            self.show_detail(dialog.item)

    def _delete_current(self):
        item = self.current
        if item is None or not item.editable:
            return

        answer = QMessageBox.question(
            self,
            "Hapus dari Koleksi",
            f"Hapus \"{item.nama}\" dari Koleksi Saya?\n\n"
            "Salinan model di koleksi akan dihapus. Folder hasil proses aslinya tidak ikut terhapus.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_item(item)
        except UserCatalogError as e:
            QMessageBox.critical(self, "Hapus Gagal", str(e))
            return

        self.current = None
        self.show_user_collection()

    # =========================
    # DETAIL
    # =========================
    def _build_detail(self):
        self.detail_cover = CoverView()
        self.detail_cover.setMinimumSize(340, 460)
        self.detail_cover.setMaximumWidth(460)

        self.detail_chip = make_label("", "chip", wrap=False)
        self.detail_title = make_label("", "detailTitle")
        self.detail_body_title = make_label("", "sectionTitle")
        self.detail_body = make_label("", "body")

        self.detail_model_button = make_button("Lihat Model 3D", "primary", self._show_current_model)
        self.detail_edit_button = make_button("Ubah", "secondary", self._edit_current)
        self.detail_delete_button = make_button("Hapus", "danger", self._delete_current)
        self.detail_hint = make_label("", "excerpt")
        self.detail_lock = make_label("", "lockNote", wrap=False)

        chip_row = QHBoxLayout()
        chip_row.addWidget(self.detail_chip)
        chip_row.addStretch()

        info = QFrame()
        info.setObjectName("panel")
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(16, 14, 16, 8)
        info_layout.setSpacing(4)
        self.detail_info = [add_info(info_layout, "", "") for _ in range(2)]

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        action_row.addWidget(self.detail_model_button)
        action_row.addWidget(self.detail_edit_button)
        action_row.addWidget(self.detail_delete_button)
        action_row.addWidget(self.detail_hint, 1)

        lock_row = QHBoxLayout()
        lock_row.addWidget(self.detail_lock)
        lock_row.addStretch()

        text = QVBoxLayout()
        text.setSpacing(10)
        text.addLayout(chip_row)
        text.addWidget(self.detail_title)
        text.addSpacing(4)
        text.addWidget(info)
        text.addSpacing(6)
        text.addWidget(self.detail_body_title)
        text.addWidget(self.detail_body)
        text.addSpacing(8)
        text.addLayout(action_row)
        text.addLayout(lock_row)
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

    def show_detail(self, item):
        self.current = item

        self.detail_cover.set_item(item, color_index(item, self.positions.get(item, 0)))
        self.detail_chip.setText(item_chip(item))
        self.detail_title.setText(item.nama)
        for (caption_label, value_label), (caption, value) in zip(self.detail_info, item_info(item)):
            caption_label.setText(caption.upper())
            value_label.setText(value)
        body_title, body = item_body(item)
        self.detail_body_title.setText(body_title)
        self.detail_body.setText(body)

        available = item.model_path is not None
        self.detail_model_button.setEnabled(available)
        self.detail_hint.setText("" if available else missing_model_hint(item))

        # katalog resmi tidak punya tombol ubah/hapus sama sekali
        self.detail_edit_button.setVisible(item.editable)
        self.detail_delete_button.setVisible(item.editable)
        self.detail_lock.setVisible(not item.editable)
        self.detail_lock.setText(DEVELOPER_NOTE if developer_mode() else LOCK_NOTE)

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

        side = QFrame()
        side.setObjectName("panel")
        side.setFixedWidth(270)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(16, 16, 16, 16)
        side_layout.setSpacing(4)
        self.model_info = []
        for _ in range(2):
            caption_label = make_label("", "caption")
            value_label = make_label("", "value")
            side_layout.addWidget(caption_label)
            side_layout.addWidget(value_label)
            side_layout.addSpacing(8)
            self.model_info.append((caption_label, value_label))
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

    def show_model(self, item):
        path = item.model_path
        if path is None:
            QMessageBox.information(self, item.nama, missing_model_hint(item))
            return

        self.current = item
        self.model_title.setText(item.nama)
        for (caption_label, value_label), (caption, value) in zip(self.model_info, item_info(item)):
            caption_label.setText(caption.upper())
            value_label.setText(value)
        self.model_status.setText("")
        self.stack.setCurrentWidget(self.model_view)

        # Beri Qt waktu menggambar halaman dulu; memuat model memblokir sebentar.
        QTimer.singleShot(50, lambda: self._load_model(path))

    def _load_model(self, path):
        try:
            self.viewer.load_ply(path)
        except Exception as e:
            QMessageBox.critical(self, "Gagal Membuka Model", f"Model 3D tidak dapat dibuka:\n{e}")
