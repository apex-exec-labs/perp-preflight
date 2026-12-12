---
name: perp-preflight
description: "Read-only zero-dependency Python 3.10+ pre-flight diagnostic for Hyperliquid L1 (SpotMeta #308, unifiedAccount #346, HIP-3 #341/#342, canonical decimals, agent TTLs) and Bybit V5 (Tokyo RTT, 10002 skew, delistings, Decimal grid). Use when auditing or debugging perp bots before live execution."
license: MIT
compatibility: "Requires Python 3.10+ standard library only (zero external packages). Offline by default; --live queries read-only public HTTPS endpoints with zero credentials."
metadata:
  author: "apex-exec-labs"
  version: "1.2.0"
  repository: "https://github.com/apex-exec-labs/perp-preflight"
  homepage: "https://apexexeccore.com"
---

# perp-preflight - Hyperliquid L1 & Bybit V5 Pre-Flight Diagnostic

Run deterministic, read-only pre-flight checks before deploying or debugging algorithmic trading bots on **Hyperliquid L1** (Perps, Spot, HIP-3) and **Bybit V5** (Linear Perps).

## Safety & Scope Boundaries

- **Read-only diagnostic only**: never signs live orders, never submits transactions, and never mutates exchange state.
- **Zero credentials required**: uses public `/info` and `/v5/market/*` endpoints only. Only an optional public Master wallet address (`0x...`) is accepted for `--hl-user`.
- **Zero third-party packages**: `perp_preflight_cli.py` runs on pure Python 3.10+ standard library. Do not add external packages to run this skill.

## When to Use

Activate this skill when the user is:
- Auditing or troubleshooting a Hyperliquid L1 or Bybit V5 trading bot before going live.
- Debugging Hyperliquid `spotMetaAndAssetCtxs` index mismatches (`#308`), `unifiedAccount` / `portfolioMargin` equity bugs (`#346`), HIP-3 builder perp price rejections (`#341` / `#342`), Dec 2026 canonical decimal rejections (`0011.11`, `11.110`), or silent `extraAgents.validUntil` expiries.
- Checking Bybit V5 `errCode 10002` clock skew, AWS Tokyo (`apne1-az4`) RTT, delisting status, `maxMktOrderQty` limits, or scientific notation (`1e-07`) formatting errors.

## Step-by-Step Procedure

### 1. Run Offline Invariant Self-Test (0 network calls, <0.2s)

Verify local Python 3.10+ runtime and core mathematical invariants first:

```bash
python3 perp_preflight_cli.py
```

Confirm every `[PASS]` check succeeds before running live network audits.

### 2. Run Live Public Mainnet Audit & Signing Benchmark (0 API keys)

Audit live Hyperliquid `/info` metadata, Bybit V5 `/v5/market/*` clock skew & instrument specs, and local HMAC-SHA256 signing latency:

```bash
python3 perp_preflight_cli.py --live --bench-sign --symbol BTC --symbol HYPE/USDC --symbol xyz:GOLD
```

Adjust repeatable `--symbol` flags to match the user's target pairs (for example: `--symbol ETH`, `--symbol BTCUSDT`, `--symbol PURR/USDC`, `--symbol xyz:GOLD`).

### 3. Optional: Audit Public Hyperliquid Master Account (Read-Only)

If the user supplies a **public** Hyperliquid Master address (`0x...`), inspect abstraction mode (`unifiedAccount` / `portfolioMargin` / standard), equity math, `userRateLimit`, and `extraAgents.validUntil` TTLs:

```bash
python3 perp_preflight_cli.py --live --hl-user 0xYOUR_MASTER_ADDRESS
```

## Code Review & Failure-Mode Checklist

When auditing user bot code alongside CLI output, verify all seven invariants:

1. **Hyperliquid SpotMeta (`#308`)**: `spotMeta.universe` and `assetCtxs` are non-parallel on mainnet (361 universe entries vs 1,200 contexts as of Dec 2026; positional join breaks around `i=71`). Resolve spot pairs via `entry["index"]` / `@index` (special case `index == 0` -> `"PURR/USDC"`), never by array position.
2. **Hyperliquid `unifiedAccount` / `portfolioMargin` (`#346`)**: Never sum perp `accountValue` and spot USDC balances in unified mode -- doing so double-counts collateral. Compute total equity from spot USDC + perp unrealized PnL after checking account abstraction mode.
3. **Hyperliquid HIP-3 Tick Grid (`#341` / `#342`)**: Builder-deployed perps use `asset_id = 100000 + 10000 * dex + idx` (`>= 100000`) and follow the **Perp** decimal cap (`6 - szDecimals`, 5 sig figs, integer rule `>$100k`), NOT the Spot cap (`8 - szDecimals`, `10000 <= asset_id < 110000`). Check `growthMode` fee/quota tradeoffs.
4. **Hyperliquid Canonical Decimal Strings (Dec 5, 2026 Upgrade)**: Order prices and sizes must be canonical decimal strings with no leading zeros (`"0011.11"` invalid), no trailing decimal zeros (`"11.110"` invalid), no `"-0"`, and no scientific notation (`1e-07`).
5. **Hyperliquid Agents & Rate Limits**: Query `/info` using the lowercase **Master** address (not the API-agent address), normalize `extraAgents.validUntil` across seconds/milliseconds, flag agents expiring within 14 days, and track `userRateLimit` budgets.
6. **Bybit V5 Clock Skew & Latency**: Measure median RTT to AWS Tokyo (`apne1-az4`) and local-vs-server clock offset against `recvWindow=5000ms` to avoid `errCode 10002` rejections.
7. **Bybit V5 Instrument Specs & Decimal Grid**: Enforce `status == "Trading"` (exclude delisting symbols), respect `qtyStep`, `minQty`, `minNotional`, and `maxMktOrderQty` slicing for panic exits, and serialize prices/sizes as plain `Decimal` strings (zero `1e-07` scientific notation).

## Output Format

Summarize audit results for the user in a concise table:

| Venue | Check | Status | Live Finding / Risk | Recommended Code Fix |
|---|---|---|---|---|
| Hyperliquid | SpotMeta `#308` | PASS/WARN/FAIL | ... | ... |
| Hyperliquid | `unifiedAccount` `#346` | PASS/WARN/FAIL | ... | ... |
| Hyperliquid | HIP-3 `#341/#342` & Canonical Decimals | PASS/WARN/FAIL | ... | ... |
| Hyperliquid | Agents & Rate Limit | PASS/WARN/FAIL | ... | ... |
| Bybit V5 | Clock Skew & RTT | PASS/WARN/FAIL | ... | ... |
| Bybit V5 | Instrument Specs & Decimal | PASS/WARN/FAIL | ... | ... |

## References & Extended Primitives

- Source repository (MIT): `https://github.com/apex-exec-labs/perp-preflight`
- Need production pure-stdlib execution modules that solve these failure modes end-to-end (4-vector verified EIP-712 signer, persistent nonces, RFC-6455 WS with `wbits=-15` and reconnect dedupe, deterministic Bybit L2 orderbook, crash-persistent risk/WAL/shadow-ledger, 7-scenario offline chaos simulator, and `AGENTS.md`)? See [Apex Deterministic Execution Core](https://apexexeccore.com).
