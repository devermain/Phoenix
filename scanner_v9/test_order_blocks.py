"""Order block examples, negative controls and chronological regression tests."""

import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from order_blocks import BlockReview, find_block
from test_ict2022 import ALL, UP, DOWN, MINUTE, change, run


def delayed_return():
    # A high of 20029 reaches the gap but cannot touch the block open at 20031.
    short = change(DOWN, -1, high=20029)
    return short + [replace(DOWN[-1], opened=DOWN[-1].opened + MINUTE)]


class OrderBlocks(unittest.TestCase):
    def test_uses_open_of_whole_run(self):
        row, = run(UP)
        self.assertEqual(row["ob_candles"], 5)
        self.assertEqual(row["ob_open"], 20024)
        self.assertNotEqual(row["ob_open"], UP[60].open)
        self.assertEqual((row["ob_low"], row["ob_high"]), (20000, 20024))
        self.assertEqual(row["ob_start_ny"][11:16], "09:26")
        self.assertEqual(row["ob_last_open_ny"][11:16], "09:30")
        self.assertEqual(row["ob_confirmed_close_ny"], row["ready_ny"])
        self.assertFalse(row["ob_open_in_fvg"])
        self.assertEqual(row["ob_status"], "retested")

    def test_short_confluence_and_zone_are_separate(self):
        row, = run(ALL, ob_mode="confluence")
        self.assertEqual((row["direction"], row["ob_open"], row["ob_low"], row["ob_high"]),
                         ("bearish", 20031, 20031, 20055))
        self.assertTrue(row["ob_open_in_fvg"])
        self.assertEqual(row["ob_candles"], 5)
        self.assertFalse(run(ALL, ob_mode="confluence", aligned_only=True))
        self.assertEqual(len(run(ALL, ob_mode="retest")), 2)

    def test_doji_stops_the_run(self):
        bars = change(UP, 59, close=20012)
        block = find_block(bars, 60, 62, True)
        self.assertEqual((block.first, block.last, block.opening), (60, 60, 20009))

    def test_run_can_end_immediately_before_reversal(self):
        bars = change(UP, 60, close=20010)
        block = find_block(bars, 60, 62, True)
        self.assertEqual((block.first, block.last, block.opening), (56, 59, 20024))
        self.assertIsNone(find_block(change(bars, 59, close=20012), 60, 62, True))

    def test_no_guess_when_run_was_cut_off(self):
        self.assertIsNone(find_block(UP[56:], 4, 6, True))
        self.assertIsNone(find_block(UP, 62, 62, True))

    def test_confirmation_requires_a_strict_close(self):
        # Test the order block rule in isolation. The open equals the shift close.
        bars = change(UP, 56, open=20030, high=20030)
        review = BlockReview.at_confirmation(bars[:64], 60, 62, True,
                                             (63, Decimal(20010), Decimal(20020)), lambda _: None)
        self.assertEqual(review.status, "unconfirmed")
        self.assertIsNotNone(review.rejected_by("retest"))
        self.assertIsNone(review.rejected_by("report"))

    def test_missing_block_preserves_default_fvg_candidate(self):
        bars = change(change(UP, 60, close=20010), 59, close=20012)
        row, = run(bars)
        self.assertEqual(row["ob_status"], "unavailable")
        self.assertIsNone(row["ob_open"])
        self.assertIsNone(row["ob_confirmed_close_ny"])
        self.assertFalse(run(bars, ob_mode="retest"))

    def test_delayed_touch_does_not_backdate_the_decision(self):
        bars = delayed_return()
        early, = run(bars)
        self.assertEqual(early["ob_status"], "untouched")
        self.assertIsNone(early["ob_retest_close_ny"])
        self.assertEqual(early["candidate_close_ny"], early["retest_close_ny"])
        self.assertFalse(run(bars[:-1], ob_mode="retest"))
        later, = run(bars, ob_mode="retest")
        self.assertEqual(later["retest_close_ny"][11:16], "09:35")
        self.assertEqual(later["ob_retest_close_ny"][11:16], "09:36")
        self.assertEqual(later["candidate_close_ny"], later["ob_retest_close_ny"])
        self.assertEqual(later["candidate_close_kigali"][11:16], "16:36")
        self.assertFalse(run(bars, cutoff=bars[-1].opened + MINUTE - timedelta(seconds=1),
                             ob_mode="retest"))

    def test_ob_can_return_before_the_fvg(self):
        bars = change(UP, -1, low=20023)
        bars.append(replace(UP[-1], opened=UP[-1].opened + MINUTE))
        row, = run(bars, ob_mode="retest")
        self.assertEqual(row["ob_retest_close_ny"][11:16], "09:35")
        self.assertEqual(row["retest_close_ny"][11:16], "09:36")
        self.assertEqual(row["candidate_close_ny"], row["retest_close_ny"])

    def test_opening_touch_inclusive_and_gap_edge_inclusive(self):
        bars = change(DOWN, -1, high=20031)
        self.assertTrue(run(bars, ob_mode="confluence"))
        bars = change(bars, -2, high=20031)
        self.assertTrue(run(bars, ob_mode="confluence"))
        self.assertFalse(run(change(DOWN, -1, high="20030.99"), ob_mode="retest"))

    def test_invalidation_before_touch_no_later_revival(self):
        # Reversal wick low is 20000. The prior run's low is 20008.
        bars = change(UP, 60, close=20010)
        review = BlockReview.at_confirmation(bars[:64], 60, 62, True,
                                             (63, 20010, 20020), lambda _: None)
        review.observe(64, change(bars, -1, low=20001, close=20002)[-1], lambda _: None)
        self.assertEqual(review.status, "invalidated")
        review.observe(65, UP[-1], lambda _: None)
        self.assertIsNone(review.touched)

    def test_expiry_and_data_gaps_after_the_first_return(self):
        bars = delayed_return()
        waiting, touch = bars[-2:]
        delayed = bars[:-2] + [replace(waiting, opened=waiting.opened + i * MINUTE)
                              for i in range(10)]
        delayed.append(replace(touch, opened=waiting.opened + 10 * MINUTE))
        self.assertFalse(run(delayed, ob_mode="retest"))
        self.assertFalse(run(bars[:-1] + [replace(touch, opened=touch.opened + MINUTE)],
                             ob_mode="retest"))

    def test_no_early_decision_and_no_future_edits(self):
        for mode in ("report", "retest", "confluence"):
            bars = delayed_return()
            rows = run(bars, ob_mode=mode)
            for n in range(1, len(bars) + 1):
                prefix = run(bars[:n], ob_mode=mode)
                self.assertEqual(prefix, run(bars, cutoff=bars[n - 1].opened + MINUTE,
                                             ob_mode=mode))
                self.assertEqual(prefix, rows[:len(prefix)])
            self.assertEqual(len(rows), 1)

    def test_bad_policy_fails_loudly(self):
        with self.assertRaises(ValueError):
            run(ALL, ob_mode="typo")


if __name__ == "__main__":
    unittest.main()
