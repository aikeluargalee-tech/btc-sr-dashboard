# BTC S/R Band Levels Dashboard

**Repository:** https://github.com/aikeluargalee-tech/btc-sr-dashboard  
**Live Dashboard:** https://aikeluargalee-tech.github.io/btc-sr-dashboard/  
**Python CLI:** `fetch_levels.py`

---

## What It Is

A **single-source-of-truth dashboard** for Bitcoin support/resistance levels across multiple timeframes, aggregating three independent data pipelines you already run:

| Pipeline | What It Provides | Cadence |
|----------|------------------|---------|
| **BTC-AI-Navigator** | Volume Profile (30d), 7-bar fractals (120d), 4H/1D pivots | Hourly |
| **BTC GATE Protocol** | Decision anchors (Resistance/Support/Invalidation) + Band Status | Daily (00:15 UTC) |
| **Whale Flow Board** | 30d Volume Profile + Regime classification | 4H |

**No external dependencies.** All data is Binance Spot, closed candles only. The dashboard and CLI consume your existing GitHub Pages JSON endpoints.

---

## What It Shows

| Timeframe | Levels |
|-----------|--------|
| **Decision (GATE)** | Resistance / Support / Invalidation + Band Status (`MID_RANGE`, `AT_RESISTANCE`, `AT_SUPPORT`, `BELOW_INVAL` → `PROTECTIVE_TRIM`) |
| **4H** | Recent 4H pivot highs/lows (5 each), 20-bar range high/low, close position % |
| **1D Structural** | 7-bar fractal Resistance/Support/Floor (120d lookback) |
| **1D Tactical** | Recent 1D swing highs/lows (8 each) |
| **1W (Computed)** | Weekly 7-bar fractals + 4-week range (derived from 1D pivots client-side) |
| **Volume Profile** | VAH/POC/VAL + HVN/LVN (Navigator 30d 1h bars + Whale Board 30d) |

---

## Why It Exists

**Problem:** S/R levels lived in three separate JSON endpoints, different formats, no unified view.  
**Solution:** One dashboard + one CLI that merges them, labels timeframe/source explicitly, computes weekly levels from daily data, shows distance from spot.

**Key principle:** *Decision layers (GATE) are visually separated from structural layers (Navigator/Whale).* You see at a glance what's a trade trigger vs. what's context.

---

## Usage

### Browser Dashboard (Auto-refreshes every 5 min)
```
https://aikeluargalee-tech.github.io/btc-sr-dashboard/
```
- Color-coded: 🔴 Resistance | 🟢 Support | 🟠 Floor/Invalidation | 🟡 Volume Profile | 🔵 Decision
- Timeframe badges on every card
- Volume Profile visual bar chart with spot marker
- Links to raw JSON sources

### Python CLI (for scripts/cron/terminal)
```bash
# Human-readable table (default)
python3 fetch_levels.py

# JSON for automation
python3 fetch_levels.py --format json

# CSV for spreadsheets
python3 fetch_levels.py --format csv

# Filters
python3 fetch_levels.py --timeframe 1D --type resistance
python3 fetch_levels.py --timeframe 4H --source Navigator
python3 fetch_levels.py --source GATE --format json
```

---

## Data Freshness Indicators

| Source | Target | Current (as of deploy) |
|--------|--------|------------------------|
| Navigator | Hourly | Pack 76 (2026-12-18 06:31 UTC) |
| GATE | Daily 00:15Z | Report 24 (2026-12-18 05:21 UTC) |
| Whale Board | 4H | Latest board state |

Dashboard header shows latest timestamp across all three + live spot price.

---

## Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│ BTC-AI-Navigator│     │  BTC GATE       │     │ Whale Flow      │
│ (GitHub Actions)│     │  Protocol       │     │ Board           │
│                 │     │ (GitHub Actions)│     │ (GitHub Actions)│
└────────┬────────┘     └────────┬────────┘     └────────┬────────┘
         │                       │                       │
         ▼                       ▼                       ▼
    metrics.json            pack.json             board_state.json
         │                       │                       │
         └───────────────────────┼───────────────────────┘
                                 ▼
                    ┌────────────────────────┐
                    │  Browser Dashboard     │  (index.html — static, no build)
                    │  • Auto-refresh 5 min  │
                    │  • Client-side fetch   │
                    │  • Weekly compute in JS│
                    └────────────────────────┘
                                 │
                                 ▼
                    ┌────────────────────────┐
                    │  Python CLI            │  (fetch_levels.py — stdlib only)
                    │  • JSON / CSV / Table  │
                    │  • Filters: tf/type/src│
                    │  • Same computation    │
                    └────────────────────────┘
```

**Zero runtime dependencies.** Dashboard = HTML + vanilla JS. CLI = Python stdlib only (`urllib`, `json`, `csv`, `dataclasses`, `datetime`, `argparse`).

---

## GATE Decision Layer (Critical Context)

The **GATE Anchors** card is the *only* card with a `band_status` badge. This is your daily swing protocol's permission layer:

| Band Status | Meaning | Action |
|-------------|---------|--------|
| `MID_RANGE` | Between anchors, no contact | **WAIT** — no trade |
| `AT_RESISTANCE` | Price at resistance ±0.5% | Rotation sells permitted |
| `AT_SUPPORT` | Price at support ±0.5% | Rotation buys (if Trend permits) |
| `BELOW_INVAL` | Closed 1D break of invalidation | `PROTECTIVE_TRIM` (exempt from Gatekeeper) |

**Support = null** means no 7-bar fractal low exists above the structural floor ($40.8k). Price has no structural support until invalidation.

---

## Repo Contents

```
btc-sr-dashboard/
├── index.html            # Browser dashboard (GitHub Pages)
├── fetch_levels.py       # Python CLI (JSON/CSV/Table, filters)
├── test_sr_dashboard.py  # Fixture unit tests + JS parity checks
├── ABOUT.md              # Overview
└── README.md             # Quick start & notes
```

---

## Deployment

**GitHub Pages:** Source = `master` branch, root (`/`). Auto-deploys on push.  
**Custom domain:** Optional (add `CNAME`).

```bash
# Local preview
python3 -m http.server 8000
# or
npx serve .
```

---

## For Developers

### Adding a New Source
1. Add endpoint to `ENDPOINTS` in both `index.html` and `fetch_levels.py`
2. Add parser in `render()` / `build_levels()`
3. Add card renderer / Level dataclass entries

### Modifying Weekly Computation
- **JS:** `computeWeeklyPivots()` in `index.html` (client-side)
- **Python:** `compute_weekly_pivots()` in `fetch_levels.py` (stdlib)

Both use identical logic: group daily pivots → Monday-start weeks → 7-bar fractal (L=3/R=3).

---

## License

MIT — use freely. Attribution appreciated.

---

## Contact

Maintainer: **aikeluargalee-tech**  
Stack: BTC-AI-Navigator → GATE Protocol → Whale Flow Board → This Dashboard