# perp-preflight

[![Security: A (100/100) - Skills Directory](https://www.skillsdirectory.com/api/skills/apex-exec-labs-perp-preflight/badge)](https://www.skillsdirectory.com/skills/apex-exec-labs-perp-preflight)

Zero-dependency Python 3.10+ pre-flight diagnostic CLI and **AI Agent Skill (`SKILL.md`)** for **Hyperliquid L1** (Perps, Spot, HIP-3 `growthMode`, `unifiedAccount`) and **Bybit V5** algorithmic trading bots.

- **Single file, pure Python stdlib** (0 `pip install`, 0 external packages).
- **Read-only & zero private keys** (works completely offline or against public `/info` and `/v5/market/*` endpoints).
- **Catches live late-2026 SDK and exchange traps** before your bot hits production.
- **Agent-native (`SKILL.md`)**: installs directly into Claude Code, Cursor, Codex, and OpenClaw via `npx -y skills add`.

## Live Production Traps Checked

| Venue | Failure Mode / Live Issue | What `perp_preflight_cli.py` Verifies |
|---|---|---|
| **Hyperliquid Spot** | `spotMetaAndAssetCtxs` **#308** array mismatch (`361` universe vs `1200` assetCtxs as of Dec 2026; positional join breaks at `i=71`) | Maps pairs by `entry["index"]` / `@index` (`index=0` -> `PURR/USDC`) instead of naive positional indexing |
| **Hyperliquid Equity** | `unifiedAccount` / `portfolioMargin` **#346** collateral double-counting + `50k/day` action cap | Exact `compute_unified_account_equity()` (spot USDC + perp unrealized PnL) & abstraction check |
| **Hyperliquid HIP-3** | **#341 / #342** `asset_id >= 100000` rounded as Spot (`8 - szDecimals`) instead of Perp (`6 - szDecimals`) + `growthMode` 90% fee/quota tradeoff | Resolves `100000 + 10000*dex + idx`, verifies `6-sz` tick grid, `>$100k` integer rule, and `growthMode` flag |
| **Hyperliquid Wire Format** | Dec 5, 2026 canonical decimal upgrade rejecting non-canonical strings (`"0011.11"`, `"11.110"`) | Verifies canonical `Decimal` normalization (5-sig-fig, no leading/trailing zeros, no scientific notation) |
| **Hyperliquid Agents** | Silent 180-day `extraAgents.validUntil` expiry & Agent vs Master `userRole` confusion | Normalizes `validUntil` (s/ms), flags agents expiring `<14d` or expired, checks `userRateLimit` |
| **Bybit V5 Latency** | Post-Nov-2026 AWS Tokyo (`apne1-az4`) migration RTT & `errCode 10002` clock skew | Measures median RTT and exact local vs server clock skew against `recvWindow=5000ms` |
| **Bybit V5 Specs** | Delisting instruments (`status != "Trading"`), `maxMktOrderQty` panic exits, sub-cent `1e-07` notation | Audits all 950+ linear perps, checks `status`, `qtyStep`, `minNotional`, `maxMktQty`, and plain `Decimal` formatting |

## Install as an AI Agent Skill (Claude Code, Cursor, Codex, OpenClaw)

Install `SKILL.md` in one command via the open [Agent Skills](https://agentskills.io) CLI:

```bash
npx -y skills add apex-exec-labs/perp-preflight
```

Or copy `SKILL.md` and `perp_preflight_cli.py` manually into your agent's skills folder (for example, `.claude/skills/perp-preflight/` or `.agents/skills/perp-preflight/`). Once installed, ask your agent to run a Hyperliquid or Bybit pre-flight check on your bot.

## Quick Start (Standalone CLI)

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
--live            Query live public Hyperliquid & Bybit V5 endpoints (read-only)
--symbol SYMBOL   Inspect symbol(s), repeatable (e.g. BTC, BTCUSDT, HYPE/USDC, xyz:GOLD)
--hl-user ADDRESS Public Hyperliquid Master address (equity, abstraction, rate limit & agent TTLs)
--bench-sign      Run local signing CPU micro-benchmark
```

## Free MIT CLI vs Apex Deterministic Execution Core v3.2

This repository provides the standalone MIT diagnostic & Agent Skill (`perp_preflight_cli.py` + `SKILL.md`). If you need production pure-stdlib execution modules fixing these failure modes end-to-end with **0% hidden builder fees**, compare below:

| Capability | `perp-preflight` (Free MIT) | [Apex Deterministic Execution Core v3.2](https://apexexeccore.com) |
|---|---|---|
| Pure Python 3.10+ stdlib (`0 pip install`) | Yes (366 SLOC) | Yes (9,176 SLOC, 17 modules, 0% hidden builder fees) |
| Pre-flight checks (`#308`, `#341/#342`, `#346`, Bybit clock/specs) | Yes (CLI + `SKILL.md`) | Yes + runtime guards & HTTP-200 error parsers |
| Hyperliquid EIP-712 signing & persistent nonces | No | 4-vector verified stdlib (~2ms) + optional C-accel (`<0.15ms`) + canonical Dec 2026 decimals |
| Hyperliquid WebSocket (`fastAssetCtxs` `wbits=-15`, reconnect dedupe `#339/#341`, WS post) | No | Included (`hl_ws.py`, `hl_guards.py`) |
| Bybit V5 Deterministic L2 Book (`pybit#369`, `u=1` reset) & `/v5/trade` WS execution | No | Included (`bybit_orderbook.py`, `bybit_exec.py`, `bybit_guard.py`) |
| Crash-persistent Risk Governor, Shadow Ledger, SQLite WAL+DLQ, 7-scenario Chaos Sim | No | Included (`0.71s` offline self-test suite) |
| Machine-readable `AGENTS.md` (11 hard invariants + 3 blueprints for Claude Code / Cursor) | Basic `SKILL.md` | Full `AGENTS.md` contract in Complete Bundle |
| Pricing & Delivery | Free (MIT) | Standalone Kits ($39 / $89) or Complete Core ($149, Save $68) -- direct stablecoins, 0 KYC |

Inspect full test output, `AGENTS.md` contract preview, and SHA-256 checksums at **[apexexeccore.com](https://apexexeccore.com)**.

## License

MIT License -- see `LICENSE`.
