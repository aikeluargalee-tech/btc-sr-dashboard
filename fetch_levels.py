#!/usr/bin/env python3
"""
BTC S/R Band Levels — Python CLI (stdlib only)
Fetches from BTC-AI-Navigator, BTC GATE Protocol, and Whale Flow Board.
Outputs table, JSON, or CSV for scripting/cron/terminal use.
"""

import argparse
import csv
import json
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.error import URLError
from urllib.request import Request, urlopen


ENDPOINTS = {
    "navigator": "https://aikeluargalee-tech.github.io/BTC-AI-Navigator/metrics.json",
    "gate": "https://aikeluargalee-tech.github.io/BTC-GATE-Protocol/pack.json",
    "whale": "https://aikeluargalee-tech.github.io/btc-whale-flow-board/data/board_state.json",
}

UA = "btc-sr-levels/2.0 (+https://github.com/aikeluargalee-tech/btc-sr-dashboard)"
SGT = timezone(timedelta(hours=8))


def fetch_json(url: str) -> Optional[dict]:
    try:
        req = Request(url, headers={"User-Agent": UA})
        with urlopen(req, timeout=15) as resp:
            if getattr(resp, "status", 200) >= 400:
                print(f"Warning: HTTP {resp.status} for {url}", file=sys.stderr)
                return None
            return json.load(resp)
    except (URLError, json.JSONDecodeError, TimeoutError, OSError, ValueError) as e:
        print(f"Warning: Failed to fetch {url}: {e}", file=sys.stderr)
        return None


