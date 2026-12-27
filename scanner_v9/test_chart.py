"""Check the offline export, timestamp mapping and user-provided text."""

import json
import unittest

from chart import chart_data, render
from scan import NY, KIGALI
from test_ict2022 import ALL, UP, DOWN, change, run
from test_order_blocks import delayed_return


def make(candles, mode="report"):
    return chart_data(candles, run(candles, ob_mode=mode), 1, NY, KIGALI)


class ChartExport(unittest.TestCase):
    def test_price_and_clocks(self):
        a, b = make(ALL)
        self.assertEqual(a["bars"][a["pos"]["first"]]["p"][0], "20024")
        self.assertEqual(b["bars"][b["pos"]["first"]]["p"][0], "20031")
        self.assertEqual(a["bars"][-1]["end"], ["09:35", "15:35"])
        self.assertEqual(b["bars"][-1]["end"], ["09:35", "16:35"])

    def test_chart_stops_at_decision_and_never_reveals_future_prices(self):
        candles = delayed_return()
        a, = make(candles)
        b, = make(candles, "retest")
        self.assertEqual(a["bars"], b["bars"][:-1])
        self.assertIsNone(a["pos"]["obTouch"])
        self.assertEqual(b["pos"]["gapTouch"] + 1, b["pos"]["obTouch"])
        self.assertEqual(b["pos"]["obTouch"], b["pos"]["end"])

    def test_chart_without_a_block(self):
        row, = make(change(change(UP, 60, close=20010), 59, close=20012))
        self.assertIsNone(row["pos"]["first"])
        self.assertIsNone(row["pos"]["obTouch"])

    def test_empty_and_unusual_symbol(self):
        symbol = "A&B </script> <test>"
        doc = render(DOWN, [], 1, NY, KIGALI, symbol, "report", False)
        self.assertNotIn(symbol, doc)
        raw = doc.split('type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(raw)["symbol"], symbol)
        self.assertEqual(json.loads(raw)["cases"], [])


if __name__ == "__main__":
    unittest.main()
