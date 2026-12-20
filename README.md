# BTC S/R Band Levels Dashboard

Live dashboard aggregating support/resistance levels from the BTC analysis stack:
- **BTC-AI-Navigator** — Volume Profile (30d), 7-bar fractals, 4H/1D pivots
- **BTC GATE Protocol** — Decision anchors (Resistance, Support, Invalidation) + band status
- **Whale Flow Board** — 30d Volume Profile + regime

## Live Demo
https://aikeluargalee-tech.github.io/btc-sr-dashboard/

## Data Sources (Auto-refreshed every 5 min)
| Source | Endpoint | Cadence |
|--------|----------|---------|
| Navigator | `https://aikeluargalee-tech.github.io/BTC-AI-Navigator/metrics.json` | Hourly (target) |
| GATE | `https://aikeluargalee-tech.github.io/BTC-GATE-Protocol/pack.json` | Daily (target 00:15Z) |
| Whale Flow Board | `https://aikeluargalee-tech.github.io/btc-whale-flow-board/data/board_state.json` | 4H (target) |

## Levels Displayed

### GATE Anchors (Decision Layer)
- Resistance / Support / Invalidation — OBSERVED 7-bar fractals
- Band status: `MID_RANGE` | `AT_RESISTANCE` | `AT_SUPPORT` | `BELOW_INVAL` → `PROTECTIVE_TRIM`

### Navigator Structural (120d lookback)
- 7-bar fractal resistance/support/floor
- Volume Profile 30d: POC, VAH, VAL, HVN, LVN
- 4H & 1D pivots

### Whale Flow Board
- 30d Volume Profile + regime (MARKDOWN, CASCADE, etc.)

## Color Coding
| Color | Meaning |
|-------|---------|
| 🔴 Red | Resistance levels |
| 🟢 Teal | Support levels |
| 🟠 Orange | Floor / Invalidation (protective trim trigger) |
| 🟡 Yellow | Volume Profile / Neutral reference |

## Deploy
1. Push to `master` branch
2. GitHub Pages → Source: Deploy from branch `master` / `/ (root)`
3. Custom domain optional

## Local Dev
```bash
npx serve .
# or
python -m http.server 8000
```

## Notes
- All data is **Binance Spot, closed bars only** (except Navigator's estimated CMC liquidation summary, labeled `all_crypto` for 24h totals)
- Displays **per-source freshness** in both **`UTC` and `SGT` (`UTC+8`)**, with explicit `OK` / `STALE` / `Unavailable` pills
- Live schema paths: `navigator.structure.d1.swing_levels_7bar`, `whale.structure.vp_30d`, `whale.summary.regime`, `whale.meta.generated_utc` (with legacy fallbacks)
- Run `python -m unittest -v` (Node.js optional for JS syntax & parity checks)
- Distance % calculated from live spot (GATE `live_price` preferred)
- "null" support = no 7-bar fractal low above structural floor (Navigator: `NONE_ABOVE_FLOOR`)
- Dashboard is static HTML/JS — no build step, no dependencies
- Separate entity from `btc-patternflow` (S/R definitions intentionally differ: 7-bar fractals vs. PatternFlow's 2-bar ATR clusters)