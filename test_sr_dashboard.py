"""Unit tests and JS parity checks for btc-sr-dashboard (stdlib only; Node optional)."""
import json
import re
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fetch_levels as fl

ROOT = Path(__file__).resolve().parent


def sample_nav():
    return {
        "pack_no": 83,
        "built": "2026-12-19 18:21:29 UTC / 2026-12-20 02:21:29 SGT",
        "built_ts": 1797704489,
        "structure": {
            "h1": {"close": 46500.0},
            "h4": {
                "range_20": {"low": 42507.0, "high": 47478.0, "close_pos_pct": 95.4, "live_pos_pct": 84.6},
                "pivots": {
                    "highs": [{"ts": 1797523200, "price": 46493.32}],
                    "lows": [{"ts": 1797436800, "price": 42507.0}],
                },
            },
            "d1": {
                "pivots": {
                    "highs": [{"ts": 1797120000, "date": "2026-12-13", "price": 48745.12}],
                    "lows": [{"ts": 1796428800, "date": "2026-12-05", "price": 40832.87}],
                },
                "swing_levels_7bar": {
                    "upper_level": {"ts": 1796774400, "date": "2026-12-09", "price": 51100.24},
                    "lower_level": None,
                    "lower_level_status": "NONE_ABOVE_FLOOR",
                    "structural_floor": {"ts": 1796428800, "date": "2026-12-05", "price": 40832.87},
                },
            },
            "volume_profile": {
                "days": 30,
                "va_pct": 0.7,
                "poc": 47550.0,
                "vah": 56100.0,
                "val": 41100.0,
                "hvns": [44950.0],
                "lvns": [49250.0],
                "bins": [{"p": 40850.0 + i * 200.0, "v": 100.0 + (i % 7) * 50.0} for i in range(100)],
            },
        },
        "derivs": {
            "liquidations_estimated_cmc": {
                "scope": "all_crypto",
                "total_24h_usd": 301273281.51,
                "longs_24h_usd": 66739085.86,
                "shorts_24h_usd": 234534195.65,
                "change_24h_pct": -30.05,
                "shorts_cluster_24h": 48665.5,
                "longs_cluster_24h": 44445.5,
                "magnet_7d": 56836.05,
                "above_share_pct": 48.03,
            }
        },
    }


def sample_gate():
    return {
        "report_number": 26,
        "evaluated_utc": "2026-12-20T04:58:33Z",
        "live_price": 46395.4,
        "anchors": {
            "resistance": {"date": "2026-12-09", "price": 51100.1, "tag": "OBSERVED"},
            "support": {"date": "2026-12-16", "price": 42511.6, "tag": "OBSERVED"},
            "invalidation": {"date": "2026-12-05", "price": 40787.1, "tag": "OBSERVED"},
        },
        "layer_a": {"band_status": "MID_RANGE"},
    }


def sample_whale():
    return {
        "meta": {
            "pack_number": 27,
            "generated_utc": "2026-12-20 04:46 UTC",
            "last_closed_bar_utc": "2026-12-20 03:59 UTC",
        },
        "summary": {
            "price": 46503.28,
            "regime": "MARKDOWN / CASCADE",
            "posture": "DEFENSIVE USDT — AVOID EARLY DIP-BUYING",
        },
        "structure": {
            "vp_30d": {"vah": 58462.47, "poc": 47369.69, "val": 41823.3},
            "vp_90d": {"vah": 87007.65, "poc": 83903.46, "val": 58293.92},
            "avwap_from_90d_high": 63552.03,
            "avwap_from_90d_low": 46111.17,
        },
    }


def synthetic_weekly_pivots():
    base = datetime(2026, 9, 7, 0, 0, tzinfo=timezone.utc)  # Monday
    high_prices = [100, 105, 110, 130, 112, 108, 104, 102, 106]
    low_prices = [90, 92, 95, 80, 94, 96, 98, 99, 97]
    highs = [{"ts": int((base + timedelta(days=i * 7 + 2)).timestamp()), "price": p} for i, p in enumerate(high_prices)]
    lows = [{"ts": int((base + timedelta(days=i * 7 + 4)).timestamp()), "price": p} for i, p in enumerate(low_prices)]
    return highs, lows


