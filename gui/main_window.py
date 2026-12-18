"""Main window: start screen -> background validation -> result screen."""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QCloseEvent, QDragEnterEvent, QDragLeaveEvent, QDropEvent, QFont, QFontMetrics, QKeySequence,
    QResizeEvent, QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QProgressBar, QPushButton, QSplitter, QStackedWidget,
    QTableView, QVBoxLayout, QWidget,
)

from . import __version__
from .engine_client import EngineClient
from .messages_ko import RULES_SUMMARY, Message, engine_error_message, input_error_message
from .models import EngineNotFoundError, ValidationResult
from .table_model import (
    COLUMN_LINE, COLUMN_NAME, COLUMN_REASON, COLUMN_SCALE, COLUMN_STATUS, FILTER_ALL, FILTER_ERROR,
    FILTER_OK, ResultFilterProxyModel, ResultTableModel,
)
from .widgets import (
    SPACING_L, SPACING_M, SPACING_S, SPACING_XL, DetailPanel, DropZone, ElidedLabel, NoticeBar,
    RatioBar, StatCard, app_icon, app_pixmap, repolish, toolbar_icon,
)
from .worker import ValidationThread

log = logging.getLogger(__name__)

ENGINE_TIMEOUT_SECONDS = 15.0  # GUI default; the engine needs about 1 second even for 50,000 rows
CLOSE_GRACE_SECONDS = 3.0  # extra time on top of the engine timeout before we give up waiting
# Closing waits LONGER than the engine timeout: when the engine hangs, the client's timeout kills
# the engine process and returns normally, so the thread ends by itself and nothing has to be
# forcibly terminated (a forced stop would leave the engine process running as an orphan).
CLOSE_WAIT_MS = int((ENGINE_TIMEOUT_SECONDS + CLOSE_GRACE_SECONDS) * 1000)
COMPACT_HEIGHT = 640  # windows lower than this (px) use the compact summary cards
SEGMENT_EXTRA_WIDTH = 48  # px a filter button needs besides its text (QSS padding 2 x 18 + border)
BUSY_TEXT = "검사 중입니다. 잠시만 기다려 주세요."

STATE_IDLE, STATE_VALIDATING, STATE_RESULT, STATE_ERROR = "idle", "validating", "result", "error"
PAGE_HOME, PAGE_RESULT = 0, 1
BODY_RESULT, BODY_PROBLEM, BODY_BUSY = 0, 1, 2

# Threads that did not stop in time must stay referenced: destroying a running QThread crashes.
# (Only a safety net: with the wait above this should never be used.)
_STUCK_THREADS: list[ValidationThread] = []


