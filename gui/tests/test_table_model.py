"""Tests for gui.table_model (QT_QPA_PLATFORM=offscreen: no window appears)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import math
import time
import unittest

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import QApplication

from gui.models import ObjectResult
from gui.table_model import (
    COLUMN_LINE, COLUMN_NAME, COLUMN_REASON, COLUMN_SCALE, COLUMN_STATUS, FILTER_ALL, FILTER_ERROR,
    FILTER_OK, OBJECT_ROLE, SORT_ROLE, ResultFilterProxyModel, ResultTableModel,
    _scale_sort_key,
)

APP = QApplication.instance() or QApplication([])

OBJECTS = (
    ObjectResult(2, "SM_Car", "1.0", ()),
    ObjectResult(3, "SM_Tree", "0.0", ("INVALID_SCALE",)),
    ObjectResult(10, "bad name", "2", ("INVALID_NAME", "DUPLICATE_NAME")),
    ObjectResult(11, "SM_car", "1", ()),
    ObjectResult(12, "SM_한글_#", "x", ("INVALID_NAME",)),
)


def make(objects=OBJECTS):
    model = ResultTableModel()
    model.set_objects(objects)
    proxy = ResultFilterProxyModel()
    proxy.setSourceModel(model)
    return model, proxy


def names(proxy):
    return [proxy.index(r, COLUMN_NAME).data() for r in range(proxy.rowCount())]


class ModelTest(unittest.TestCase):
    def test_shape_and_roles(self):
        model, _ = make()
        self.assertEqual(model.rowCount(), 5)
        self.assertEqual(model.columnCount(), 5)
        self.assertEqual(model.rowCount(model.index(0, 0)), 0)  # flat table: no children
        row = 2
        self.assertEqual(model.index(row, COLUMN_LINE).data(), "10")
        self.assertEqual(model.index(row, COLUMN_NAME).data(), "bad name")
        self.assertEqual(model.index(row, COLUMN_SCALE).data(), "2")
        self.assertEqual(model.index(row, COLUMN_STATUS).data(), "오류")
        self.assertEqual(model.index(0, COLUMN_STATUS).data(), "정상")
        self.assertEqual(model.index(0, COLUMN_REASON).data(), "")
        self.assertEqual(model.index(row, COLUMN_REASON).data(), "이름 규칙 위반 · 이름 중복")
        self.assertFalse(model.index(0, COLUMN_STATUS).data(Qt.ItemDataRole.DecorationRole).isNull())
        self.assertIsNone(model.index(0, COLUMN_NAME).data(Qt.ItemDataRole.DecorationRole))
        self.assertIs(model.index(1, 0).data(OBJECT_ROLE), OBJECTS[1])
        self.assertEqual(model.index(row, COLUMN_LINE).data(SORT_ROLE), 10)
        self.assertEqual(model.headerData(COLUMN_LINE, Qt.Orientation.Horizontal), "줄")
        self.assertIsNone(model.data(QModelIndex()))

    def test_not_editable(self):
        model, _ = make()
        flags = model.flags(model.index(0, 0))
        self.assertFalse(flags & Qt.ItemFlag.ItemIsEditable)
        self.assertTrue(flags & Qt.ItemFlag.ItemIsSelectable)
        self.assertFalse(model.setData(model.index(0, 0), "x"))

    def test_empty_and_reset(self):
        model, proxy = make(())
        self.assertEqual((model.rowCount(), proxy.rowCount()), (0, 0))
        model.set_objects(OBJECTS)
        self.assertEqual(proxy.rowCount(), 5)
        model.set_objects(OBJECTS[:1])
        self.assertEqual(names(proxy), ["SM_Car"])
        model.set_objects(())
        self.assertEqual(proxy.rowCount(), 0)


class ProxyTest(unittest.TestCase):
    def test_status_filter(self):
        _, proxy = make()
        self.assertEqual(proxy.rowCount(), 5)
        proxy.set_status_filter(FILTER_OK)
        self.assertEqual(names(proxy), ["SM_Car", "SM_car"])
        proxy.set_status_filter(FILTER_ERROR)
        self.assertEqual(names(proxy), ["SM_Tree", "bad name", "SM_한글_#"])
        proxy.set_status_filter(FILTER_ALL)
        self.assertEqual(proxy.rowCount(), 5)
        with self.assertRaises(ValueError):
            proxy.set_status_filter("nonsense")

    def test_search(self):
        _, proxy = make()
        proxy.set_search_text("sm_car")  # case-insensitive
        self.assertEqual(names(proxy), ["SM_Car", "SM_car"])
        proxy.set_search_text("ree")  # partial
        self.assertEqual(names(proxy), ["SM_Tree"])
        proxy.set_search_text("한글")
        self.assertEqual(names(proxy), ["SM_한글_#"])
        proxy.set_search_text("_#")
        self.assertEqual(names(proxy), ["SM_한글_#"])
        proxy.set_search_text("[.*(")  # regex characters are plain text
        self.assertEqual(proxy.rowCount(), 0)
        proxy.set_search_text("")
        self.assertEqual(proxy.rowCount(), 5)

    def test_filter_and_search_combined(self):
        _, proxy = make()
        proxy.set_status_filter(FILTER_ERROR)
        proxy.set_search_text("sm_")
        self.assertEqual(names(proxy), ["SM_Tree", "SM_한글_#"])
        proxy.set_status_filter(FILTER_OK)
        self.assertEqual(names(proxy), ["SM_Car", "SM_car"])

    def test_filter_survives_model_reset(self):
        model, proxy = make()
        proxy.set_status_filter(FILTER_ERROR)
        model.set_objects(OBJECTS[:2])
        self.assertEqual(names(proxy), ["SM_Tree"])

    def test_sort_line_numbers_numerically(self):
        _, proxy = make()
        proxy.sort(COLUMN_LINE, Qt.SortOrder.AscendingOrder)
        lines = [proxy.index(r, COLUMN_LINE).data() for r in range(proxy.rowCount())]
        self.assertEqual(lines, ["2", "3", "10", "11", "12"])  # "10" is after "2"
        proxy.sort(COLUMN_LINE, Qt.SortOrder.DescendingOrder)
        self.assertEqual(proxy.index(0, COLUMN_LINE).data(), "12")

    def test_sort_by_status_puts_errors_last_when_ascending(self):
        _, proxy = make()
        proxy.sort(COLUMN_STATUS, Qt.SortOrder.AscendingOrder)
        statuses = [proxy.index(r, COLUMN_STATUS).data() for r in range(proxy.rowCount())]
        self.assertEqual(statuses, ["정상", "정상", "오류", "오류", "오류"])


class SortTest(unittest.TestCase):
    """Sorting is done by the source model with cached keys (the proxy only filters)."""

    def test_sort_by_name_ignores_case_and_keeps_line_order_for_ties(self):
        _, proxy = make()
        proxy.sort(COLUMN_NAME, Qt.SortOrder.AscendingOrder)
        self.assertEqual(names(proxy), ["bad name", "SM_Car", "SM_car", "SM_Tree", "SM_한글_#"])
        proxy.sort(COLUMN_NAME, Qt.SortOrder.DescendingOrder)
        # SM_Car (line 2) and SM_car (line 11) are equal when case is ignored: line order is kept
        self.assertEqual(names(proxy), ["SM_한글_#", "SM_Tree", "SM_Car", "SM_car", "bad name"])

    def test_sort_scale_is_numeric_and_unreadable_values_stay_last(self):
        objects = (ObjectResult(2, "a", "10", ()), ObjectResult(3, "b", "9.5", ()),
                   ObjectResult(4, "c", "abc", ()), ObjectResult(5, "d", "-1", ("INVALID_SCALE",)),
                   ObjectResult(6, "e", "nan", ("INVALID_SCALE",)), ObjectResult(7, "f", "inf", ()))
        _, proxy = make(objects)
        proxy.sort(COLUMN_SCALE, Qt.SortOrder.AscendingOrder)
        self.assertEqual(names(proxy), ["d", "b", "a", "f", "c", "e"])  # "10" after "9.5"
        proxy.sort(COLUMN_SCALE, Qt.SortOrder.DescendingOrder)
        self.assertEqual(names(proxy), ["f", "a", "b", "d", "c", "e"])  # still last when descending

    def test_sort_by_reason_and_status(self):
        _, proxy = make()
        proxy.sort(COLUMN_REASON, Qt.SortOrder.AscendingOrder)
        reasons = [proxy.index(r, COLUMN_REASON).data() for r in range(proxy.rowCount())]
        self.assertEqual(reasons, sorted(reasons))
        self.assertEqual(reasons[:2], ["", ""])
        proxy.sort(COLUMN_STATUS, Qt.SortOrder.DescendingOrder)
        self.assertEqual(proxy.index(0, COLUMN_STATUS).data(), "오류")

    def test_selection_follows_its_row_when_sorting(self):
        model, proxy = make()
        # "SM_Car" (line 2) is row 0 in line order but the second-to-last by name, descending.
        selected = QPersistentModelIndex(proxy.index(0, COLUMN_NAME))
        self.assertEqual(selected.data(), "SM_Car")
        proxy.sort(COLUMN_NAME, Qt.SortOrder.DescendingOrder)
        self.assertEqual(names(proxy), ["SM_한글_#", "SM_Tree", "SM_Car", "SM_car", "bad name"])
        self.assertEqual(selected.row(), 2)  # the row really moved ...
        self.assertEqual(selected.data(), "SM_Car")  # ... and the index followed it
        self.assertEqual(proxy.mapToSource(proxy.index(selected.row(), 0)).data(OBJECT_ROLE).line, 2)
        proxy.sort(COLUMN_LINE, Qt.SortOrder.AscendingOrder)
        self.assertEqual((selected.row(), selected.data()), (0, "SM_Car"))
        self.assertEqual(model.object_at(0).name, "SM_Car")

    def test_selection_follows_its_row_when_sorting_with_filter(self):
        _, proxy = make()
        proxy.set_status_filter(FILTER_ERROR)  # SM_Tree, bad name, SM_한글_#
        selected = QPersistentModelIndex(proxy.index(0, COLUMN_NAME))
        self.assertEqual((selected.row(), selected.data()), (0, "SM_Tree"))
        proxy.sort(COLUMN_NAME, Qt.SortOrder.AscendingOrder)  # bad name, SM_Tree, SM_한글_#
        self.assertEqual((selected.row(), selected.data()), (1, "SM_Tree"))
        proxy.sort(COLUMN_NAME, Qt.SortOrder.DescendingOrder)  # SM_한글_#, SM_Tree, bad name
        self.assertEqual((selected.row(), selected.data()), (1, "SM_Tree"))
        proxy.sort(COLUMN_LINE, Qt.SortOrder.DescendingOrder)  # 12, 10, 3
        self.assertEqual((selected.row(), selected.data()), (2, "SM_Tree"))

    def test_first_error_row_follows_display_order_not_input_order(self):
        shuffled = (ObjectResult(12, "c", "1", ("INVALID_NAME",)), ObjectResult(2, "a", "1", ()),
                    ObjectResult(5, "b", "x", ("INVALID_SCALE",)))
        model, proxy = make(shuffled)
        self.assertEqual(model.object_at(model.first_error_row()).line, 5)  # sorted by line first
        proxy.sort(COLUMN_LINE, Qt.SortOrder.DescendingOrder)
        self.assertEqual(model.object_at(model.first_error_row()).line, 12)
        self.assertEqual(make(OBJECTS[:1])[0].first_error_row(), -1)  # no error at all
        self.assertEqual(make(())[0].first_error_row(), -1)  # empty

    def test_scale_sort_key_only_converts_plain_numbers(self):
        key = _scale_sort_key
        self.assertEqual(key("1e999"), math.inf)
        self.assertEqual(key("-inf"), -math.inf)
        self.assertEqual(key("+INF"), math.inf)
        self.assertEqual(key(" 5 "), 5.0)
        self.assertEqual(key("1."), 1.0)
        self.assertEqual(key(".5"), 0.5)
        self.assertEqual(key("2E3"), 2000.0)
        zero = key("-0")
        self.assertEqual(zero, 0.0)
        self.assertEqual(math.copysign(1, zero), -1.0)
        for unreadable in ("", "   ", "nan", "-nan", "1_0", "５", "１．５", "infinity", "0x10", "1e", "e5",
                           "--1", "1,5", "abc"):
            self.assertIsNone(key(unreadable), repr(unreadable))

    def test_sort_scale_puts_odd_values_in_a_sensible_order(self):
        objects = (ObjectResult(2, "a", "1e999", ()), ObjectResult(3, "b", "-inf", ()),
                   ObjectResult(4, "c", "1_0", ()), ObjectResult(5, "d", "-0", ()),
                   ObjectResult(6, "e", "", ("INVALID_SCALE",)), ObjectResult(7, "f", " 5 ", ()),
                   ObjectResult(8, "g", "５", ()), ObjectResult(9, "h", "nan", ()))
        _, proxy = make(objects)
        proxy.sort(COLUMN_SCALE, Qt.SortOrder.AscendingOrder)
        self.assertEqual(names(proxy), ["b", "d", "f", "a", "c", "e", "g", "h"])  # unreadable: line order
        proxy.sort(COLUMN_SCALE, Qt.SortOrder.DescendingOrder)
        self.assertEqual(names(proxy), ["a", "f", "d", "b", "c", "e", "g", "h"])

    def test_sort_with_filter_and_state_reset(self):
        model, proxy = make()
        proxy.set_status_filter(FILTER_ERROR)
        proxy.sort(COLUMN_NAME, Qt.SortOrder.AscendingOrder)
        self.assertEqual(names(proxy), ["bad name", "SM_Tree", "SM_한글_#"])
        self.assertEqual(model.sort_state(), (COLUMN_NAME, Qt.SortOrder.AscendingOrder))
        model.set_objects(OBJECTS)  # a new result always starts in line order
        self.assertEqual(model.sort_state(), (COLUMN_LINE, Qt.SortOrder.AscendingOrder))
        self.assertEqual(names(proxy), ["SM_Tree", "bad name", "SM_한글_#"])
        proxy.sort(99, Qt.SortOrder.AscendingOrder)  # invalid column: ignored
        proxy.sort(-1, Qt.SortOrder.AscendingOrder)
        self.assertEqual(model.sort_state()[0], COLUMN_LINE)

    def test_sort_role_values(self):
        model, _ = make()
        self.assertEqual(model.index(0, COLUMN_NAME).data(SORT_ROLE), "sm_car")
        self.assertEqual(model.index(0, COLUMN_SCALE).data(SORT_ROLE), 1.0)
        self.assertIsNone(model.index(4, COLUMN_SCALE).data(SORT_ROLE))  # "x"
        self.assertEqual(model.index(2, COLUMN_STATUS).data(SORT_ROLE), 1)

    def test_fifty_thousand_rows_are_fast(self):
        objects = [ObjectResult(i + 2, "SM_Obj_%d" % i, "%d.5" % (i % 9),
                                () if i % 5 else ("INVALID_SCALE",)) for i in range(50000)]
        started = time.monotonic()
        model, proxy = make(objects)
        self.assertEqual(proxy.rowCount(), 50000)
        self.assertLess(time.monotonic() - started, 3)
        for column in (COLUMN_NAME, COLUMN_STATUS, COLUMN_SCALE, COLUMN_LINE):
            started = time.monotonic()
            proxy.sort(column, Qt.SortOrder.DescendingOrder)
            self.assertLess(time.monotonic() - started, 3, "sort column %d" % column)
        started = time.monotonic()
        proxy.set_status_filter(FILTER_OK)
        self.assertEqual(proxy.rowCount(), 40000)
        proxy.set_status_filter(FILTER_ALL)
        self.assertLess(time.monotonic() - started, 3)


if __name__ == "__main__":
    unittest.main()