class TestDashboardCLI(unittest.TestCase):
    def test_live_schema_paths_and_decision_timeframe(self):
        levels, spot = fl.build_levels(sample_nav(), sample_gate(), sample_whale())
        self.assertEqual(spot, 46395.4)
        tfs = {lv.timeframe for lv in levels}
        self.assertEqual(tfs, {"DECISION", "4H", "1D", "VP", "LIQ"})

        decision = [lv for lv in levels if lv.timeframe == "DECISION"]
        self.assertEqual(len(decision), 3)
        self.assertIn("date=2026-12-09", decision[0].extra)

        d1_struct = [lv for lv in levels if lv.timeframe == "1D" and "7-bar" in lv.label]
        self.assertEqual(len(d1_struct), 2)
        self.assertIn("NONE_ABOVE_FLOOR", d1_struct[1].extra)

        whale_rows = [lv for lv in levels if lv.source == "WhaleFlowBoard"]
        self.assertEqual(len(whale_rows), 4)
        regime_row = [lv for lv in whale_rows if lv.type == "regime"][0]
        self.assertIn("MARKDOWN / CASCADE", regime_row.extra)

    def test_timestamp_parsing_and_meta_utc_sgt(self):
        self.assertEqual(fl.parse_utc_timestamp("2026-12-20 04:46 UTC"), 1797741960)
        self.assertEqual(
            fl.parse_utc_timestamp("2026-12-19 18:21:29 UTC / 2026-12-20 02:21:29 SGT"),
            1797704489,
        )
        self.assertEqual(fl.parse_utc_timestamp("2026-12-20T04:58:33Z"), 1797742713)
        meta = fl.build_meta(sample_nav(), sample_gate(), sample_whale())
        self.assertIn("UTC /", meta["navigator_built"])
        self.assertIn("SGT", meta["navigator_built"])
        self.assertIn("2026-12-20 12:46 SGT", meta["whale_generated"])

    def test_legacy_fallback_and_zero_spot(self):
        legacy_whale = {
            "volume_profile_30d": {"vah": 50000, "poc": 45000, "val": 40000},
            "regime": "ACCUMULATION",
            "spot_price": 46000,
        }
        levels, spot = fl.build_levels(None, None, legacy_whale)
        self.assertEqual(spot, 46000)
        self.assertEqual(len(levels), 4)
        self.assertIsNone(fl.calc_dist(50000, 0))
        self.assertEqual(fl.fmt_dist(50000, 0), "—")

    def test_weekly_pivots_monday_utc(self):
        highs, lows = synthetic_weekly_pivots()
        wh, wl = fl.compute_weekly_pivots(highs, lows)
        self.assertEqual(len(wh), 1)
        self.assertEqual(wh[0]["price"], 130)
        self.assertEqual(len(wl), 1)
        self.assertEqual(wl[0]["price"], 80)
        dt = datetime.fromtimestamp(wh[0]["ts"], tz=timezone.utc)
        self.assertEqual(dt.weekday(), 0)  # Monday UTC

    @unittest.skipUnless(shutil.which("node"), "Node.js required for JS syntax & parity tests")
    def test_index_html_js_syntax_and_parity(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        m = re.search(r"<script>([\s\S]*)</script>", html)
        self.assertIsNotNone(m)
        js = m.group(1)
        # Strip auto-running bootstrap calls for isolated evaluation.
        js_lib = js.replace("setInterval(loadAll, REFRESH_INTERVAL_MS);", "").replace("loadAll();", "")

        # Verify clean JS syntax.
        syntax = subprocess.run(["node", "--check"], input=js, text=True, capture_output=True)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        highs, lows = synthetic_weekly_pivots()
        py_wh, py_wl = fl.compute_weekly_pivots(highs, lows)
        nav = sample_nav()
        whale = sample_whale()
        harness = f"""
const document = {{ getElementById: () => ({{ textContent: '', innerHTML: '', className: '' }}) }};
const window = {{}};
{js_lib}
const res = {{
  weekly: computeWeeklyPivots({json.dumps(highs)}, {json.dumps(lows)}),
  whaleTs: getWhaleTs({json.dumps(whale)}),
  navTs: getNavTs({json.dumps(nav)}),
  swing7Price: getSwing7Bar({json.dumps(nav)}).upper_level.price,
  whaleRegime: getWhaleRegime({json.dumps(whale)}),
  whaleVP30Poc: getWhaleVP30({json.dumps(whale)}).poc,
  vpHtml: vpChart({json.dumps(nav['structure']['volume_profile'])}, 46395.4),
  regimeHtml: regimeBadge('MARKDOWN / CASCADE'),
  escaped: esc('<script>alert(1)</script>'),
  utc: fmtUtcDateTime(1797741960000),
  sgt: fmtSgtDateTime(1797741960000),
}};
console.log(JSON.stringify(res));
"""
        proc = subprocess.run(["node", "-"], input=harness, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["weekly"]["highs"], py_wh)
        self.assertEqual(out["weekly"]["lows"], py_wl)
        self.assertEqual(out["whaleTs"], 1797741960000)
        self.assertEqual(out["navTs"], 1797704489000)
        self.assertEqual(out["swing7Price"], 51100.24)
        self.assertEqual(out["whaleRegime"], "MARKDOWN / CASCADE")
        self.assertEqual(out["whaleVP30Poc"], 47369.69)
        self.assertIn("regime-cascade", out["regimeHtml"])
        self.assertNotIn("<script>", out["escaped"])
        self.assertIn("2026-12-20 04:46 UTC", out["utc"])
        self.assertIn("2026-12-20 12:46 SGT", out["sgt"])
        # Verify histogram bar heights never exceed 100%.
        heights = [float(x) for x in re.findall(r"height:([\d.]+)%", out["vpHtml"])]
        self.assertTrue(heights and max(heights) <= 100.0, f"Bar height overflow: {max(heights)}")
        self.assertIn("vp-bin val poc", out["vpHtml"])


if __name__ == "__main__":
    unittest.main()
