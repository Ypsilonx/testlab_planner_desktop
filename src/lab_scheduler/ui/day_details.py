"""Panel s detaily vybraného testu vedle rozvrhu dne (jen čtení – úprava dvojklikem v dialogu testu)."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from lab_scheduler import config
from lab_scheduler.i18n import _
from lab_scheduler.ui.block_info import BlockInfo
from lab_scheduler.ui.explorer import FolderOpener
from lab_scheduler.ui.popup_card import FOLDER_LINK, card_html


class DetailPanel(QScrollArea):
    """Obsah karty testu (projekt, účel, osoby, poznámky, rezervace testu) pro blok vybraný v rozvrhu."""

    folder_failed = Signal(str)  # složku se nepodařilo otevřít (text chyby pro stavový řádek)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumWidth(config.DAY_VIEW.detail_min_width)
        self._label = QLabel()
        self._label.setTextFormat(Qt.TextFormat.RichText)
        self._label.setWordWrap(True)
        self._label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._label.setFont(QFont("Segoe UI", config.DAY_VIEW.font_pt + 1))
        self._label.setStyleSheet(f"QLabel {{ background: {config.CARD_BG}; color: {config.LABEL_TEXT}; }}")
        self._label.linkActivated.connect(self._on_link)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.addWidget(self._label)
        layout.addStretch(1)
        container.setStyleSheet(f"background: {config.CARD_BG};")
        self.setWidget(container)
        self._folder = ""
        self._opener = FolderOpener(self)
        self._opener.failed.connect(self.folder_failed)
        self.show_info(None)

    def show_info(self, info: BlockInfo | None, day: date | None = None) -> None:
        """Ukáže detaily rezervace `info` (`day` = zobrazený den kvůli času); None = nápověda, jak test vybrat."""
        if info is None:
            self._folder = ""
            self._label.setText(f"<span style='color:{config.CARD_MUTED}'>"
                                + _("Klikněte na test v rozvrhu – tady se ukážou jeho detaily a poznámky.")
                                + "</span>")
            return
        self._folder = info.test.data_folder if info.test else ""
        self._label.setText(card_html(info, link=True, day=day))

    def _on_link(self, href: str) -> None:
        """Klik na odkaz složky s daty: otevře ji v Průzkumníku (na pozadí)."""
        if href == FOLDER_LINK and self._folder:
            self._opener.open(self._folder)
