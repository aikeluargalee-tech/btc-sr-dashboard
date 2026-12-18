#!/usr/bin/env python3
"""
BTC S/R Band Levels — Python CLI
Fetches from Navigator, GATE, Whale Flow Board and computes levels.
Outputs JSON or CSV for scripting/cron/CLI use.
"""

import argparse
import csv
import json
import sys
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Optional
from urllib.request import urlopen, Request
from urllib.error import URLError


ENDPOINTS = {
    "navigator": "https://aikeluargalee-tech.github.io/BTC-AI-Navigator/metrics.json",
    "gate": "https://aikeluargalee-tech.github.io/BTC-GATE-Protocol/pack.json",
    "whale": "https://aikeluargalee-tech.github.io/btc-whale-flow-board/data/board_state.json",
}

UA = "btc-sr-levels/1.0 (+https://github.com/aikeluargalee-tech/btc-sr-dashboard)"


def fetch_json(url: str) -> Optional[dict]:
    try:
        req = Request(url, headers={"User-Agent": UA})
        with urlopen(req, timeout=15) as resp:
            return json.load(resp)
    except (URLError, json.JSONDecodeError, TimeoutError) as e:
        print(f"Warning: Failed to fetch {url}: {e}", file=sys.stderr)
        return None


def fmt_price(p: Optional[float]) -> str:
    if p is None:
        return "—"
    return f"${p:,.0f}" if p >= 1000 else f"${p:,.2f}"


def fmt_dist(price: Optional[float], spot: Optional[float]) -> str:
    if price is None or spot is None or spot == 0:
        return "—"
    return f"{(price - spot) / spot * 100:+.2f}%"


def ts_to_date(ts: Optional[int]) -> str:
    if ts is None:
        return "—"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


@dataclass
class Level:
    timeframe: str
    source: str
    type: str  # resistance, support, floor, vah, poc, val, hvn, lvn, regime, range_high, range_low, close_pos
    label: str
    price: Optional[float]
    distance_pct: Optional[float]
    extra: str = ""


def compute_weekly_pivots(daily_highs: list, daily_lows: list) -> tuple[list, list]:
    """Compute weekly 7-bar fractals from daily pivot data."""
    if not daily_highs or not daily_lows:
        return [], []

    # Group by week (Monday UTC)
    weekly = {}
    for p in daily_highs + daily_lows:
        dt = datetime.fromtimestamp(p["ts"], tz=timezone.utc)
        # Monday = 0 in Python weekday
        days_to_monday = dt.weekday()
        week_monday = dt.replace(hour=0, minute=0, second=0, microsecond=0) - __import__("datetime").timedelta(days=days_to_monday)
        week_key = int(week_monday.timestamp())

        if week_key not in weekly:
            weekly[week_key] = {"high": -float("inf"), "low": float("inf"), "ts": week_key}
        weekly[week_key]["high"] = max(weekly[week_key]["high"], p["price"])
        weekly[week_key]["low"] = min(weekly[week_key]["low"], p["price"])

    weeks = sorted(weekly.values(), key=lambda x: x["ts"])
    if len(weeks) < 7:
        return [], []

    # 7-bar fractal (L=3, R=3)
    weekly_highs, weekly_lows = [], []
    for i in range(3, len(weeks) - 3):
        curr = weeks[i]
        is_high = all(weeks[j]["high"] < curr["high"] for j in range(i - 3, i + 4) if j != i)
        is_low = all(weeks[j]["low"] > curr["low"] for j in range(i - 3, i + 4) if j != i)
        if is_high:
            weekly_highs.append({"price": curr["high"], "ts": curr["ts"]})
        if is_low:
            weekly_lows.append({"price": curr["low"], "ts": curr["ts"]})

    return weekly_highs, weekly_lows


