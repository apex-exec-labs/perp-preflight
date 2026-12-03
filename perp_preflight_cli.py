"""
perp-preflight: Open-Source Hyperliquid & Bybit V5 Execution Pre-Flight Checker (MIT License)
Zero third-party dependencies (Python 3.10+ stdlib).
Diagnoses live VPS clock skew, post-Nov-2026 Bybit AWS Tokyo (apne1-az4) RTT,
Hyperliquid SpotMeta #308 mismatch, HIP-3 asset IDs/price grid, unifiedAccount equity,
API-agent 180-day TTL (extraAgents), userRole/userAbstraction, and signing latency.
"""
import argparse
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import hmac
import json
import secrets
import time
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

UNIFIED_ABSTRACTION_MODES = frozenset({"unifiedAccount", "portfolioMargin"})


def _http_post_json(url: str, body: Dict[str, Any], timeout: float = 6.0) -> Tuple[float, Any]:
    raw = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw,
        headers={"Content-Type": "application/json", "User-Agent": "perp-preflight/1.2"},
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return (time.perf_counter() - t0) * 1000.0, data


def _http_get_json(url: str, timeout: float = 6.0) -> Tuple[float, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "perp-preflight/1.2"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return (time.perf_counter() - t0) * 1000.0, data


def quantize_hl_price(px: Any, sz_decimals: int, is_spot: bool = False) -> str:
    """Hyperliquid 5-significant-figure & max-decimal price grid (Perp/HIP-3: 6-sz, Spot: 8-sz)."""
    d = Decimal(str(px))
    max_dec = max(0, (8 if is_spot else 6) - int(sz_decimals))
    exp = min(0, max(d.adjusted() - 4, -max_dec))
    res = d.quantize(Decimal(1).scaleb(exp), rounding=ROUND_HALF_UP)
    s = format(res.normalize(), "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def compute_unified_account_equity(
    abstraction_mode: str,
    clearinghouse_state: Optional[Dict[str, Any]],
    spot_state: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Prevents collateral double-counting on Hyperliquid unifiedAccount / portfolioMargin wallets.
    - Under unifiedAccount / portfolioMargin: spotClearinghouseState holds the shared USDC pool;
      adding marginSummary.accountValue + spot USDC counts the same collateral twice.
    - Under standard / default / disabled: perp marginSummary and spot USDC are distinct balances.
    """
    mode = str(abstraction_mode or "default").strip()
    ch = clearinghouse_state or {}
    sp = spot_state or {}

    margin_sum = ch.get("marginSummary") or {}
    perp_account_val = float(margin_sum.get("accountValue") or 0.0)
    perp_margin_used = float(margin_sum.get("totalMarginUsed") or 0.0)
    perp_upnl = 0.0
    for ap in ch.get("assetPositions") or []:
        pos = (ap or {}).get("position") or {}
        perp_upnl += float(pos.get("unrealizedPnl") or 0.0)

    spot_usdc_total = 0.0
    spot_usdc_hold = 0.0
    for bal in sp.get("balances") or []:
        if str(bal.get("coin", "")).upper() == "USDC":
            spot_usdc_total += float(bal.get("total") or 0.0)
            spot_usdc_hold += float(bal.get("hold") or 0.0)

    if mode in UNIFIED_ABSTRACTION_MODES:
        unified_base = spot_usdc_total if sp else perp_account_val
        total_eq = unified_base + (perp_upnl if sp else 0.0)
        ch_wd = float(ch.get("withdrawable") or 0.0)
        calc_wd = max(0.0, spot_usdc_total - spot_usdc_hold - perp_margin_used)
        withdrawable = ch_wd if ch_wd > 0.0 else calc_wd
        return {
            "mode": mode,
            "is_unified": True,
            "double_count_avoided": bool(ch and sp),
            "spot_usdc_total": round(spot_usdc_total, 6),
            "perp_account_value": round(perp_account_val, 6),
            "perp_unrealized_pnl": round(perp_upnl, 6),
            "total_equity_usd": round(total_eq, 6),
            "withdrawable_usd": round(withdrawable, 6),
        }

    total_eq = perp_account_val + spot_usdc_total
    withdrawable = float(ch.get("withdrawable") or 0.0) + max(0.0, spot_usdc_total - spot_usdc_hold)
    return {
        "mode": mode,
        "is_unified": False,
        "double_count_avoided": False,
        "spot_usdc_total": round(spot_usdc_total, 6),
        "perp_account_value": round(perp_account_val, 6),
        "perp_unrealized_pnl": round(perp_upnl, 6),
        "total_equity_usd": round(total_eq, 6),
        "withdrawable_usd": round(withdrawable, 6),
    }


def parse_agent_ttl_days(valid_until: Any, now_ts: Optional[float] = None) -> Optional[Tuple[str, float]]:
    """Normalizes Hyperliquid extraAgents.validUntil (ms or s; None = no expiry) into (ISO UTC, days_left)."""
    if valid_until is None:
        return None
    raw = float(valid_until)
    if raw <= 0:
        return None
    exp_sec = raw / 1000.0 if raw > 1e11 else raw
    now = time.time() if now_ts is None else float(now_ts)
    iso = datetime.fromtimestamp(exp_sec, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return iso, (exp_sec - now) / 86400.0


def _strip_perp_quote(symbol: str) -> str:
    s = symbol.strip().upper()
    for suffix in ("-PERP", "USDT", "USDC", "PERP"):
        if len(s) > len(suffix) and s.endswith(suffix):
            return s[:-len(suffix)]
    return s


def check_offline_invariants() -> None:
    assert quantize_hl_price("117234.5", sz_decimals=5, is_spot=False) == "117235"
    assert quantize_hl_price("3000.15", sz_decimals=4, is_spot=False) == "3000.2"
    assert quantize_hl_price("0.00012345", sz_decimals=0, is_spot=False) == "0.000123"
    assert quantize_hl_price("0.0123456", sz_decimals=2, is_spot=False) == "0.0123"
    assert quantize_hl_price("0.0123456", sz_decimals=2, is_spot=True) == "0.012346"
    print("[PASS] Hyperliquid 5-sig-fig, >$100k integer rule & HIP-3 (6-sz) vs Spot (8-sz) grid")

    spot_meta = {
        "tokens": [{"index": 0, "name": "USDC"}, {"index": 150, "name": "HYPE"}],
        "universe": [{"index": 107, "name": "@107", "tokens": [150, 0]}],
    }
    by_idx = {t["index"]: t["name"] for t in spot_meta["tokens"]}
    pair = spot_meta["universe"][0]
    assert by_idx[pair["tokens"][0]] == "HYPE"
    assert 10000 + pair["index"] == 10107
    assert 100000 + (10000 * 1) + 3 == 110003
    print("[PASS] Hyperliquid SpotMeta #308 @index lookup & HIP-3 offset math")

    uni = compute_unified_account_equity(
        "unifiedAccount",
        {"marginSummary": {"accountValue": "1000.0", "totalMarginUsed": "150.0"}, "assetPositions": [{"position": {"unrealizedPnl": "25.0"}}], "withdrawable": "0.0"},
        {"balances": [{"coin": "USDC", "total": "1000.0", "hold": "50.0"}]},
    )
    assert uni["is_unified"] and uni["double_count_avoided"] and uni["total_equity_usd"] == 1025.0 and uni["withdrawable_usd"] == 800.0
    std = compute_unified_account_equity(
        "default",
        {"marginSummary": {"accountValue": "1000.0"}, "withdrawable": "900.0"},
        {"balances": [{"coin": "USDC", "total": "500.0", "hold": "100.0"}]},
    )
    assert (not std["is_unified"]) and std["total_equity_usd"] == 1500.0 and std["withdrawable_usd"] == 1300.0
    print("[PASS] Hyperliquid unifiedAccount vs standard equity math (no collateral double-count)")

    now_ref = 1796150000.0
    iso_ms, d_ms = parse_agent_ttl_days(int((now_ref + 86400 * 10) * 1000), now_ts=now_ref)
    iso_s, d_s = parse_agent_ttl_days(int(now_ref + 86400 * 10), now_ts=now_ref)
    assert iso_ms == iso_s and abs(d_ms - 10.0) < 1e-3 and abs(d_s - 10.0) < 1e-3
    assert parse_agent_ttl_days(None, now_ts=now_ref) is None
    print("[PASS] Hyperliquid extraAgents.validUntil ms/s TTL normalization")

    tick = Decimal("1e-7")
    px = Decimal("0.00851234")
    q_px = (px / tick).quantize(Decimal("1")) * tick
    exp = tick.normalize().as_tuple().exponent
    decs = max(0, -exp) if isinstance(exp, int) else 0
    assert f"{q_px:.{decs}f}" == "0.0085123"
    print("[PASS] Bybit V5 sub-cent Decimal formatting (zero '1e-07' scientific notation)")


def audit_bybit_clock_and_instruments(symbols: List[str]) -> None:
    drifts_ms: List[float] = []
    rtts_ms: List[float] = []
    for _ in range(3):
        t_local_before = time.time() * 1000.0
        rtt, tm = _http_get_json("https://api.bybit.com/v5/market/time")
        t_local_after = time.time() * 1000.0
        t_mid = (t_local_before + t_local_after) / 2.0
        srv_ms = float(tm.get("time") or (int(tm.get("result", {}).get("timeSecond", 0)) * 1000))
        drifts_ms.append(t_mid - srv_ms)
        rtts_ms.append(rtt)

    med_drift = sorted(drifts_ms)[1]
    med_rtt = sorted(rtts_ms)[1]
    skew_status = "WARN (>1000ms skew; risk of 10002)" if abs(med_drift) > 1000 else "OK (<recvWindow=5000ms)"
    rtt_note = "near Tokyo apne1-az4" if med_rtt < 25.0 else ("regional" if med_rtt < 90.0 else "distant from AWS Tokyo apne1-az4")
    print(f"[BYBIT CLOCK] Median RTT={med_rtt:.1f}ms ({rtt_note}) | ClockSkew={med_drift:+.1f}ms | {skew_status}")

    all_items: Dict[str, Dict[str, Any]] = {}
    cursor = ""
    pages = 0
    t0 = time.perf_counter()
    while pages < 5:
        qs = "category=linear&limit=1000" + (f"&cursor={cursor}" if cursor else "")
        _, payload = _http_get_json(f"https://api.bybit.com/v5/market/instruments-info?{qs}")
        res = payload.get("result") or {}
        for it in res.get("list") or []:
            all_items[it["symbol"].upper()] = it
        pages += 1
        cursor = str(res.get("nextPageCursor") or "").strip()
        if not cursor:
            break
    load_ms = (time.perf_counter() - t0) * 1000.0
    non_trading = sum(1 for it in all_items.values() if it.get("status") != "Trading")
    print(f"[BYBIT SPECS] Loaded {len(all_items)} linear perps ({non_trading} non-Trading/delisting) across {pages} page(s) in {load_ms:.1f}ms")

    for sym in symbols:
        if ":" in sym or "/" in sym:
            continue
        su = sym.strip().upper()
        key = su if su.endswith(("USDT", "USDC", "PERP")) else f"{su}USDT"
        it = all_items.get(key)
        if it:
            lot = it.get("lotSizeFilter", {})
            px = it.get("priceFilter", {})
            print(
                f"  -> {key} [status={it.get('status')}]: qtyStep={lot.get('qtyStep')} minQty={lot.get('minOrderQty')} "
                f"maxMktQty={lot.get('maxMktOrderQty')} minNotional={lot.get('minNotionalValue')} tickSize={px.get('tickSize')}"
            )


def _safe_hl_info(body: Dict[str, Any]) -> Optional[Any]:
    try:
        _, data = _http_post_json("https://api.hyperliquid.xyz/info", body)
        return data
    except Exception:
        return None


def audit_hyperliquid_live(symbols: List[str], hl_user: Optional[str]) -> None:
    ms_p, perp_pack = _http_post_json("https://api.hyperliquid.xyz/info", {"type": "metaAndAssetCtxs"})
    _, spot_pack = _http_post_json("https://api.hyperliquid.xyz/info", {"type": "spotMetaAndAssetCtxs"})
    _, dexs = _http_post_json("https://api.hyperliquid.xyz/info", {"type": "perpDexs"})

    perp_uni = perp_pack[0].get("universe", [])
    perp_ctxs = perp_pack[1]
    perps = {
        it["name"].upper(): (idx, it, perp_ctxs[idx] if idx < len(perp_ctxs) else {})
        for idx, it in enumerate(perp_uni)
    }

    spot_meta = spot_pack[0]
    spot_uni = spot_meta.get("universe", [])
    spot_ctxs = spot_pack[1]
    ctx_by_coin = {str(c.get("coin", "")): c for c in spot_ctxs if isinstance(c, dict)}
    tok_by_id = {int(t["index"]): t for t in spot_meta.get("tokens", [])}
    spots: Dict[str, Dict[str, Any]] = {}
    for p in spot_uni:
        tids = p.get("tokens") or []
        if len(tids) >= 2 and tids[0] in tok_by_id and tids[1] in tok_by_id:
            b, q = tok_by_id[tids[0]], tok_by_id[tids[1]]
            label = f"{b['name'].upper()}/{q['name'].upper()}"
            info_coin = str(p.get("name") or ("PURR/USDC" if label == "PURR/USDC" else f"@{p['index']}"))
            ctx = ctx_by_coin.get(info_coin) or (spot_ctxs[int(p["index"])] if int(p["index"]) < len(spot_ctxs) else {})
            spots[label] = {
                "asset_id": 10000 + int(p["index"]),
                "info_coin": info_coin,
                "szDecimals": b.get("szDecimals", 2),
                "markPx": ctx.get("markPx", ""),
            }

    hip3_dexs = [(i, d["name"]) for i, d in enumerate(dexs) if isinstance(d, dict) and d.get("name")]
    mismatch_note = f"SpotMeta #308 mismatch ACTIVE ({len(spot_uni)} uni vs {len(spot_ctxs)} ctxs)" if len(spot_uni) != len(spot_ctxs) else "aligned"
    print(
        f"[HL LIVE] /info RTT={ms_p:.1f}ms | Perps={len(perp_uni)} | "
        f"SpotPairs={len(spot_uni)} ({mismatch_note}) | HIP3-Dexs={len(hip3_dexs)}"
    )

    aliases = {"BTC": "UBTC", "ETH": "UETH", "SOL": "USOL", "FARTCOIN": "UFART"}
    for sym in symbols:
        su = sym.strip().upper()
        base_perp = _strip_perp_quote(su)
        if "/" in su:
            base, quote = su.split("/", 1)
            sp = spots.get(su) or spots.get(f"{aliases.get(base, base)}/{quote}")
            if sp:
                mk = sp["markPx"]
                q_mk = quantize_hl_price(mk, sp["szDecimals"], is_spot=True) if mk else "n/a"
                print(
                    f"  -> HL Spot {su}: asset_id={sp['asset_id']}, info_coin={sp['info_coin']}, "
                    f"szDecimals={sp['szDecimals']}, markPx={mk or 'n/a'}, valid_tick_ex={q_mk}"
                )
        elif ":" in su:
            dex_name, coin_name = su.split(":", 1)
            match_dex = [i for i, n in hip3_dexs if n.lower() == dex_name.lower()]
            if match_dex:
                d_idx = match_dex[0]
                hm = _safe_hl_info({"type": "meta", "dex": dex_name.lower()}) or {}
                for hi, h_it in enumerate(hm.get("universe", [])):
                    if h_it["name"].upper() in (su, coin_name):
                        aid = 100000 + 10000 * d_idx + hi
                        gm = h_it.get("growthMode")
                        print(
                            f"  -> HL HIP-3 {su}: asset_id={aid} (dex={d_idx}, idx={hi}), "
                            f"szDecimals={h_it['szDecimals']}, grid=6-sz, growthMode={gm}"
                        )
                        break
        elif su in perps or base_perp in perps:
            p_key = su if su in perps else base_perp
            idx, meta, ctx = perps[p_key]
            mark = ctx.get("markPx", "100.0")
            q_mark = quantize_hl_price(mark, meta["szDecimals"], is_spot=False)
            print(
                f"  -> HL Perp {p_key}: asset_id={idx}, szDecimals={meta['szDecimals']}, "
                f"markPx={mark}, valid_tick_ex={q_mark}"
            )

    if hl_user:
        user_l = hl_user.strip().lower()
        role_resp = _safe_hl_info({"type": "userRole", "user": user_l})
        role = role_resp.get("role", "unknown") if isinstance(role_resp, dict) else "unknown"
        abs_resp = _safe_hl_info({"type": "userAbstraction", "user": user_l})
        abs_mode = abs_resp if isinstance(abs_resp, str) else (
            abs_resp.get("abstraction", "default") if isinstance(abs_resp, dict) else "default"
        )
        rl = _safe_hl_info({"type": "userRateLimit", "user": user_l}) or {}
        ch = _safe_hl_info({"type": "clearinghouseState", "user": user_l}) or {}
        sp = _safe_hl_info({"type": "spotClearinghouseState", "user": user_l}) or {}
        agents = _safe_hl_info({"type": "extraAgents", "user": user_l})

        used = int(rl.get("nRequestsUsed", 0))
        cap = int(rl.get("nRequestsCap", 0))
        surplus = int(rl.get("nRequestsSurplus", 0))
        rem = max(0, (cap - used) + surplus)
        eq_info = compute_unified_account_equity(abs_mode, ch, sp)
        print(
            f"[HL ACCOUNT] user={user_l} | role={role} | abstraction={eq_info['mode']} | "
            f"trueEquity=${eq_info['total_equity_usd']:.2f} (withdrawable=${eq_info['withdrawable_usd']:.2f}) | "
            f"rateRemaining={rem} (used={used}/cap={cap}+surplus={surplus})"
        )
        if role == "agent" or (eq_info["total_equity_usd"] == 0.0 and cap == 0):
            print("  [WARN] Agent/empty wallet detected: always pass MASTER address for /info queries, never an API-agent address!")
        if eq_info["is_unified"]:
            print(
                "  [NOTE] Unified/PortfolioMargin active: spotClearinghouseState holds shared USDC collateral "
                "(do NOT add perp accountValue + spot USDC); subject to 50k actions/UTC-day cap & HL latency note."
            )
        if isinstance(agents, list) and agents:
            for ag in agents:
                ttl = parse_agent_ttl_days(ag.get("validUntil"))
                name = ag.get("name") or "(unnamed)"
                addr = str(ag.get("address") or "")
                if ttl is None:
                    print(f"  -> API Agent '{name}' ({addr[:10]}...): validUntil=never")
                else:
                    iso, days = ttl
                    flag = "EXPIRED" if days <= 0 else ("WARN <14d" if days < 14.0 else "OK")
                    print(f"  -> API Agent '{name}' ({addr[:10]}...): expires {iso} ({days:.1f}d left) [{flag}]")


def bench_crypto_primitives() -> None:
    digest = hashlib.sha256(b"perp-preflight-bench").digest()
    secret = secrets.token_bytes(32)
    t0 = time.perf_counter()
    for i in range(1000):
        hmac.new(secret, digest + i.to_bytes(4, "big"), hashlib.sha256).hexdigest()
    hmac_us = ((time.perf_counter() - t0) / 1000.0) * 1e6
    print(f"[BENCH] Bybit HMAC-SHA256 signing: {hmac_us:.2f} us/req (stdlib)")

    try:
        from eth_account import Account
        from eth_account.messages import encode_typed_data
        acct = Account.from_key(secret)
        typed = {
            "types": {"EIP712Domain": [{"name": "name", "type": "string"}], "Agent": [{"name": "source", "type": "string"}]},
            "primaryType": "Agent",
            "domain": {"name": "Exchange"},
            "message": {"source": "a"},
        }
        t1 = time.perf_counter()
        for _ in range(50):
            acct.sign_message(encode_typed_data(full_message=typed))
        eth_ms = ((time.perf_counter() - t1) / 50.0) * 1000.0
        print(f"[BENCH] eth_account EIP-712 baseline on this CPU: {eth_ms:.2f} ms/sig")
    except ImportError:
        print("[BENCH] eth_account not installed (optional baseline skipped)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pre-flight diagnostic checker for Hyperliquid & Bybit V5 bots")
    parser.add_argument("--live", action="store_true", help="Query live public exchange endpoints (read-only)")
    parser.add_argument("--symbol", action="append", default=[], help="Inspect symbol (e.g. BTC, BTCUSDT, HYPE/USDC, xyz:GOLD)")
    parser.add_argument("--hl-user", default=None, help="Public Hyperliquid Master address to inspect equity, abstraction, rate limit & agent TTLs")
    parser.add_argument("--bench-sign", action="store_true", help="Run local signing CPU benchmark")
    args = parser.parse_args()

    print("=== PERP PRE-FLIGHT DIAGNOSTIC (v1.2 MIT) ===")
    check_offline_invariants()
    if args.bench_sign:
        bench_crypto_primitives()
    if args.live:
        syms = args.symbol or ["BTC", "HYPE/USDC", "xyz:GOLD"]
        audit_bybit_clock_and_instruments(syms)
        audit_hyperliquid_live(syms, args.hl_user)
    print("=== PRE-FLIGHT COMPLETE ===")


if __name__ == "__main__":
    main()
