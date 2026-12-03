# perp-preflight

Zero-dependency Python 3.10+ pre-flight diagnostic CLI for **Hyperliquid L1** (Perps, Spot, HIP-3 `growthMode`, `unifiedAccount`) and **Bybit V5** algorithmic trading bots.

- **Single file, pure Python stdlib** (0 `pip install`, 0 external packages).
- **Read-only & zero private keys** (works completely offline or against public `/info` and `/v5/market/*` endpoints).
- **Catches live late-2026 SDK and exchange traps** before your bot hits production.

## Live Production Traps Checked

| Venue | Failure Mode / Live Issue | What `perp_preflight_cli.py` Verifies |
|---|---|---|
| **Hyperliquid Spot** | `spotMetaAndAssetCtxs` **#308** array mismatch (`359` universe vs `1199` assetCtxs as of Dec 2026) | Maps pairs by `entry["index"]` / `@index` instead of naive positional indexing |
| **Hyperliquid Equity** | `unifiedAccount` / `portfolioMargin` **#346** collateral double-counting + `50k/day` action cap | Exact `compute_unified_account_equity()` (spot USDC + perp unrealized PnL) & abstraction check |
| **Hyperliquid HIP-3** | **#341 / #342** `asset_id >= 100000` rounded as Spot (`8 - szDecimals`) instead of Perp (`6 - szDecimals`) + `growthMode` 90% fee/quota tradeoff | Resolves `100000 + 10000*dex + idx`, verifies `6-sz` tick grid, `>$100k` integer rule, and `growthMode` flag |
| **Hyperliquid Agents** | Silent 180-day `extraAgents.validUntil` expiry & Agent vs Master `userRole` confusion | Normalizes `validUntil` (s/ms), flags agents expiring `<14d` or expired, checks `userRateLimit` |
| **Bybit V5 Latency** | Post-Nov-2026 AWS Tokyo (`apne1-az4`) migration RTT & `errCode 10002` clock skew | Measures median RTT and exact local vs server clock skew against `recvWindow=5000ms` |
| **Bybit V5 Specs** | Delisting instruments (`status != "Trading"`), `maxMktOrderQty` panic exits, sub-cent `1e-07` notation | Audits all 950+ linear perps, checks `status`, `qtyStep`, `minNotional`, `maxMktQty`, and plain `Decimal` formatting |

## Quick Start

### 1. Offline invariant check (0 network calls, <0.2s)
```bash
python3 perp_preflight_cli.py
```

### 2. Live public mainnet audit + signing CPU benchmark (0 API keys)
```bash
python3 perp_preflight_cli.py --live --bench-sign --symbol BTC --symbol HYPE/USDC --symbol xyz:GOLD
```

### 3. Read-only Hyperliquid Master account audit (public address only, no private key)
```bash
python3 perp_preflight_cli.py --live --hl-user 0xYOUR_MASTER_ADDRESS
```

## Sample Live Output (Dec 2, 2026)

```text
=== PERP PRE-FLIGHT DIAGNOSTIC (v1.2 MIT) ===
[PASS] Hyperliquid 5-sig-fig, >$100k integer rule & HIP-3 (6-sz) vs Spot (8-sz) grid
[PASS] Hyperliquid SpotMeta #308 @index lookup & HIP-3 offset math
[PASS] Hyperliquid unifiedAccount vs standard equity math (no collateral double-count)
[PASS] Hyperliquid extraAgents.validUntil ms/s TTL normalization
[PASS] Bybit V5 sub-cent Decimal formatting (zero '1e-07' scientific notation)
[BENCH] Bybit HMAC-SHA256 signing: 1.58 us/req (stdlib)
[BYBIT CLOCK] Median RTT=299.7ms (distant from AWS Tokyo apne1-az4) | ClockSkew=-16.2ms | OK (<recvWindow=5000ms)
[BYBIT SPECS] Loaded 950 linear perps (0 non-Trading/delisting) across 1 page(s) in 293.0ms
  -> BTCUSDT [status=Trading]: qtyStep=0.001 minQty=0.001 maxMktQty=150.000 minNotional=5 tickSize=0.10
[HL LIVE] /info RTT=891.5ms | Perps=235 | SpotPairs=359 (SpotMeta #308 mismatch ACTIVE (359 uni vs 1199 ctxs)) | HIP3-Dexs=10
  -> HL Perp BTC: asset_id=0, szDecimals=5, markPx=59795.0, valid_tick_ex=59795
  -> HL Spot HYPE/USDC: asset_id=10107, info_coin=@107, szDecimals=2, markPx=67.322, valid_tick_ex=67.322
  -> HL HIP-3 XYZ:GOLD: asset_id=110003 (dex=1, idx=3), szDecimals=4, grid=6-sz, growthMode=None
=== PRE-FLIGHT COMPLETE ===
```

## CLI Flags

```text
--live               Query live public Hyperliquid & Bybit V5 endpoints (read-only)
--symbol SYMBOL      Inspect symbol(s), repeatable (e.g. BTC, BTCUSDT, HYPE/USDC, xyz:GOLD)
--hl-user ADDRESS    Public Hyperliquid Master address (equity, abstraction, rate limit & agent TTLs)
--bench-sign         Run local signing CPU micro-benchmark
```

## Extended Deterministic Execution Primitives

This repository contains the standalone MIT diagnostic CLI (`perp_preflight_cli.py`).

If you need full pure-stdlib execution primitives fixing these failure modes end-to-end — including 4-vector verified EIP-712 signing (optional C-accel `<0.15ms/sig`), persistent nonces, RFC-6455 WebSocket (`fastAssetCtxs` `wbits=-15`, reconnect subscription dedupe `#339/#341`), Deterministic Bybit L2 Orderbook (`pybit#369`, `u=1` reset), `/v5/trade` WS execution, crash-persistent risk/shadow-ledger/WAL modules, a 7-scenario offline chaos simulator (`0.72s`), and `AGENTS.md` for Claude Code / Cursor — see **[Apex Deterministic Execution Core](https://apexexeccore.com)**.

## License

MIT License — see `LICENSE`.