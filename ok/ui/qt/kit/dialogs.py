from PySide6.QtCore import QEvent, QEventLoop, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from ok.ui.qt.kit.buttons import Button
from ok.ui.qt.kit.labels import Label
from ok.ui.qt.kit.theme import theme

# 弹窗离窗口上下边至少留这么多
DIALOG_MARGIN = 24
# 窗口再矮, 中间内容也至少留这么高(再矮就滚动)
DIALOG_BODY_MIN_HEIGHT = 96
QWIDGETSIZE_MAX = (1 << 24) - 1


class DialogPanel(QFrame):
    """The card that holds a dialog's content."""


class DialogBodyScroll(QScrollArea):
    """弹窗中间的内容: 放得下时和不滚动一样高, 窗口装不下时由 Dialog._fit 压矮、里面滚动, 标题和按钮一直看得见。"""

    # 里面的内容要重新排版了(显示/隐藏了控件、换了文字), 弹窗据此重新定高度
    content_changed = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        contents = QWidget()
        contents.setObjectName("scrollContents")
        self.setWidget(contents)

    def eventFilter(self, watched, event) -> bool:
        # setWidget 已经给内容装了过滤器, 这里顺带看它的排版请求
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.content_changed.emit()
        return super().eventFilter(watched, event)

    def hasHeightForWidth(self) -> bool:
        layout = self.widget().layout()
        return layout is not None and layout.hasHeightForWidth()

    def heightForWidth(self, width: int) -> int:
        return self.content_height(width)

    def content_height(self, width: int) -> int:
        layout = self.widget().layout()
        if layout is None:
            return 0
        if layout.hasHeightForWidth():
            return layout.totalHeightForWidth(width)
        return layout.totalSizeHint().height()

    def sizeHint(self) -> QSize:
        # QScrollArea 自带的 sizeHint 最高只给 24 行字, 这里要内容实际多高就报多高
        layout = self.widget().layout()
        width = layout.totalSizeHint().width() if layout is not None else 0
        return QSize(width, self.content_height(width))


