"""Table model (what rows exist) and proxy model (which rows are shown, in what order).

Valid/error status comes only from the engine result (`ObjectResult.errors`).
"""
from __future__ import annotations

import math
import re
from typing import Any, Optional, Sequence

from PySide6.QtCore import (
    QAbstractTableModel, QModelIndex, QPersistentModelIndex, QSortFilterProxyModel, Qt,
)

from .messages_ko import validation_message
from .models import ObjectResult
from .widgets import status_icon

OBJECT_ROLE = int(Qt.ItemDataRole.UserRole)  # the ObjectResult itself
SORT_ROLE = int(Qt.ItemDataRole.UserRole) + 1  # value used when sorting

COLUMN_LINE, COLUMN_NAME, COLUMN_SCALE, COLUMN_STATUS, COLUMN_REASON = range(5)
HEADERS = ("줄", "오브젝트 이름", "Scale", "상태", "오류 원인")

FILTER_ALL, FILTER_OK, FILTER_ERROR = "all", "ok", "error"

_ALIGN_RIGHT = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
_ALIGN_LEFT = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


def reason_text(obj: ObjectResult) -> str:
    """Short Korean summary of the engine's error codes, e.g. '이름 중복 · Scale 값 오류'."""
    return " · ".join(validation_message(code).title for code in obj.errors)


class _Row:
    """One table row with everything computed once (display texts and sort keys).

    Comparing identity (no __eq__) matters: two rows with equal content are still different rows.
    """
    __slots__ = ("obj", "line_text", "status_text", "reason", "name_key", "scale_key", "valid")

    def __init__(self, obj: ObjectResult) -> None:
        self.obj = obj
        self.valid = obj.is_valid
        self.line_text = str(obj.line)
        self.status_text = "정상" if self.valid else "오류"
        self.reason = reason_text(obj)
        self.name_key = obj.name.casefold()
        self.scale_key = _scale_sort_key(obj.scale)


# Number shapes the engine's Scale column can contain (decimal, exponent, inf, nan), ASCII only.
_NUMBER_RE = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?|[+-]?(inf|nan)", re.ASCII)


def _scale_sort_key(text: str) -> Optional[float]:
    """Number used only to order the Scale column. None (not a usable number) sorts last.

    This is NOT a validity check: whether Scale is valid is decided by the engine alone. Only text
    shaped like a plain number is converted (so "1_0", full-width digits or "infinity", which
    Python's float() would accept, are treated as unreadable here).
    """
    cleaned = text.strip().lower()
    if not _NUMBER_RE.fullmatch(cleaned):
        return None
    value = float(cleaned)
    return None if math.isnan(value) else value