def parse_utc_timestamp(value) -> Optional[int]:
    """Parse ISO strings, 'YYYY-MM-DD HH:MM(:SS) UTC' strings, or Unix seconds to Unix seconds."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value / 1000) if value > 1e12 else int(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    # Handle "2026-12-19 18:21:29 UTC / 2026-12-20 02:21:29 SGT"
    if " / " in text:
        text = text.split(" / ", 1)[0].strip()
    if text.endswith(" UTC"):
        text = text[:-4].strip() + "+00:00"
    elif text.endswith("Z"):
        text = text[:-1] + "+00:00"
    if " " in text and "T" not in text:
        text = text.replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def fmt_price(p: Optional[float]) -> str:
    if p is None:
        return "—"
    return f"${p:,.0f}" if abs(p) >= 1000 else f"${p:,.2f}"


def calc_dist(price: Optional[float], spot: Optional[float]) -> Optional[float]:
    if price is None or spot is None or spot <= 0:
        return None
    return (price - spot) / spot * 100


def fmt_dist(price: Optional[float], spot: Optional[float]) -> str:
    d = calc_dist(price, spot)
    return "—" if d is None else f"{d:+.2f}%"


def ts_to_date(ts: Optional[int]) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def fmt_both_times(ts: Optional[int]) -> str:
    if not ts:
        return "—"
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    return f"{dt.strftime('%Y-%m-%d %H:%M UTC')} / {dt.astimezone(SGT).strftime('%Y-%m-%d %H:%M SGT')}"


def get_swing_7bar(nav: Optional[dict]) -> Optional[dict]:
    """Read live path navigator.structure.d1.swing_levels_7bar (fallback to legacy path)."""
    if not nav:
        return None
    s = nav.get("structure") or {}
    return (s.get("d1") or {}).get("swing_levels_7bar") or s.get("swing_levels_7bar")


def get_whale_vp30(whale: Optional[dict]) -> Optional[dict]:
    """Read live path whale.structure.vp_30d (fallback to legacy volume_profile_30d)."""
    if not whale:
        return None
    return (whale.get("structure") or {}).get("vp_30d") or whale.get("volume_profile_30d")


def get_whale_regime(whale: Optional[dict]) -> Optional[str]:
    if not whale:
        return None
    return (whale.get("summary") or {}).get("regime") or whale.get("regime")


def get_whale_price(whale: Optional[dict]) -> Optional[float]:
    if not whale:
        return None
    return (whale.get("summary") or {}).get("price") or whale.get("spot_price")


def get_whale_ts(whale: Optional[dict]) -> Optional[int]:
    if not whale:
        return None
    meta = whale.get("meta") or {}
    return parse_utc_timestamp(
        meta.get("generated_utc") or meta.get("last_closed_bar_utc") or whale.get("last_updated")
    )


def get_nav_ts(nav: Optional[dict]) -> Optional[int]:
    if not nav:
        return None
    return parse_utc_timestamp(nav.get("built_ts") or nav.get("built"))


def get_gate_ts(gate: Optional[dict]) -> Optional[int]:
    if not gate:
        return None
    return parse_utc_timestamp(gate.get("evaluated_utc"))


@dataclass
class Level:
    timeframe: str
    source: str
    type: str
    label: str
    price: Optional[float]
    distance_pct: Optional[float]
    extra: str = ""


def compute_weekly_pivots(daily_highs: list, daily_lows: list) -> tuple[list, list]:
    """Compute weekly 7-bar fractals (L=3, R=3) from daily pivot highs/lows, Monday UTC aligned.

    Note: groups daily *pivot* points (not full daily OHLC candles), so weeks without a daily
    pivot are omitted. Requires at least 7 distinct pivot weeks.
    """
    if not daily_highs or not daily_lows:
        return [], []

    weekly = {}
    for p in daily_highs + daily_lows:
        ts = p.get("ts")
        price = p.get("price")
        if ts is None or price is None:
            continue
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        week_monday = dt.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=dt.weekday())
        week_key = int(week_monday.timestamp())

        if week_key not in weekly:
            weekly[week_key] = {"high": -float("inf"), "low": float("inf"), "ts": week_key}
        weekly[week_key]["high"] = max(weekly[week_key]["high"], price)
        weekly[week_key]["low"] = min(weekly[week_key]["low"], price)

    weeks = sorted(weekly.values(), key=lambda x: x["ts"])
    if len(weeks) < 7:
        return [], []

    weekly_highs, weekly_lows = [], []
    for i in range(3, len(weeks) - 3):
        curr = weeks[i]
        if all(weeks[j]["high"] < curr["high"] for j in range(i - 3, i + 4) if j != i):
            weekly_highs.append({"price": curr["high"], "ts": curr["ts"]})
        if all(weeks[j]["low"] > curr["low"] for j in range(i - 3, i + 4) if j != i):
            weekly_lows.append({"price": curr["low"], "ts": curr["ts"]})

    return weekly_highs, weekly_lows


def build_levels(
    nav: Optional[dict], gate: Optional[dict], whale: Optional[dict]
) -> tuple[list[Level], Optional[float]]:
    levels: list[Level] = []
    spot: Optional[float] = None

    if gate and gate.get("live_price"):
        spot = gate["live_price"]
    elif nav and (nav.get("structure") or {}).get("h1", {}).get("close"):
        spot = nav["structure"]["h1"]["close"]
    elif get_whale_price(whale):
        spot = get_whale_price(whale)

    # --- GATE Anchors (Decision Layer) ---
    if gate and gate.get("anchors"):
        a = gate["anchors"]
        band_status = (gate.get("layer_a") or {}).get("band_status") or "UNKNOWN"
        res = a.get("resistance") or {}
        if res.get("price"):
            extra = f"date={res['date']} band_status={band_status}" if res.get("date") else f"band_status={band_status}"
            levels.append(Level("DECISION", "GATE", "resistance", "Resistance (Observed)",
                                res["price"], calc_dist(res["price"], spot), extra))
        sup = a.get("support") or {}
        if sup.get("price"):
            extra = f"date={sup['date']} band_status={band_status}" if sup.get("date") else f"band_status={band_status}"
            levels.append(Level("DECISION", "GATE", "support", "Support (Observed)",
                                sup["price"], calc_dist(sup["price"], spot), extra))
        else:
            levels.append(Level("DECISION", "GATE", "support", "Support", None, None, "null (NONE_ABOVE_FLOOR)"))
        inv = a.get("invalidation") or {}
        if inv.get("price"):
            extra = f"date={inv['date']} band_status={band_status}" if inv.get("date") else f"band_status={band_status}"
            levels.append(Level("DECISION", "GATE", "floor", "Invalidation (Floor)",
                                inv["price"], calc_dist(inv["price"], spot), extra))

    # --- 4H Structural ---
    h4 = ((nav or {}).get("structure") or {}).get("h4") or {}
    if h4.get("pivots"):
        p = h4["pivots"]
        for h in (p.get("highs") or [])[-5:]:
            levels.append(Level("4H", "Navigator", "resistance", f"4H High ({ts_to_date(h.get('ts'))})",
                                h["price"], calc_dist(h["price"], spot)))
        for lo in (p.get("lows") or [])[-5:]:
            levels.append(Level("4H", "Navigator", "support", f"4H Low ({ts_to_date(lo.get('ts'))})",
                                lo["price"], calc_dist(lo["price"], spot)))

        r20 = h4.get("range_20")
        if r20:
            if r20.get("high") is not None:
                levels.append(Level("4H", "Navigator", "range_high", "20-bar Range High",
                                    r20["high"], calc_dist(r20["high"], spot)))
            if r20.get("low") is not None:
                levels.append(Level("4H", "Navigator", "range_low", "20-bar Range Low",
                                    r20["low"], calc_dist(r20["low"], spot)))
            cp = r20.get("close_pos_pct")
            lp = r20.get("live_pos_pct")
            parts = []
            if cp is not None:
                parts.append(f"close={cp:.1f}%")
            if lp is not None:
                parts.append(f"live={lp:.1f}%")
            if parts:
                levels.append(Level("4H", "Navigator", "close_pos", "Close Position %", None, None, " ".join(parts)))

    # --- 1D Structural (7-bar fractal, 120d) ---
    swing7 = get_swing_7bar(nav)
    if swing7:
        up = swing7.get("upper_level") or {}
        if up.get("price"):
            levels.append(Level("1D", "Navigator", "resistance", "Resistance (7-bar, 120d)",
                                up["price"], calc_dist(up["price"], spot),
                                f"date={up.get('date') or ts_to_date(up.get('ts'))}"))
        low_obj = swing7.get("lower_level") or {}
        if low_obj.get("price"):
            levels.append(Level("1D", "Navigator", "support", "Support (7-bar, 120d)",
                                low_obj["price"], calc_dist(low_obj["price"], spot),
                                f"date={low_obj.get('date') or ts_to_date(low_obj.get('ts'))}"))
        else:
            status = swing7.get("lower_level_status") or "NONE_ABOVE_FLOOR"
            levels.append(Level("1D", "Navigator", "support", "Support (7-bar, 120d)",
                                None, None, f"null ({status})"))
        fl = swing7.get("structural_floor") or {}
        if fl.get("price"):
            levels.append(Level("1D", "Navigator", "floor", "Structural Floor",
                                fl["price"], calc_dist(fl["price"], spot),
                                f"date={fl.get('date') or ts_to_date(fl.get('ts'))}"))

    # --- 1D Swing Pivots (+ weekly computed from daily pivots) ---
    d1_pivots = (((nav or {}).get("structure") or {}).get("d1") or {}).get("pivots")
    if d1_pivots:
        for h in (d1_pivots.get("highs") or [])[-8:]:
            levels.append(Level("1D", "Navigator", "resistance", f"1D Swing High ({ts_to_date(h.get('ts'))})",
                                h["price"], calc_dist(h["price"], spot)))
        for lo in (d1_pivots.get("lows") or [])[-8:]:
            levels.append(Level("1D", "Navigator", "support", f"1D Swing Low ({ts_to_date(lo.get('ts'))})",
                                lo["price"], calc_dist(lo["price"], spot)))

        weekly_highs, weekly_lows = compute_weekly_pivots(
            d1_pivots.get("highs") or [], d1_pivots.get("lows") or []
        )
        for h in weekly_highs[-6:]:
            levels.append(Level("1W", "Navigator (computed)", "resistance",
                                f"Weekly Fractal High ({ts_to_date(h['ts'])})",
                                h["price"], calc_dist(h["price"], spot)))
        for lo in weekly_lows[-6:]:
            levels.append(Level("1W", "Navigator (computed)", "support",
                                f"Weekly Fractal Low ({ts_to_date(lo['ts'])})",
                                lo["price"], calc_dist(lo["price"], spot)))
        if weekly_highs and weekly_lows:
            recent_high = max(h["price"] for h in weekly_highs[-4:])
            recent_low = min(lo["price"] for lo in weekly_lows[-4:])
            levels.append(Level("1W", "Navigator (computed)", "range_high", "4-Week Range High",
                                recent_high, calc_dist(recent_high, spot), "pivot-based"))
            levels.append(Level("1W", "Navigator (computed)", "range_low", "4-Week Range Low",
                                recent_low, calc_dist(recent_low, spot), "pivot-based"))

    # --- Volume Profile (Navigator, 30d 1h) ---
    nav_vp = ((nav or {}).get("structure") or {}).get("volume_profile")
    if nav_vp:
        for label, key in [("VAH", "vah"), ("POC", "poc"), ("VAL", "val")]:
            if nav_vp.get(key) is not None:
                levels.append(Level("VP", "Navigator", key, f"Volume Profile {label}",
                                    nav_vp[key], calc_dist(nav_vp[key], spot), "30d, 1h bars, 70% VA"))
        for hvn in nav_vp.get("hvns") or []:
            levels.append(Level("VP", "Navigator", "hvn", "HVN", hvn, calc_dist(hvn, spot)))
        for lvn in nav_vp.get("lvns") or []:
            levels.append(Level("VP", "Navigator", "lvn", "LVN", lvn, calc_dist(lvn, spot)))

    # --- Whale Flow Board VP (30d + regime) ---
    whale_vp = get_whale_vp30(whale)
    if whale_vp:
        for label, key in [("VAH", "vah"), ("POC", "poc"), ("VAL", "val")]:
            if whale_vp.get(key) is not None:
                levels.append(Level("VP", "WhaleFlowBoard", key, f"Whale VP {label}",
                                    whale_vp[key], calc_dist(whale_vp[key], spot), "30d"))
        regime = get_whale_regime(whale)
        if regime:
            posture = ((whale or {}).get("summary") or {}).get("posture")
            extra = f"{regime} | {posture}" if posture else regime
            levels.append(Level("VP", "WhaleFlowBoard", "regime", "Regime", None, None, extra))

    # --- Liquidation Clusters (Navigator, estimated CMC) ---
    liq = ((nav or {}).get("derivs") or {}).get("liquidations_estimated_cmc")
    if liq:
        scope = liq.get("scope") or "unknown"
        if liq.get("shorts_cluster_24h"):
            levels.append(Level("LIQ", "Navigator", "resistance", "Upper Short Cluster (24h)",
                                liq["shorts_cluster_24h"], calc_dist(liq["shorts_cluster_24h"], spot),
                                f"scope={scope}"))
        if liq.get("longs_cluster_24h"):
            levels.append(Level("LIQ", "Navigator", "support", "Lower Long Cluster (24h)",
                                liq["longs_cluster_24h"], calc_dist(liq["longs_cluster_24h"], spot),
                                f"scope={scope}"))
        if liq.get("magnet_7d"):
            levels.append(Level("LIQ", "Navigator", "magnet", "7D Magnet Zone",
                                liq["magnet_7d"], calc_dist(liq["magnet_7d"], spot), f"scope={scope}"))

    return levels, spot


def build_meta(nav: Optional[dict], gate: Optional[dict], whale: Optional[dict]) -> dict:
    nav_ts = get_nav_ts(nav)
    gate_ts = get_gate_ts(gate)
    whale_ts = get_whale_ts(whale)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    return {
        "generated_utc": datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_sgt": datetime.fromtimestamp(now_ts, tz=SGT).strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "navigator_pack": nav.get("pack_no") if nav else None,
        "navigator_built": fmt_both_times(nav_ts),
        "gate_report": gate.get("report_number") if gate else None,
        "gate_evaluated": fmt_both_times(gate_ts),
        "whale_pack": ((whale or {}).get("meta") or {}).get("pack_number"),
        "whale_generated": fmt_both_times(whale_ts),
    }


def output_json(levels: list[Level], spot: Optional[float], meta: dict):
    print(json.dumps({"spot": spot, "meta": meta, "levels": [asdict(lv) for lv in levels]}, indent=2))


def output_csv(levels: list[Level], spot: Optional[float]):
    writer = csv.writer(sys.stdout)
    writer.writerow(["timeframe", "source", "type", "label", "price", "distance_pct", "extra"])
    for lv in levels:
        writer.writerow([
            lv.timeframe, lv.source, lv.type, lv.label,
            lv.price if lv.price is not None else "",
            f"{lv.distance_pct:.2f}" if lv.distance_pct is not None else "",
            lv.extra,
        ])


def output_table(levels: list[Level], spot: Optional[float], meta: Optional[dict] = None):
    grouped = defaultdict(list)
    for lv in levels:
        grouped[lv.timeframe].append(lv)

    for tf in ("DECISION", "4H", "1D", "1W", "VP", "LIQ"):
        if tf not in grouped:
            continue
        print(f"\n=== {tf} ===")
        for lv in grouped[tf]:
            extra_str = f"  ({lv.extra})" if lv.extra else ""
            print(f"  {lv.type:12s} {lv.label:35s} {fmt_price(lv.price):>12s}  {fmt_dist(lv.price, spot):>8s}{extra_str}")

    if spot:
        print(f"\nSpot: {fmt_price(spot)}")
    if meta:
        print(f"Navigator P{meta['navigator_pack']}: {meta['navigator_built']}")
        print(f"GATE R{meta['gate_report']}: {meta['gate_evaluated']}")
        print(f"Whale P{meta['whale_pack']}: {meta['whale_generated']}")


def main():
    parser = argparse.ArgumentParser(description="BTC S/R Band Levels — Python CLI")
    parser.add_argument("--format", choices=["json", "csv", "table"], default="table")
    parser.add_argument("--timeframe", choices=["ALL", "DECISION", "4H", "1D", "1W", "VP", "LIQ"], default="ALL")
    parser.add_argument(
        "--type",
        choices=["ALL", "resistance", "support", "floor", "vah", "poc", "val", "hvn", "lvn",
                 "regime", "range_high", "range_low", "close_pos", "magnet"],
        default="ALL",
    )
    parser.add_argument(
        "--source",
        choices=["ALL", "GATE", "Navigator", "Navigator (computed)", "WhaleFlowBoard"],
        default="ALL",
    )
    args = parser.parse_args()

    nav = fetch_json(ENDPOINTS["navigator"])
    gate = fetch_json(ENDPOINTS["gate"])
    whale = fetch_json(ENDPOINTS["whale"])

    if not any([nav, gate, whale]):
        print("Error: All data sources failed", file=sys.stderr)
        sys.exit(1)

    levels, spot = build_levels(nav, gate, whale)
    if args.timeframe != "ALL":
        levels = [lv for lv in levels if lv.timeframe == args.timeframe]
    if args.type != "ALL":
        levels = [lv for lv in levels if lv.type == args.type]
    if args.source != "ALL":
        levels = [lv for lv in levels if lv.source == args.source]

    meta = build_meta(nav, gate, whale)
    if args.format == "json":
        output_json(levels, spot, meta)
    elif args.format == "csv":
        output_csv(levels, spot)
    else:
        output_table(levels, spot, meta)


if __name__ == "__main__":
    main()