class Dialog(QWidget):
    """A modal dialog drawn inside its window over a dimmed backdrop.

    Put custom content in :attr:`body`. :meth:`exec` blocks until the dialog
    is accepted (OK, Enter) or rejected (Cancel, Esc, backdrop click) and
    returns ``True`` when accepted.
    """

    accepted = Signal()
    rejected = Signal()

    def __init__(self, parent: QWidget, title: str, message: str = None, ok_text: str = None,
                 cancel_text: str = None, danger: bool = False, width: int = 440):
        window = parent.window()
        super().__init__(window)
        self._result = False
        self._loop = None
        # Key of the button that closed the dialog: "ok", "cancel" or an add_button key.
        self.choice = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.panel = DialogPanel(self)
        self.panel.setFixedWidth(width)
        self.title_label = Label(title, "subtitle", self.panel, word_wrap=True)
        # 说明文字和 body 放在可滚动的中间区, 内容再长标题和按钮也留在窗口里
        self._body_scroll = DialogBodyScroll(self.panel)
        self.message_label = Label(message or "", "secondary", self._body_scroll.widget(), word_wrap=True)
        self.message_label.setVisible(bool(message))
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 4, 0, 0)
        self.body.setSpacing(10)
        self._content_layout = QVBoxLayout(self._body_scroll.widget())
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(8)
        self._content_layout.addWidget(self.message_label)
        self._content_layout.addLayout(self.body)
        # 开着的时候内容变了(比如多出一行输入框), 下一轮事件循环重新定高度、居中
        self._refit_timer = QTimer(self)
        self._refit_timer.setSingleShot(True)
        self._refit_timer.setInterval(0)
        self._refit_timer.timeout.connect(self._refit_if_visible)
        self._body_scroll.content_changed.connect(self._refit_timer.start)

        self.cancel_button = Button(cancel_text or self.tr("Cancel"))
        self.ok_button = Button(ok_text or self.tr("OK"), variant="danger" if danger else "primary")
        self.cancel_button.clicked.connect(self.reject)
        self.ok_button.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.ok_button)
        self._buttons = buttons

        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(8)
        layout.addWidget(self.title_label)
        layout.addWidget(self._body_scroll)
        layout.addSpacing(12)
        layout.addLayout(buttons)

        window.installEventFilter(self)
        theme.install(self)
        self.hide()

    def set_cancel_visible(self, visible: bool) -> None:
        self.cancel_button.setVisible(visible)

    def add_button(self, key: str, text: str, variant: str = "secondary") -> Button:
        """Add a button left of Cancel; clicking it rejects with ``choice == key``."""

        button = Button(text, variant=variant, parent=self.panel)
        button.clicked.connect(lambda: self._finish(False, key))
        self._buttons.insertWidget(1, button)
        return button

    def validate(self) -> bool:
        """Override to keep the dialog open when its input is not acceptable."""
        return True

    def result(self) -> bool:
        return self._result

    def open(self) -> None:
        self._result = False
        self.choice = None
        self._fit()
        self.show()
        self.raise_()
        self.ok_button.setFocus()

    def exec(self) -> bool:
        self.open()
        self._loop = QEventLoop(self)
        self._loop.exec()
        self._loop = None
        return self._result

    def accept(self) -> None:
        if self.validate():
            self._finish(True, "ok")

    def reject(self) -> None:
        self._finish(False, "cancel")

    def _finish(self, result: bool, choice: str = None) -> None:
        if not self.isVisible() and self._loop is None:
            return
        self._result = result
        self.choice = choice
        self.hide()
        (self.accepted if result else self.rejected).emit()
        if self._loop is not None:
            self._loop.quit()

    def _fit(self) -> None:
        self.setGeometry(self.parentWidget().rect())
        scroll = self._body_scroll
        # 没说明也没内容时中间区不占位, 和原来一样标题下面直接是按钮
        scroll.setVisible(not self._content_layout.isEmpty())
        scroll.setMaximumHeight(QWIDGETSIZE_MAX)
        # 外层布局缓存着中间区上次报的高度, 内容变过要让它重新问
        scroll.updateGeometry()
        layout = self.panel.layout()
        width = self.panel.width()
        natural = self._panel_height(layout, width)
        room = self.height() - 2 * DIALOG_MARGIN
        if natural > room and scroll.isVisibleTo(self.panel):
            margins = layout.contentsMargins()
            frame = self.panel.contentsMargins()
            body = scroll.content_height(width - margins.left() - margins.right() - frame.left() - frame.right())
            # 面板设了最小高度时多出来的空间也是给中间区的
            body += max(0, natural - self._panel_height(layout, width, use_minimum=False))
            scroll.setMaximumHeight(max(DIALOG_BODY_MIN_HEIGHT, body - (natural - room)))
            natural = self._panel_height(layout, width)
        self.panel.resize(width, natural)
        self.panel.move((self.width() - width) // 2, max(DIALOG_MARGIN, (self.height() - natural) // 2))

    def _refit_if_visible(self) -> None:
        if self.isVisible():
            self._fit()

    def _panel_height(self, layout, width: int, use_minimum: bool = True) -> int:
        """面板在这个宽度下要多高: 按换行算的实际高度, 不低于面板设的最小高度。"""
        layout.invalidate()
        height = layout.totalHeightForWidth(width) if layout.hasHeightForWidth() else layout.totalSizeHint().height()
        return max(height, self.panel.minimumHeight()) if use_minimum else height

    def eventFilter(self, watched, event) -> bool:
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize and self.isVisible():
            self._fit()
        return False

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if self.cancel_button.isVisible():
                self.reject()
            else:
                self.accept()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # A disabled OK means the dialog is not ready to be accepted.
            if self.ok_button.isEnabled():
                self.accept()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if not self.panel.geometry().contains(event.position().toPoint()) and self.cancel_button.isVisible():
            self.reject()
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.color("scrim"))


def confirm(parent: QWidget, title: str, message: str = None, ok_text: str = None, danger: bool = False) -> bool:
    """Ask a yes/no question in ``parent``'s window and wait for the answer."""

    dialog = Dialog(parent, title, message, ok_text=ok_text, danger=danger)
    try:
        return dialog.exec()
    finally:
        dialog.deleteLater()