class ResultTableModel(QAbstractTableModel):
    """Rows of the engine result. Sorting happens here (once, with cached keys), not in Qt's proxy.

    QSortFilterProxyModel would call our Python data() about n*log(n) times to sort, which takes
    many seconds for 50,000 rows. Sorting the Python list directly takes a fraction of a second.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._original: list[_Row] = []  # engine order (= CSV line order)
        self._rows: list[_Row] = []  # what the table shows (sorted)
        self._sort_column = COLUMN_LINE
        self._sort_order = Qt.SortOrder.AscendingOrder

    def set_objects(self, objects: Sequence[ObjectResult]) -> None:
        rows = [_Row(obj) for obj in objects]
        rows.sort(key=lambda row: row.obj.line)  # normally already in order: this is a cheap check
        self.beginResetModel()
        self._original = rows
        self._rows = list(rows)
        self._sort_column = COLUMN_LINE
        self._sort_order = Qt.SortOrder.AscendingOrder
        self.endResetModel()

    def sort_state(self) -> tuple[int, Qt.SortOrder]:
        return self._sort_column, self._sort_order

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        if not (0 <= column < len(HEADERS)):
            return
        if (column, order) == (self._sort_column, self._sort_order):
            return
        descending = order == Qt.SortOrder.DescendingOrder
        # Always start from the original order, so equal values keep their CSV line order.
        if column == COLUMN_SCALE:
            usable = [row for row in self._original if row.scale_key is not None]
            usable.sort(key=lambda row: row.scale_key, reverse=descending)
            unusable = [row for row in self._original if row.scale_key is None]
            new_rows = usable + unusable  # not-a-number values stay at the end in both directions
        else:
            new_rows = sorted(self._original, key=_SORT_KEYS[column], reverse=descending)
        self.layoutAboutToBeChanged.emit()
        old_persistent = self.persistentIndexList()
        old_rows = [self._rows[index.row()] for index in old_persistent]
        self._rows = new_rows
        self._sort_column, self._sort_order = column, order
        if old_persistent:  # keep the selected row selected after it moved
            position = {id(row): i for i, row in enumerate(new_rows)}
            self.changePersistentIndexList(
                old_persistent,
                [self.index(position[id(row)], index.column()) for row, index in zip(old_rows, old_persistent)])
        self.layoutChanged.emit()

    def first_error_row(self) -> int:
        """Row (in the current display order) of the first object with an error, or -1."""
        return next((i for i, row in enumerate(self._rows) if not row.valid), -1)

    def object_at(self, row: int) -> ObjectResult:
        return self._rows[row].obj

    def matches(self, row: int, status_filter: str, search_key: str) -> bool:
        """Fast check for the proxy's row filter (uses the cached lower-case name)."""
        item = self._rows[row]
        if status_filter == FILTER_OK and not item.valid:
            return False
        if status_filter == FILTER_ERROR and item.valid:
            return False
        return not search_key or search_key in item.name_key

    def snapshot(self, status_filter: str = FILTER_ALL, search_key: str = "") -> tuple[ObjectResult, ...]:
        """The objects the table would show for this filter, in the current display order.

        Returns an immutable tuple of immutable objects (a snapshot): a background thread can use it
        while the user keeps sorting or filtering. Uses the cached rows, so 50,000 rows take a few ms.
        """
        return tuple(row.obj for row in self._rows
                     if (status_filter == FILTER_ALL or (status_filter == FILTER_OK) == row.valid)
                     and (not search_key or search_key in row.name_key))

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return HEADERS[section] if 0 <= section < len(HEADERS) else None
        return None

    def flags(self, index: QModelIndex | QPersistentModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable  # read-only

    def data(self, index: QModelIndex | QPersistentModelIndex,
             role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if column == COLUMN_LINE:
                return row.line_text
            if column == COLUMN_NAME:
                return row.obj.name
            if column == COLUMN_SCALE:
                return row.obj.scale
            if column == COLUMN_STATUS:
                return row.status_text
            if column == COLUMN_REASON:
                return row.reason
        elif role == Qt.ItemDataRole.DecorationRole:
            if column == COLUMN_STATUS:
                return status_icon(row.valid)
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            return _ALIGN_RIGHT if column in (COLUMN_LINE, COLUMN_SCALE) else _ALIGN_LEFT
        elif role == Qt.ItemDataRole.ToolTipRole:
            if column == COLUMN_REASON and row.reason:
                return row.reason
        elif role == OBJECT_ROLE:
            return row.obj
        elif role == SORT_ROLE:  # the value this column is ordered by
            if column == COLUMN_SCALE:
                return row.scale_key
            return _SORT_KEYS[column](row)
        return None


_SORT_KEYS = {
    COLUMN_LINE: lambda row: row.obj.line,  # a number, so 10 sorts after 2
    COLUMN_NAME: lambda row: row.name_key,
    COLUMN_SCALE: lambda row: row.scale_key,
    COLUMN_STATUS: lambda row: 0 if row.valid else 1,
    COLUMN_REASON: lambda row: row.reason,
}


class ResultFilterProxyModel(QSortFilterProxyModel):
    """Status filter (all / ok / error) + case-insensitive name search.

    Sorting is delegated to the source model (see ResultTableModel), so this proxy never sorts
    by itself; it only decides which rows are visible.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._status_filter = FILTER_ALL
        self._search = ""
        self._search_key = ""
        self.sort_locked = False  # True while a report is being saved: re-sorting 50,000 rows would
        # compete with the saving thread for the interpreter lock and freeze the window

    def status_filter(self) -> str:
        return self._status_filter

    def search_text(self) -> str:
        return self._search

    def set_status_filter(self, mode: str) -> None:
        if mode not in (FILTER_ALL, FILTER_OK, FILTER_ERROR):
            raise ValueError("unknown filter mode: %r" % (mode,))
        if mode != self._status_filter:
            self.beginFilterChange()
            self._status_filter = mode
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def set_search_text(self, text: str) -> None:
        if text != self._search:
            self.beginFilterChange()
            self._search = text
            self._search_key = text.casefold()
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def visible_objects(self) -> tuple[ObjectResult, ...]:
        """Snapshot of what the table shows now (current filter + search, current sort order)."""
        source = self.sourceModel()
        if not isinstance(source, ResultTableModel):
            return ()
        return source.snapshot(self._status_filter, self._search_key)

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        source = self.sourceModel()
        if isinstance(source, ResultTableModel) and not self.sort_locked:
            source.sort(column, order)

    def filterAcceptsRow(self, source_row: int,
                         source_parent: QModelIndex | QPersistentModelIndex) -> bool:
        source = self.sourceModel()
        if not isinstance(source, ResultTableModel):
            return True
        return source.matches(source_row, self._status_filter, self._search_key)