def build_levels(nav: dict, gate: dict, whale: dict) -> tuple[list[Level], Optional[float]]:
    levels = []
    spot = None

    # Determine spot price
    if gate and gate.get("live_price"):
        spot = gate["live_price"]
    elif nav and nav.get("structure", {}).get("h1", {}).get("close"):
        spot = nav["structure"]["h1"]["close"]
    elif whale and whale.get("spot_price"):
        spot = whale["spot_price"]

    # --- GATE Anchors (Decision Layer, 1D) ---
    if gate and gate.get("anchors"):
        a = gate["anchors"]
        band_status = gate.get("layer_a", {}).get("band_status")
        if a.get("resistance", {}).get("price"):
            levels.append(Level("1D", "GATE", "resistance", "Resistance (Observed)", a["resistance"]["price"],
                              (a["resistance"]["price"] - spot) / spot * 100 if spot else None,
                              f"band_status={band_status}"))
        support_obj = a.get("support")
        if support_obj and support_obj.get("price"):
            levels.append(Level("1D", "GATE", "support", "Support (Observed)", support_obj["price"],
                              (support_obj["price"] - spot) / spot * 100 if spot else None,
                              f"band_status={band_status}"))
        else:
            levels.append(Level("1D", "GATE", "support", "Support", None, None, "null (NONE_ABOVE_FLOOR)"))
        if a.get("invalidation", {}).get("price"):
            levels.append(Level("1D", "GATE", "floor", "Invalidation (Floor)", a["invalidation"]["price"],
                              (a["invalidation"]["price"] - spot) / spot * 100 if spot else None,
                              f"band_status={band_status}"))

    # --- 4H Structural ---
    if nav and nav.get("structure", {}).get("h4", {}).get("pivots"):
        p = nav["structure"]["h4"]["pivots"]
        for h in p.get("highs", [])[-5:]:
            levels.append(Level("4H", "Navigator", "resistance", f"4H High ({ts_to_date(h['ts'])})", h["price"],
                              (h["price"] - spot) / spot * 100 if spot else None))
        for l in p.get("lows", [])[-5:]:
            levels.append(Level("4H", "Navigator", "support", f"4H Low ({ts_to_date(l['ts'])})", l["price"],
                              (l["price"] - spot) / spot * 100 if spot else None))

        r20 = nav["structure"]["h4"].get("range_20")
        if r20:
            levels.append(Level("4H", "Navigator", "range_high", "20-bar Range High", r20["high"],
                              (r20["high"] - spot) / spot * 100 if spot else None))
            levels.append(Level("4H", "Navigator", "range_low", "20-bar Range Low", r20["low"],
                              (r20["low"] - spot) / spot * 100 if spot else None))
            levels.append(Level("4H", "Navigator", "close_pos", "Close Position %", None, None,
                              f"close={r20['close_pos_pct']:.1f}% live={r20['live_pos_pct']:.1f}%"))

    # --- 1D Structural (7-bar fractal, 120d) ---
    if nav and nav.get("structure", {}).get("swing_levels_7bar"):
        s = nav["structure"]["swing_levels_7bar"]
        if s.get("upper_level", {}).get("price"):
            levels.append(Level("1D", "Navigator", "resistance", "Resistance (7-bar, 120d)", s["upper_level"]["price"],
                              (s["upper_level"]["price"] - spot) / spot * 100 if spot else None,
                              f"date={ts_to_date(s['upper_level']['ts'])}"))
        if s.get("lower_level", {}).get("price"):
            levels.append(Level("1D", "Navigator", "support", "Support (7-bar, 120d)", s["lower_level"]["price"],
                              (s["lower_level"]["price"] - spot) / spot * 100 if spot else None,
                              f"date={ts_to_date(s['lower_level']['ts'])}"))
        else:
            levels.append(Level("1D", "Navigator", "support", "Support (7-bar, 120d)", None, None, "null (NONE_ABOVE_FLOOR)"))
        if s.get("structural_floor", {}).get("price"):
            levels.append(Level("1D", "Navigator", "floor", "Structural Floor", s["structural_floor"]["price"],
                              (s["structural_floor"]["price"] - spot) / spot * 100 if spot else None,
                              f"date={ts_to_date(s['structural_floor']['ts'])}"))

    # --- 1D Swing Pivots ---
    if nav and nav.get("structure", {}).get("d1", {}).get("pivots"):
        p = nav["structure"]["d1"]["pivots"]
        for h in p.get("highs", [])[-8:]:
            levels.append(Level("1D", "Navigator", "resistance", f"1D Swing High ({ts_to_date(h['ts'])})", h["price"],
                              (h["price"] - spot) / spot * 100 if spot else None))
        for l in p.get("lows", [])[-8:]:
            levels.append(Level("1D", "Navigator", "support", f"1D Swing Low ({ts_to_date(l['ts'])})", l["price"],
                              (l["price"] - spot) / spot * 100 if spot else None))

        # Compute weekly from daily pivots
        weekly_highs, weekly_lows = compute_weekly_pivots(p.get("highs", []), p.get("lows", []))
        for h in weekly_highs[-6:]:
            levels.append(Level("1W", "Navigator (computed)", "resistance", f"Weekly Fractal High ({ts_to_date(h['ts'])})", h["price"],
                              (h["price"] - spot) / spot * 100 if spot else None))
        for l in weekly_lows[-6:]:
            levels.append(Level("1W", "Navigator (computed)", "support", f"Weekly Fractal Low ({ts_to_date(l['ts'])})", l["price"],
                              (l["price"] - spot) / spot * 100 if spot else None))

        if weekly_highs and weekly_lows:
            recent_high = max(h["price"] for h in weekly_highs[-4:])
            recent_low = min(l["price"] for l in weekly_lows[-4:])
            levels.append(Level("1W", "Navigator (computed)", "range_high", "4-Week Range High", recent_high,
                              (recent_high - spot) / spot * 100 if spot else None))
            levels.append(Level("1W", "Navigator (computed)", "range_low", "4-Week Range Low", recent_low,
                              (recent_low - spot) / spot * 100 if spot else None))

    # --- Volume Profile (Navigator, 30d 1h) ---
    if nav and nav.get("structure", {}).get("volume_profile"):
        vp = nav["structure"]["volume_profile"]
        for label, key, ltype in [("VAH", "vah", "vah"), ("POC", "poc", "poc"), ("VAL", "val", "val")]:
            if vp.get(key):
                levels.append(Level("VP", "Navigator", ltype, f"Volume Profile {label}", vp[key],
                                  (vp[key] - spot) / spot * 100 if spot else None,
                                  "30d, 1h bars, 70% VA"))
        for hvn in vp.get("hvns", []):
            levels.append(Level("VP", "Navigator", "hvn", f"HVN", hvn,
                              (hvn - spot) / spot * 100 if spot else None))
        for lvn in vp.get("lvns", []):
            levels.append(Level("VP", "Navigator", "lvn", f"LVN", lvn,
                              (lvn - spot) / spot * 100 if spot else None))

    # --- Whale Flow Board VP ---
    if whale and whale.get("volume_profile_30d"):
        vp = whale["volume_profile_30d"]
        for label, key, ltype in [("VAH", "vah", "vah"), ("POC", "poc", "poc"), ("VAL", "val", "val")]:
            if vp.get(key):
                levels.append(Level("VP", "WhaleFlowBoard", ltype, f"Whale VP {label}", vp[key],
                                  (vp[key] - spot) / spot * 100 if spot else None))
        if whale.get("regime"):
            levels.append(Level("VP", "WhaleFlowBoard", "regime", "Regime", None, None, whale["regime"]))

    return levels, spot