def find_sample_path() -> Optional[Path]:
    """Locate the bundled example CSV (samples/scene.csv, else the repository's scene.csv)."""
    repo = Path(__file__).resolve().parents[1]
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "samples" / "scene.csv")
        candidates.append(Path(sys.executable).resolve().parent / "samples" / "scene.csv")
    candidates += [repo / "samples" / "scene.csv", repo / "scene.csv"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


class MainWindow(QMainWindow):
    validation_finished = Signal()  # emitted after every check, success or failure

    def __init__(self, engine_client: Optional[EngineClient] = None,
                 sample_path: Optional[Path] = None) -> None:
        super().__init__()
        self._client = engine_client or EngineClient(timeout_seconds=ENGINE_TIMEOUT_SECONDS)
        self._sample_path = sample_path if sample_path is not None else find_sample_path()
        self._state = STATE_IDLE
        self._thread: Optional[ValidationThread] = None
        self._generation = 0
        self._current_path: Optional[Path] = None
        self._is_sample = False
        self._result: Optional[ValidationResult] = None
        self._last_dir = Path.home()
        self._compact: Optional[bool] = None

        self.setWindowTitle("Scene Validator")
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.resize(1100, 720)
        self.setMinimumSize(860, 560)
        self._build_ui()
        self._set_state(STATE_IDLE)

    # ------------------------------------------------------------------ UI construction
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(SPACING_XL, SPACING_L, SPACING_XL, SPACING_L)
        root.setSpacing(SPACING_M)
        self._root_layout = root

        header = QHBoxLayout()
        header.setSpacing(SPACING_M)
        logo = QLabel()
        self._logo = logo
        logo.setPixmap(app_pixmap(32))
        title = QLabel("Scene Validator")
        title.setObjectName("appTitle")
        version = QLabel("v" + __version__)
        version.setObjectName("appVersion")
        header.addWidget(logo)
        header.addWidget(title)
        header.addWidget(version, 0, Qt.AlignmentFlag.AlignBottom)
        header.addStretch(1)
        root.addLayout(header)

        self.notice = NoticeBar()
        root.addWidget(self.notice)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_home_page())
        self.stack.addWidget(self._build_result_page())
        root.addWidget(self.stack, 1)

        self.drop_zone.choose_button.setToolTip("CSV 파일을 선택합니다 (Ctrl+O)")
        self._shortcuts = [
            self._make_shortcut("Ctrl+O", self.choose_file),
            self._make_shortcut("F5", self._rescan_shortcut),
            self._make_shortcut("Ctrl+F", self._focus_search),
        ]
        self._apply_compact(False)
        self.setTabOrder(self.choose_button, self.rescan_button)
        self.setTabOrder(self.rescan_button, self.filter_buttons[FILTER_ALL])
        self.setTabOrder(self.filter_buttons[FILTER_ALL], self.filter_buttons[FILTER_OK])
        self.setTabOrder(self.filter_buttons[FILTER_OK], self.filter_buttons[FILTER_ERROR])
        self.setTabOrder(self.filter_buttons[FILTER_ERROR], self.search_edit)
        self.setTabOrder(self.search_edit, self.table)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_compact(event.size().height() < COMPACT_HEIGHT)

    def _apply_compact(self, compact: bool) -> None:
        """Low windows: smaller summary cards, so the table and the detail panel get more height."""
        if compact == self._compact:
            return
        self._compact = compact
        margin = SPACING_S if compact else SPACING_M
        for card in (self.card_total, self.card_valid, self.card_error):
            card.layout().setContentsMargins(SPACING_L, margin, SPACING_L, margin)
        self._ratio_layout.setContentsMargins(SPACING_L, margin, SPACING_L, margin)
        outer = SPACING_S if compact else SPACING_L
        self._root_layout.setContentsMargins(SPACING_XL, outer, SPACING_XL, outer)
        self._root_layout.setSpacing(SPACING_S if compact else SPACING_M)
        self._logo.setPixmap(app_pixmap(24 if compact else 32))
        for label in (self.card_total.value_label, self.card_valid.value_label,
                      self.card_error.value_label, self.ratio_label):
            label.setProperty("compact", compact)
            repolish(label)

    def _make_shortcut(self, keys: str, slot) -> QShortcut:
        shortcut = QShortcut(QKeySequence(keys), self)
        shortcut.activated.connect(slot)
        return shortcut

    def _rescan_shortcut(self) -> None:
        """F5: only meaningful when a finished check (result or error screen) is shown."""
        if self._state in (STATE_RESULT, STATE_ERROR):
            self.rescan()

    def _focus_search(self) -> None:
        """Ctrl+F: the search box only exists on the result screen."""
        if self._state == STATE_RESULT:
            self.search_edit.setFocus()
            self.search_edit.selectAll()

    def _build_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING_M)
        self.drop_zone = DropZone()
        self.drop_zone.choose_button.clicked.connect(self.choose_file)
        self.drop_zone.sample_button.clicked.connect(self.open_sample)
        layout.addWidget(self.drop_zone, 1)

        footer = QFrame()
        footer.setObjectName("footer")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(SPACING_L, SPACING_M, SPACING_L, SPACING_M)
        footer_layout.setSpacing(SPACING_S // 2)
        safe = QLabel("선택한 CSV 원본 파일은 수정되지 않습니다. 읽기만 합니다.")
        safe.setObjectName("footerStrong")
        rules = QLabel(RULES_SUMMARY)
        rules.setObjectName("secondary")
        rules.setWordWrap(True)
        footer_layout.addWidget(safe)
        footer_layout.addWidget(rules)
        layout.addWidget(footer)
        return page

    def _build_result_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING_M)

        top = QHBoxLayout()
        top.setSpacing(SPACING_M)
        self.file_label = ElidedLabel()
        self.file_label.setObjectName("fileName")
        top.addWidget(self.file_label, 1)
        self.busy_label = QLabel("검사 중...")
        self.busy_label.setObjectName("secondary")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)  # indeterminate: we cannot know how long it takes
        self.progress.setTextVisible(False)
        self.progress.setMaximumWidth(self.fontMetrics().horizontalAdvance("0") * 16)
        top.addWidget(self.busy_label)
        top.addWidget(self.progress)
        self.choose_button = QPushButton(toolbar_icon("folder"), "다른 파일 선택")
        self.choose_button.setToolTip("다른 CSV 파일을 선택합니다 (Ctrl+O)")
        self.rescan_button = QPushButton(toolbar_icon("reload"), "다시 검사")
        self.rescan_button.setToolTip("같은 파일을 디스크에서 다시 읽어 검사합니다 (F5)")
        self.rescan_button.setProperty("primary", True)
        self.choose_button.clicked.connect(self.choose_file)
        self.rescan_button.clicked.connect(self.rescan)
        top.addWidget(self.choose_button)
        top.addWidget(self.rescan_button)
        layout.addLayout(top)

        self.body = QStackedWidget()
        self.body.addWidget(self._build_result_view())
        self.body.addWidget(self._build_problem_view())
        busy = QLabel("검사 결과를 기다리는 중입니다...")
        busy.setObjectName("secondary")
        busy.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body.addWidget(busy)
        layout.addWidget(self.body, 1)
        return page

    def _build_result_view(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING_M)

        cards = QHBoxLayout()
        cards.setSpacing(SPACING_M)
        self.card_total = StatCard("전체 오브젝트", "total")
        self.card_valid = StatCard("정상 오브젝트", "valid", icon_valid=True)
        self.card_error = StatCard("오류 오브젝트", "error", icon_valid=False)
        for card in (self.card_total, self.card_valid, self.card_error):
            cards.addWidget(card, 1)
        ratio_card = QFrame()
        ratio_card.setObjectName("card")
        ratio_layout = QVBoxLayout(ratio_card)
        self._ratio_layout = ratio_layout
        ratio_layout.setContentsMargins(SPACING_L, SPACING_M, SPACING_L, SPACING_M)
        caption = QLabel("정상 비율")
        caption.setObjectName("cardCaption")
        self.ratio_label = QLabel("-")
        self.ratio_label.setObjectName("cardValue")
        self.ratio_bar = RatioBar()
        ratio_layout.addWidget(caption)
        ratio_layout.addWidget(self.ratio_label)
        ratio_layout.addWidget(self.ratio_bar)
        cards.addWidget(ratio_card, 2)
        layout.addLayout(cards)

        self.banner = QLabel()
        self.banner.setObjectName("banner")
        self.banner.setWordWrap(True)
        self.banner.hide()
        layout.addWidget(self.banner)

        filters = QHBoxLayout()
        filters.setSpacing(0)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_buttons: dict[str, QPushButton] = {}
        segment_names = ((FILTER_ALL, "first"), (FILTER_OK, "middle"), (FILTER_ERROR, "last"))
        for mode, position in segment_names:
            button = QPushButton()
            button.setCheckable(True)
            button.setProperty("segment", position)
            self.filter_group.addButton(button)
            self.filter_buttons[mode] = button
            filters.addWidget(button)
        self.filter_buttons[FILTER_ALL].setChecked(True)
        self._set_filter_counts(None)
        self.filter_group.buttonToggled.connect(self._on_filter_toggled)
        filters.addSpacing(SPACING_L)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("오브젝트 이름 검색 (Ctrl+F)")
        self.search_edit.setToolTip("오브젝트 이름의 일부를 입력하면 대소문자 구분 없이 찾습니다 (Ctrl+F)")
        self.search_edit.setAcceptDrops(False)  # a dropped file goes to the window, not into the text
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_search_changed)
        filters.addWidget(self.search_edit, 1)
        layout.addLayout(filters)

        self.model = ResultTableModel(self)
        self.proxy = ResultFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        table_box = QWidget()
        table_layout = QVBoxLayout(table_box)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(SPACING_S)
        self.empty_hint = QLabel("조건에 맞는 항목이 없습니다. 필터를 [전체]로 바꾸거나 검색어를 지워 보세요.")
        self.empty_hint.setObjectName("emptyHint")
        self.empty_hint.setWordWrap(True)
        self.empty_hint.hide()
        table_layout.addWidget(self.empty_hint)
        self.table = QTableView()
        self._setup_table()
        table_layout.addWidget(self.table, 1)
        splitter.addWidget(table_box)
        self.detail = DetailPanel()
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([660, 400])
        layout.addWidget(splitter, 1)

        for signal in (self.proxy.rowsInserted, self.proxy.rowsRemoved):
            signal.connect(self._update_empty_hint)
        self.proxy.modelReset.connect(self._update_empty_hint)
        self.proxy.layoutChanged.connect(self._update_empty_hint)
        return view

    def _setup_table(self) -> None:
        table = self.table
        table.setModel(self.proxy)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSortingEnabled(True)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.verticalHeader().hide()
        row_height = round(self.fontMetrics().height() * 1.9)
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        table.verticalHeader().setDefaultSectionSize(row_height)
        header = table.horizontalHeader()
        header.setStretchLastSection(True)
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        unit = self.fontMetrics().horizontalAdvance("0")
        for column, width in ((COLUMN_LINE, 6), (COLUMN_NAME, 24), (COLUMN_SCALE, 10),
                              (COLUMN_STATUS, 10), (COLUMN_REASON, 20)):
            table.setColumnWidth(column, unit * width)
        table.sortByColumn(COLUMN_LINE, Qt.SortOrder.AscendingOrder)
        table.selectionModel().selectionChanged.connect(self._update_detail)

    def _build_problem_view(self) -> QWidget:
        view = QWidget()
        outer = QVBoxLayout(view)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame()
        panel.setObjectName("problemPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(SPACING_XL, SPACING_XL, SPACING_XL, SPACING_XL)
        layout.setSpacing(SPACING_M)
        self.problem_title = QLabel()
        self.problem_title.setObjectName("problemTitle")
        self.problem_title.setWordWrap(True)
        self.problem_subtitle = QLabel()
        self.problem_subtitle.setObjectName("problemSubtitle")
        self.problem_subtitle.setWordWrap(True)
        self.problem_file = QLabel()
        self.problem_file.setObjectName("secondary")
        self.problem_cause = QLabel()
        self.problem_cause.setWordWrap(True)
        self.problem_cause.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        fix_caption = QLabel("이렇게 해결하세요")
        fix_caption.setObjectName("secondary")
        self.problem_fix = QLabel()
        self.problem_fix.setWordWrap(True)
        self.problem_fix.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for widget in (self.problem_title, self.problem_subtitle, self.problem_file, self.problem_cause, fix_caption,
                       self.problem_fix):
            layout.addWidget(widget)
        layout.addStretch(1)
        outer.addWidget(panel)
        return view

    # ------------------------------------------------------------------ public entry points
    @property
    def state(self) -> str:
        return self._state

    @property
    def result(self) -> Optional[ValidationResult]:
        return self._result

    def choose_file(self) -> None:
        """Ask the user for a CSV file (button handler)."""
        if self._state == STATE_VALIDATING:
            self.notice.show_message("info", BUSY_TEXT)
            return
        name, _ = QFileDialog.getOpenFileName(self, "CSV 파일 선택", str(self._last_dir),
                                              "CSV 파일 (*.csv)")
        if name:
            self.open_file(Path(name))

    def open_sample(self) -> None:
        if self._sample_path is None or not self._sample_path.is_file():
            self.notice.show_message("error", "예제 파일(scene.csv)을 찾을 수 없습니다. "
                                              "프로그램을 다시 설치하거나, 직접 CSV 파일을 선택해 주세요.")
            return
        self.open_file(self._sample_path, is_sample=True)

    def open_file(self, path: Path | str, is_sample: bool = False) -> bool:
        """Single entry point for dialog / drop / sample / command line. True if a check started."""
        if self._state == STATE_VALIDATING:
            self.notice.show_message("info", BUSY_TEXT)
            return False
        if isinstance(path, str) and not path.strip():  # Path("") would silently mean "this folder"
            self.notice.show_message("error", "파일을 찾을 수 없습니다. 파일 경로가 비어 있습니다.")
            return False
        path = Path(path)
        problem = self._selection_problem(path)
        if problem:
            self.notice.show_message("error", problem)
            return False
        self._current_path = path
        self._is_sample = is_sample
        self._last_dir = path.parent
        self._start_validation(keep_filters=False)
        return True

    def rescan(self) -> None:
        """Read the same file from disk again (the user may have edited it meanwhile)."""
        if self._state == STATE_VALIDATING:
            self.notice.show_message("info", BUSY_TEXT)
            return
        if self._current_path is not None:
            self._start_validation(keep_filters=True)

    def handle_dropped_paths(self, paths: Sequence[Path]) -> None:
        if not paths:
            return
        if self._state == STATE_VALIDATING:
            self.notice.show_message("info", BUSY_TEXT)
            return
        csv_files = [p for p in paths if p.suffix.lower() == ".csv" and p.is_file()]
        if not csv_files:
            self.notice.show_message("error", self._selection_problem(paths[0])
                                     or "CSV 파일(.csv)만 열 수 있습니다.")
            return
        started = self.open_file(csv_files[0])
        if started and len(paths) > 1:  # shown after the start, because a new check clears notices
            self.notice.show_message("info", "여러 파일이 놓였습니다. 첫 번째 CSV 파일만 검사합니다: "
                                             + csv_files[0].name)

    @staticmethod
    def _selection_problem(path: Path) -> Optional[str]:
        if path.is_dir():
            return "폴더는 검사할 수 없습니다. CSV 파일을 선택해 주세요."
        if not path.exists():
            return "파일을 찾을 수 없습니다. 이동되었거나 삭제되었는지 확인해 주세요: " + path.name
        if path.suffix.lower() != ".csv":
            return "CSV 파일(.csv)만 열 수 있습니다. 선택한 파일: " + path.name
        return None

    # ------------------------------------------------------------------ drag and drop
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.drop_zone.set_drag_active(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802
        self.drop_zone.set_drag_active(False)
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self.drop_zone.set_drag_active(False)
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        event.acceptProposedAction()
        if not paths:
            self.notice.show_message("error", "내 컴퓨터에 있는 CSV 파일만 열 수 있습니다.")
            return
        self.handle_dropped_paths(paths)

    # ------------------------------------------------------------------ validation flow
    def _start_validation(self, keep_filters: bool) -> None:
        if self._current_path is None:
            return
        self._generation += 1
        self._result = None
        self.notice.hide()
        # wipe everything from the previous check
        self.model.set_objects(())
        self._sync_sort_indicator()
        for card in (self.card_total, self.card_valid, self.card_error):
            card.set_value(None)
        self.ratio_label.setText("-")
        self.ratio_bar.set_counts(0, 0)
        self._set_filter_counts(None)
        self.detail.show_object(None)
        self.banner.hide()
        self.empty_hint.hide()
        if not keep_filters:
            self._reset_filters()
        self.file_label.set_full_text(self._display_name(), str(self._current_path))
        self._set_state(STATE_VALIDATING)

        thread = ValidationThread(self._client, self._current_path, self._generation)
        thread.succeeded.connect(self._on_succeeded)
        thread.failed.connect(self._on_failed)
        self._thread = thread
        thread.start()

    def _display_name(self) -> str:
        if self._current_path is None:
            return ""
        return "scene.csv (예제)" if self._is_sample else self._current_path.name

    def _accept_signal(self, generation: int) -> bool:
        """True if the signal belongs to the check that is running now; then the thread is joined.

        Signals of an outdated check (e.g. arriving after the window was closed) are ignored.
        """
        if generation != self._generation:
            return False
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.wait()  # run() already emitted its last signal, so this returns at once
            thread.deleteLater()
        return True

    def _on_succeeded(self, generation: int, result: ValidationResult) -> None:
        if not self._accept_signal(generation):
            return
        try:
            if result.status == "input_error" and result.input_error is not None:
                message = input_error_message(result.input_error.code, result.input_error.line)
                self._show_problem("파일 형식을 확인해 주세요", message.title, message)
            else:
                self._show_result(result)
        except Exception:  # a bug in our own display code must not leave the window "checking" forever
            log.exception("failed to show the validation result")
            self._recover_from_slot_error()
        self.validation_finished.emit()

    def _on_failed(self, generation: int, exc: object) -> None:
        if not self._accept_signal(generation):
            return
        try:
            if isinstance(exc, EngineNotFoundError):  # developer hint: never shown to the user
                log.error("engine executable not found; build it with scripts\\check-build.cmd "
                          "or set SCENE_VALIDATOR_ENGINE")
            message = engine_error_message(exc)  # type: ignore[arg-type]
            self._show_problem(message.title, "", message)
        except Exception:
            log.exception("failed to show the validation failure")
            self._recover_from_slot_error()
        self.validation_finished.emit()

    def _recover_from_slot_error(self) -> None:
        """Leave the 'checking' state with a plain Korean message, whatever went wrong before."""
        self._result = None
        try:
            self.model.set_objects(())
            self._sync_sort_indicator()
            self.detail.show_object(None)
            message = engine_error_message(RuntimeError())  # generic "unexpected error" text
            self._show_problem(message.title, "", message)
        except Exception:
            log.exception("could not show the error screen either")
            self._set_state(STATE_IDLE)
            self.notice.show_message("error", "예상하지 못한 오류가 발생했습니다. "
                                              "프로그램을 다시 시작해 주세요.")

    def _show_problem(self, heading: str, subtitle: str, message: Message) -> None:
        self.problem_title.setText(heading)
        self.problem_subtitle.setText(subtitle)
        self.problem_subtitle.setVisible(bool(subtitle))
        self.problem_file.setText("파일: " + self._display_name())
        self.problem_cause.setText(message.cause)
        self.problem_fix.setText(message.fix)
        self._set_state(STATE_ERROR)

    def _show_result(self, result: ValidationResult) -> None:
        summary = result.summary
        if summary is None:
            raise ValueError("the engine result has no summary")
        self._result = result
        self.model.set_objects(result.objects)
        self._sync_sort_indicator()
        self.card_total.set_value(summary.total)
        self.card_valid.set_value(summary.valid)
        self.card_error.set_value(summary.error)
        self._set_filter_counts((summary.total, summary.valid, summary.error))
        self.ratio_bar.set_counts(summary.valid, summary.error)
        if summary.total > 0:
            self.ratio_label.setText("정상 %d%%" % (summary.valid * 100 // summary.total))
        else:
            self.ratio_label.setText("-")

        if summary.total == 0:
            self._show_banner("info", "검사할 오브젝트가 없습니다. 헤더 아래에 데이터 행을 추가했는지 확인하세요.")
        elif summary.error == 0:
            self._show_banner("success", "모든 오브젝트가 정상입니다. %d개를 검사했습니다." % summary.total)
        else:
            self.banner.hide()

        # A kept filter that now matches nothing would look like a broken screen: fall back to all.
        if self.proxy.rowCount() == 0 and summary.total > 0:
            self._reset_filters()
        self._select_first_row(result)
        self._update_empty_hint()
        self._set_state(STATE_RESULT)

    def _sync_sort_indicator(self) -> None:
        """Show the model's current sort (line number, ascending after a new result) in the header."""
        header = self.table.horizontalHeader()
        column, order = self.model.sort_state()
        blocked = header.blockSignals(True)  # only the arrow changes; do not sort again
        header.setSortIndicator(column, order)
        header.blockSignals(blocked)

    def _show_banner(self, kind: str, text: str) -> None:
        self.banner.setProperty("kind", kind)
        self.banner.setText(text)
        repolish(self.banner)
        self.banner.show()

    def _select_first_row(self, result: ValidationResult) -> None:
        if not result.objects:
            return
        # Ask the model: it knows the display order (result.objects may not be in line order).
        target = max(self.model.first_error_row(), 0)
        proxy_index = self.proxy.mapFromSource(self.model.index(target, 0))
        if not proxy_index.isValid():  # hidden by a kept filter: take the first visible row
            proxy_index = self.proxy.index(0, 0)
        if proxy_index.isValid():
            self.table.selectRow(proxy_index.row())
            self.table.scrollTo(proxy_index)

    # ------------------------------------------------------------------ state / view helpers
    def _set_state(self, state: str) -> None:
        self._state = state
        busy = state == STATE_VALIDATING
        if state == STATE_IDLE:
            self.stack.setCurrentIndex(PAGE_HOME)
        else:
            self.stack.setCurrentIndex(PAGE_RESULT)
            self.body.setCurrentIndex({STATE_VALIDATING: BODY_BUSY, STATE_RESULT: BODY_RESULT,
                                       STATE_ERROR: BODY_PROBLEM}[state])
        self.busy_label.setVisible(busy)
        self.progress.setVisible(busy)
        self.choose_button.setEnabled(not busy)
        self.rescan_button.setEnabled(not busy)
        self.drop_zone.choose_button.setEnabled(not busy)
        self.drop_zone.sample_button.setEnabled(not busy)

    def _set_filter_counts(self, counts: Optional[tuple[int, int, int]]) -> None:
        total, valid, error = counts if counts is not None else (None, None, None)
        for mode, caption, count in ((FILTER_ALL, "전체", total), (FILTER_OK, "정상", valid),
                                     (FILTER_ERROR, "오류", error)):
            button = self.filter_buttons[mode]
            text = caption if count is None else "%s %s" % (caption, format(count, ","))
            button.setText(text)
            # The checked button is bold (see style.qss), so measure with a bold font: never clipped.
            bold = QFont(button.font())
            bold.setBold(True)
            button.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(text) + SEGMENT_EXTRA_WIDTH)

    def _reset_filters(self) -> None:
        self.filter_buttons[FILTER_ALL].setChecked(True)
        self.search_edit.clear()

    def _on_filter_toggled(self, button: QAbstractButton, checked: bool) -> None:
        if checked:
            for mode, candidate in self.filter_buttons.items():
                if candidate is button:
                    self.proxy.set_status_filter(mode)
            self._clear_detail_if_unselected()

    def _on_search_changed(self, text: str) -> None:
        self.proxy.set_search_text(text)
        self._clear_detail_if_unselected()

    def _update_empty_hint(self) -> None:
        show = self.model.rowCount() > 0 and self.proxy.rowCount() == 0
        self.empty_hint.setVisible(show)

    def _clear_detail_if_unselected(self) -> None:
        """A filter that hides the selected row removes the selection without a selectionChanged
        signal, so the detail panel would keep showing the old object: check once per filter change."""
        if not self.table.selectionModel().hasSelection():
            self.detail.show_object(None)

    def _update_detail(self, *_args) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self.detail.show_object(None)
            return
        source_row = self.proxy.mapToSource(rows[0]).row()
        self.detail.show_object(self.model.object_at(source_row))

    # ------------------------------------------------------------------ closing
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self.shutdown_thread()
        super().closeEvent(event)

    def _close_wait_ms(self) -> int:
        """Engine timeout of the client + a grace period (see CLOSE_WAIT_MS)."""
        timeout = getattr(self._client, "timeout_seconds", ENGINE_TIMEOUT_SECONDS)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            timeout = ENGINE_TIMEOUT_SECONDS
        return int((timeout + CLOSE_GRACE_SECONDS) * 1000)

    def shutdown_thread(self) -> None:
        """Stop waiting for the running check safely. Called by closeEvent and aboutToQuit.

        Safe to call repeatedly: the first call takes the thread out of self._thread, so later
        calls (e.g. closeEvent first, aboutToQuit afterwards) find nothing to do.
        """
        thread = self._thread
        if thread is None:
            return
        self._thread = None
        self._generation += 1  # anything still in flight is now "outdated"
        for signal, slot in ((thread.succeeded, self._on_succeeded), (thread.failed, self._on_failed)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        if thread.isRunning():
            self.hide()  # the window disappears at once; only the process waits for the thread
            # No terminate(): killing the thread would leave the engine process running as an
            # orphan. The client's own timeout kills the engine and returns, and we wait longer.
            if not thread.wait(self._close_wait_ms()):
                log.error("validation thread did not stop within %d ms", self._close_wait_ms())
                _STUCK_THREADS.append(thread)  # keep it alive: destroying a running QThread aborts
                return
        thread.deleteLater()
