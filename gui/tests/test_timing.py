"""Tests for gui.timing (pure functions, fake clocks)."""
import unittest

from gui import timing


class FakeClock:
    def __init__(self, *values):
        self.values = list(values)

    def __call__(self):
        return self.values.pop(0)


class TimingTest(unittest.TestCase):
    def test_stopwatch_uses_the_injected_clock(self):
        watch = timing.Stopwatch(FakeClock(10.0, 11.25))
        self.assertIsNone(watch.elapsed)  # not started
        watch.start()
        self.assertIsNone(watch.elapsed)  # not stopped
        self.assertEqual(watch.stop(), 1.25)
        self.assertEqual(watch.stop(), 1.25)  # a second stop does not move the end
        self.assertEqual(watch.elapsed, 1.25)

    def test_stopwatch_stop_without_start(self):
        self.assertIsNone(timing.Stopwatch(FakeClock()).stop())

    def test_elapsed_is_never_negative(self):
        self.assertEqual(timing.elapsed_seconds(5.0, 3.0), 0.0)
        self.assertAlmostEqual(timing.elapsed_seconds(1.0, 2.02), 1.02)

    def test_format(self):
        self.assertEqual(timing.format_seconds(1.02), "1.02초")
        self.assertEqual(timing.format_seconds(0), "0.00초")
        self.assertEqual(timing.format_seconds(0.004), "0.00초")
        self.assertEqual(timing.format_seconds(-1), "0.00초")
        self.assertEqual(timing.format_seconds(65.34), "1분 5.3초")

    def test_status_texts(self):
        self.assertEqual(timing.status_text(True, 1.02), "검사 완료 · 1.02초")
        self.assertEqual(timing.status_text(False, 0.5), "검사 중단 · 0.50초")
        self.assertEqual(timing.status_text(True, None), "검사 완료")
        self.assertEqual(timing.engine_text(0.951), "엔진 0.95초")
        self.assertEqual(timing.engine_text(None), "")

    def test_tooltip_names_both_intervals(self):
        text = timing.tooltip_text(1.02, 0.95)
        self.assertIn("전체 1.02초", text)
        self.assertIn("엔진 0.95초", text)
        self.assertEqual(timing.tooltip_text(None, None), "")


if __name__ == "__main__":
    unittest.main()