def output_json(levels: list[Level], spot: Optional[float], meta: dict):
    print(json.dumps({
        "spot": spot,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "meta": meta,
        "levels": [asdict(l) for l in levels]
    }, indent=2))


def output_csv(levels: list[Level], spot: Optional[float]):
    writer = csv.writer(sys.stdout)
    writer.writerow(["timeframe", "source", "type", "label", "price", "distance_pct", "extra"])
    for l in levels:
        writer.writerow([
            l.timeframe, l.source, l.type, l.label,
            l.price if l.price is not None else "",
            f"{l.distance_pct:.2f}" if l.distance_pct is not None else "",
            l.extra
        ])


def output_table(levels: list[Level], spot: Optional[float]):
    # Group by timeframe
    from collections import defaultdict
    grouped = defaultdict(list)
    for l in levels:
        grouped[l.timeframe].append(l)

    tf_order = ["DECISION", "4H", "1D", "1W", "VP"]
    for tf in tf_order:
        if tf not in grouped:
            continue
        print(f"\n=== {tf} ===")
        for l in grouped[tf]:
            price_str = fmt_price(l.price)
            dist_str = fmt_dist(l.price, spot)
            extra_str = f"  ({l.extra})" if l.extra else ""
            print(f"  {l.type:12s} {l.label:35s} {price_str:>12s}  {dist_str:>8s}{extra_str}")

    if spot:
        print(f"\nSpot: {fmt_price(spot)}")


def main():
    parser = argparse.ArgumentParser(description="BTC S/R Band Levels — Python CLI")
    parser.add_argument("--format", choices=["json", "csv", "table"], default="table",
                        help="Output format (default: table)")
    parser.add_argument("--timeframe", choices=["ALL", "DECISION", "4H", "1D", "1W", "VP"],
                        default="ALL", help="Filter by timeframe")
    parser.add_argument("--type", choices=["ALL", "resistance", "support", "floor", "vah", "poc", "val", "hvn", "lvn", "regime", "range_high", "range_low", "close_pos"],
                        default="ALL", help="Filter by level type")
    parser.add_argument("--source", choices=["ALL", "GATE", "Navigator", "Navigator (computed)", "WhaleFlowBoard"],
                        default="ALL", help="Filter by source")
    args = parser.parse_args()

    # Fetch data
    nav = fetch_json(ENDPOINTS["navigator"])
    gate = fetch_json(ENDPOINTS["gate"])
    whale = fetch_json(ENDPOINTS["whale"])

    if not any([nav, gate, whale]):
        print("Error: All data sources failed", file=sys.stderr)
        sys.exit(1)

    levels, spot = build_levels(nav, gate, whale)

    # Apply filters
    if args.timeframe != "ALL":
        levels = [l for l in levels if l.timeframe == args.timeframe]
    if args.type != "ALL":
        levels = [l for l in levels if l.type == args.type]
    if args.source != "ALL":
        levels = [l for l in levels if l.source == args.source]

    meta = {
        "navigator_pack": nav.get("pack_no") if nav else None,
        "navigator_built": nav.get("built") if nav else None,
        "gate_report": gate.get("report_number") if gate else None,
        "gate_evaluated": gate.get("evaluated_utc") if gate else None,
    }

    if args.format == "json":
        output_json(levels, spot, meta)
    elif args.format == "csv":
        output_csv(levels, spot)
    else:
        output_table(levels, spot)


if __name__ == "__main__":
    main()