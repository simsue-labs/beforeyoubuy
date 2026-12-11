#!/usr/bin/env python3
"""Before You Buy — a plain-language card for a Solana token, before you swap into it.

Usage:
  python3 check.py <MINT_ADDRESS> [--usd 250] [--out out/x.html] [--json out/x.json]
  python3 check.py --gallery        # rebuild every card in data/watchlist.json + out/index.html

Sources, each tagged on the card:
  JUP = Jupiter token API v2       - supply, authorities, holders %, dev bag, organic score, 24h flow
  GT  = GeckoTerminal onchain API  - the deepest pool, its depth, price impact of your order, OHLCV
  RPC = Solana JSON-RPC            - the mint account itself, largest token accounts (best effort)

The card reports measurements, not an audit and not an accusation. The scoring rule is written
out in README.md and repeated at the foot of every card.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from html import escape

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, "data", "cache")
OUT = os.environ.get("BYB_OUT") or os.path.join(ROOT, "out")
GT = "https://api.geckoterminal.com/api/v2"
CG_PRO = "https://pro-api.coingecko.com/api/v3/onchain"
CG_KEY = os.environ.get("COINGECKO_ANALYST_KEY") or ""
JUP = "https://lite-api.jup.ag/tokens/v2"
RPCS = [u.strip() for u in (os.environ.get("SOLANA_RPC") or "").split(",") if u.strip()] or [
    "https://api.mainnet-beta.solana.com",
    "https://solana-rpc.publicnode.com",
]
UA = {"User-Agent": "Mozilla/5.0 (compatible; BeforeYouBuy/1.0)", "Accept": "application/json"}
TTL = int(os.environ.get("BYB_CACHE_TTL", "600"))


# ---------------------------------------------------------------- fetching
def _cache_path(url: str, body: str | None) -> str:
    key = re.sub(r"[^A-Za-z0-9]+", "_", url)[-110:]
    if body:
        key += "_" + str(abs(hash(body)) % 10**8)
    return os.path.join(CACHE, key + ".json")


def cg_headers() -> dict:
    h = dict(UA)
    if CG_KEY:
        h["x-cg-pro-api-key"] = CG_KEY
    return h


def cg_get(path: str) -> dict:
    """CoinGecko onchain API: Analyst-plan host when a key is present, free GeckoTerminal host otherwise."""
    if CG_KEY:
        try:
            return http_json(CG_PRO + path, headers=cg_headers())
        except Exception:  # noqa: BLE001
            pass
    return http_json(GT + path)


def http_json(url: str, body: str | None = None, tries: int = 3, headers: dict | None = None) -> dict | list:
    os.makedirs(CACHE, exist_ok=True)
    path = _cache_path(url, body)
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < TTL:
        with open(path) as fh:
            return json.load(fh)
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=(body or "").encode() if body else None, headers=headers or UA)
            if body:
                req.add_header("Content-Type", "application/json")
            with urllib.request.urlopen(req, timeout=30) as r:
                out = json.loads(r.read().decode("utf-8", "replace"))
            with open(path, "w") as fh:
                json.dump(out, fh)
            return out
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (i + 1))
    raise RuntimeError(f"fetch failed {url}: {last}")


def rpc(method: str, params: list):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    errs = []
    for url in RPCS:
        try:
            out = http_json(url, body, tries=1)
        except Exception as e:  # noqa: BLE001
            errs.append(f"{url}: {e}")
            continue
        if isinstance(out, dict) and out.get("result") is not None:
            return out["result"]
        if isinstance(out, dict):
            errs.append(f"{url}: {out.get('error')}")
    raise RuntimeError("rpc failed: " + "; ".join(errs)[:240])


def f(x, default=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- sources
def jup_token(mint: str) -> dict:
    try:
        rows = http_json(f"{JUP}/search?query={mint}")
    except Exception:  # noqa: BLE001
        return {}
    if isinstance(rows, dict):
        rows = rows.get("data") or []
    for r in rows or []:
        if r.get("id") == mint:
            return r
    return (rows or [{}])[0] if rows else {}


def _yn(v):
    """CoinGecko answers yes/no/unknown as strings; None means we do not know."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        w = v.strip().lower()
        if w in ("no", "false", "none", ""):
            return False
        if w in ("yes", "true"):
            return True
    return None


def cg_token_info(mint: str) -> dict:
    """CoinGecko token info: holder distribution, mint/freeze authority, honeypot flag, dev bag, GT score."""
    try:
        d = cg_get(f"/networks/solana/tokens/{mint}/info")
    except Exception:  # noqa: BLE001
        return {}
    a = (d.get("data") or {}).get("attributes") or {}
    h = a.get("holders") or {}
    dist = h.get("distribution_percentage") or {}
    return {
        "name": a.get("name"), "symbol": a.get("symbol"), "decimals": a.get("decimals"),
        "holders_count": h.get("count"),
        "top10_pct": f(dist.get("top_10")),
        "mint_authority": a.get("mint_authority"),
        "freeze_authority": a.get("freeze_authority"),
        "mint_live": _yn(a.get("mint_authority")),
        "freeze_live": _yn(a.get("freeze_authority")),
        "is_honeypot": _yn(a.get("is_honeypot")),
        "dev_pct": f(a.get("developer_holding_percentage")),
        "gt_score": f(a.get("gt_score")),
        "gt_verified": a.get("gt_verified"),
        "categories": a.get("categories"),
    }


def gt_pools(mint: str) -> list[dict]:
    try:
        d = cg_get(f"/networks/solana/tokens/{mint}/pools?page=1")
    except Exception:  # noqa: BLE001
        return []
    rows = []
    for p in d.get("data", []) if isinstance(d, dict) else []:
        a = p.get("attributes", {})
        rows.append({
            "address": a.get("address"),
            "name": a.get("name"),
            "created_at": a.get("pool_created_at"),
            "reserve_usd": f(a.get("reserve_in_usd")) or 0.0,
            "vol_24h": f((a.get("volume_usd") or {}).get("h24")) or 0.0,
            "price_usd": f(a.get("base_token_price_usd")),
            "change_24h": f((a.get("price_change_percentage") or {}).get("h24")),
        })
    return rows


def gt_pool_extra(pool: str) -> dict:
    out = {}
    try:
        d = http_json(f"{GT}/pools/{pool}/ohlcv/hour?aggregate=1&limit=48&currency=usd&token=base")
        rows = [{"h": c[2], "l": c[3], "v": c[5]} for c in (d.get("data", {}).get("attributes", {}) or {}).get("ohlcv_list", [])]
        hi = max((r["h"] for r in rows), default=None)
        lo = min((r["l"] for r in rows), default=None)
        if hi and lo and lo > 0:
            out["range_48h_pct"] = round((hi - lo) / lo * 100, 1)
    except Exception:  # noqa: BLE001
        pass
    try:
        d = http_json(f"{GT}/pools/{pool}/trades?trade_volume_in_usd_greater_than=50")
        cut = time.time() - 24 * 3600
        buy = sell = 0.0
        n = 0
        for t in d.get("data", []):
            a = t.get("attributes", {})
            try:
                ts = datetime.fromisoformat(str(a.get("block_timestamp")).replace("Z", "+00:00")).timestamp()
            except ValueError:
                ts = time.time()
            if ts < cut:
                continue
            n += 1
            usd = f(a.get("volume_in_usd")) or 0.0
            if a.get("kind") == "buy":
                buy += usd
            else:
                sell += usd
        out["pool_buy_usd_24h"], out["pool_sell_usd_24h"], out["pool_trades_24h"] = round(buy), round(sell), n
    except Exception:  # noqa: BLE001
        pass
    return out


def age_hours(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return round((datetime.now(timezone.utc) - dt).total_seconds() / 3600, 1)


# ---------------------------------------------------------------- analysis
def analyse(mint: str, notional: float = 250.0) -> dict:
    t = jup_token(mint)
    cg = cg_token_info(mint)
    audit = t.get("audit") or {}
    s24 = t.get("stats24h") or {}
    pools = gt_pools(mint)
    pool = max(pools, key=lambda p: p["reserve_usd"]) if pools else None
    extra = gt_pool_extra(pool["address"]) if pool else {}

    # the mint account itself, when the public RPC will answer
    ma = {}
    try:
        res = rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}])
        info = ((((res or {}).get("value") or {}).get("data") or {}).get("parsed") or {}).get("info", {})
        ma = {"mint_authority": info.get("mintAuthority"), "freeze_authority": info.get("freezeAuthority"),
              "decimals": info.get("decimals"), "supply_raw": f(info.get("supply"))}
    except Exception:  # noqa: BLE001
        ma = {}

    supply = t.get("totalSupply") or t.get("circSupply")
    if not supply and ma.get("supply_raw"):
        supply = ma["supply_raw"] / (10 ** (ma.get("decimals") or 0))

    # authorities: CoinGecko's own answer first, then Jupiter, then the mint account
    if cg and cg.get("mint_live") is not None:
        mint_auth, freeze_auth = cg.get("mint_authority"), cg.get("freeze_authority")
    else:
        mint_auth = t.get("mintAuthority") if "mintAuthority" in t else ma.get("mint_authority")
        freeze_auth = t.get("freezeAuthority") if "freezeAuthority" in t else ma.get("freeze_authority")
    mint_disabled = audit.get("mintAuthorityDisabled")
    freeze_disabled = audit.get("freezeAuthorityDisabled")
    if cg.get("mint_live") is not None:
        mint_disabled = not cg["mint_live"]
        freeze_disabled = None if cg.get("freeze_live") is None else (not cg["freeze_live"])
    else:
        if "mintAuthority" in t:
            mint_disabled = t.get("mintAuthority") is None
        if "freezeAuthority" in t:
            freeze_disabled = t.get("freezeAuthority") is None

    liq = f(t.get("liquidity")) or (pool or {}).get("reserve_usd") or 0.0
    impact = round(2 * notional / (liq + notional) * 100, 2) if liq > 0 else None

    # market age: the oldest market we can see, token-level first pool preferred
    ages = [a for a in [age_hours(t.get("firstPool", {}).get("createdAt") if isinstance(t.get("firstPool"), dict) else None),
                        age_hours(t.get("firstPool") if isinstance(t.get("firstPool"), str) else None)]
            + [age_hours(p["created_at"]) for p in pools] if a is not None]
    market_age = max(ages) if ages else None

    buy, sell = f(s24.get("buyVolume")) or 0.0, f(s24.get("sellVolume")) or 0.0
    o_buy, o_sell = f(s24.get("buyOrganicVolume")) or 0.0, f(s24.get("sellOrganicVolume")) or 0.0
    organic_share = round((o_buy + o_sell) / (buy + sell) * 100, 1) if (buy + sell) else None
    sell_share = round(sell / (buy + sell) * 100, 1) if (buy + sell) else None

    x = {
        "mint": mint,
        "name": t.get("name") or cg.get("name"),
        "symbol": t.get("symbol") or cg.get("symbol"),
        "icon": t.get("icon"),
        "verified": t.get("isVerified"),
        "tags": t.get("tags"),
        "price_usd": f(t.get("usdPrice")) or (pool or {}).get("price_usd"),
        "change_24h": f(s24.get("priceChange")) if s24.get("priceChange") is not None else (pool or {}).get("change_24h"),
        "fdv_usd": f(t.get("fdv")),
        "mcap_usd": f(t.get("mcap")),
        "supply": supply,
        "holder_count": cg.get("holders_count") or t.get("holderCount"),
        "top10_pct": cg.get("top10_pct") if cg.get("top10_pct") is not None else f(audit.get("topHoldersPercentage")),
        "holder_source": "CG" if cg.get("top10_pct") is not None else ("JUP" if audit.get("topHoldersPercentage") is not None else None),
        "is_honeypot": cg.get("is_honeypot"),
        "gt_score": cg.get("gt_score"),
        "dev_pct": cg.get("dev_pct") if cg.get("dev_pct") is not None else f(audit.get("devBalancePercentage")),
        "dev_mints": audit.get("devMints"),
        "mint_authority": mint_auth,
        "freeze_authority": freeze_auth,
        "mint_disabled": mint_disabled,
        "freeze_disabled": freeze_disabled,
        "organic_score": f(t.get("organicScore")),
        "organic_label": t.get("organicScoreLabel"),
        "organic_share_pct": organic_share,
        "liquidity_usd": round(liq),
        "gt_liquidity_usd": round((pool or {}).get("reserve_usd") or 0),
        "gt_pools": len(pools),
        "main_pool": pool,
        "volume_24h_usd": round(buy + sell),
        "buy_usd_24h": round(buy),
        "sell_usd_24h": round(sell),
        "sell_share_pct": sell_share,
        "traders_24h": s24.get("numTraders"),
        "net_buyers_24h": s24.get("numNetBuyers"),
        "trades_24h": (s24.get("numBuys") or 0) + (s24.get("numSells") or 0),
        "market_age_hours": market_age,
        "notional": notional,
        "price_impact_pct": impact,
        "range_48h_pct": extra.get("range_48h_pct"),
        "pool_flow_24h": {k: v for k, v in extra.items() if k.startswith("pool_")},
        "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "sources": {"JUP": JUP, "GT": GT, "RPC": RPCS[0]},
    }
    x["flags"], x["score"], x["verdict"] = score(x)
    return x


def score(x: dict) -> tuple[list[dict], int, dict]:
    flags: list[dict] = []
    s = 100

    def cut(points: int, label: str, detail: str, level: str = "warn"):
        nonlocal s
        s -= points
        flags.append({"points": points, "label": label, "detail": detail, "level": level})

    def ok(label: str, detail: str):
        flags.append({"points": 0, "label": label, "detail": detail, "level": "ok"})

    if x.get("is_honeypot"):
        cut(40, "CoinGecko flags this token as a honeypot", "trades that buy but cannot sell were detected onchain")
    # authorities
    if x["mint_disabled"] is False:
        cut(15, "The issuer can mint more", "mint authority is still live — new supply can appear without asking holders")
    elif x["mint_disabled"]:
        ok("Fixed supply", "mint authority has been revoked")
    if x["freeze_disabled"] is False:
        cut(10, "Your balance can be frozen", "a freeze authority is live and can lock token accounts")
    elif x["freeze_disabled"]:
        ok("Nobody can freeze you", "freeze authority has been revoked")

    # concentration
    t10 = x.get("top10_pct")
    if t10 is not None:
        if t10 >= 70:
            cut(25, "A handful of wallets hold most of it", f"top 10 holders own {t10:.1f}% of supply")
        elif t10 >= 50:
            cut(15, "Ownership is concentrated", f"top 10 holders own {t10:.1f}% of supply")
        elif t10 >= 30:
            cut(6, "Ownership is top-heavy", f"top 10 holders own {t10:.1f}% of supply")
    dev = x.get("dev_pct")
    if dev is not None and dev >= 0.5:
        cut(15 if dev >= 10 else 8, "The deployer still holds a bag",
            f"the deployer wallet holds {dev:.2f}% of supply" + (f" and has minted {x['dev_mints']} tokens" if (x.get("dev_mints") or 0) > 1 else ""))
    if (x.get("dev_mints") or 0) >= 10:
        cut(8, "Serial launcher", f"this deployer has minted {x['dev_mints']} tokens")

    # market age / liquidity / impact
    age = x.get("market_age_hours")
    if age is not None:
        if age < 48:
            cut(15, "The market is brand new", f"the earliest market we can see opened {age:.0f}h ago")
        elif age < 24 * 7:
            cut(8, "The market is young", f"the earliest market we can see opened {age/24:.1f} days ago")
    liq = x.get("liquidity_usd") or 0
    if liq < 20_000:
        cut(20, "Very little money in the pool", f"{liq:,.0f} USD of routed liquidity")
    elif liq < 100_000:
        cut(10, "Thin liquidity", f"{liq:,.0f} USD of routed liquidity")
    imp = x.get("price_impact_pct")
    if imp is not None:
        if imp >= 3:
            cut(20, "A normal order moves the price", f"a ${x['notional']:,.0f} buy moves the price about {imp}%")
        elif imp >= 1:
            cut(10, "Your order is the market", f"a ${x['notional']:,.0f} buy moves the price about {imp}%")

    # flow quality
    lab = x.get("organic_label")
    if lab == "low":
        cut(12, "The volume does not look organic", "Jupiter's organic score is low — much of the trading looks like bots or wash")
    elif lab == "medium":
        cut(5, "Some of the volume is not organic", "Jupiter's organic score is medium")
    elif lab == "high":
        ok("Trading looks organic", f"Jupiter organic score {x.get('organic_score'):.0f}/100")
    ss = x.get("sell_share_pct")
    if ss is not None and ss >= 70:
        cut(10, "Most of the flow is selling", f"{ss}% of 24h volume was sells")
    if (x.get("volume_24h_usd") or 0) < 10_000:
        cut(10, "It barely trades", f"{x.get('volume_24h_usd', 0):,.0f} USD of 24h volume")
    tr = x.get("traders_24h")
    if tr is not None and tr < 30:
        cut(5, "Almost no one is trading it", f"{tr} traders in 24h")
    gts = x.get("gt_score")
    if gts is not None and gts < 40:
        cut(6, "CoinGecko's own quality score is low", f"GT score {gts:.0f}/100 across liquidity, volume and holders")

    s = max(0, min(100, s))
    if s >= 80:
        v = {"grade": "A", "head": "Nothing unusual in these checks", "tone": "ok"}
    elif s >= 60:
        v = {"grade": "B", "head": "Read the flags before you buy", "tone": "warn"}
    else:
        v = {"grade": "C", "head": "Several red flags — treat this as a lottery ticket", "tone": "bad"}
    return flags, s, v


# ---------------------------------------------------------------- render
def money(v):
    if v is None:
        return "—"
    if abs(v) >= 1_000_000:
        return f"${v/1_000_000:.1f}M"
    if abs(v) >= 1_000:
        return f"${v/1_000:,.1f}k"
    if abs(v) >= 1:
        return f"${v:,.0f}"
    return f"${v:.4f}"


def pct(v, digits=1):
    return "—" if v is None else f"{v:.{digits}f}%"


def bar(pct_v, tone="ok"):
    p = max(0, min(100, pct_v or 0))
    return f'<div class="bar"><span class="{tone}" style="width:{p:.1f}%"></span></div>'


def render(x: dict) -> str:
    v = x["verdict"]
    sym = x.get("symbol") or "?"
    nm = (x.get("name") or "").strip()
    title = sym + (f" · {nm}" if nm and nm.upper() != sym.upper() else "")
    ch = x.get("change_24h")
    ch_txt = "—" if ch is None else f"{ch:+.1f}% in 24h"
    age = x.get("market_age_hours")
    age_txt = "—" if age is None else (f"{age:.0f} hours" if age < 72 else f"{age/24:.0f} days")
    imp = x.get("price_impact_pct")
    t10 = x.get("top10_pct")
    ss = x.get("sell_share_pct")
    og = x.get("organic_share_pct")

    flags_html = "\n".join(
        f'<li class="{fl["level"]}"><b>{escape(fl["label"])}</b>'
        + (f'<span>−{fl["points"]}</span>' if fl["points"] else "<span>0</span>")
        + f'<em>{escape(fl["detail"])}</em></li>' for fl in x["flags"])

    auth_mint = ("revoked — supply is fixed" if x["mint_disabled"] else
                 ("live — more can be minted" if x["mint_disabled"] is False else "unknown"))
    auth_frz = ("revoked — nobody can freeze you" if x["freeze_disabled"] else
                ("live — balances can be frozen" if x["freeze_disabled"] is False else "unknown"))
    rows = [
        ("Supply", f'{x["supply"]:,.0f} {sym}' if x.get("supply") else "—", "CG"),
        ("Mint authority", auth_mint, "CG"),
        ("Freeze authority", auth_frz, "CG"),
        ("Honeypot flag", "flagged — selling may be blocked" if x.get("is_honeypot") else ("not flagged" if x.get("is_honeypot") is False else "—"), "CG"),
        ("CoinGecko quality score", f'{x["gt_score"]:.0f}/100' if x.get("gt_score") is not None else "—", "CG"),
        ("Top 10 holders", pct(t10), "CG" if x.get("holder_source") == "CG" else "JUP"),
        ("Holders", f'{x["holder_count"]:,}' if x.get("holder_count") else "—", "CG"),
        ("Deployer wallet holds", pct(x.get("dev_pct"), 2) + (f' · {x["dev_mints"]} token{"s" if (x.get("dev_mints") or 0) != 1 else ""} minted' if x.get("dev_mints") is not None else ""), "JUP"),
        ("Routed liquidity", money(x.get("liquidity_usd")), "JUP"),
        ("Deepest single pool", money(x.get("gt_liquidity_usd")), "CG"),
        ("24h volume", money(x.get("volume_24h_usd")), "JUP"),
        ("24h buys / sells", f'{money(x.get("buy_usd_24h"))} / {money(x.get("sell_usd_24h"))}', "JUP"),
        ("Organic share of volume", pct(og), "JUP"),
        ("Traders / net buyers, 24h", f'{x.get("traders_24h")} / {x.get("net_buyers_24h")}', "JUP"),
        ("Market age", age_txt, "CG/JUP"),
        ("48h high-low range", pct(x.get("range_48h_pct")), "CG"),
        ("Fully diluted value", money(x.get("fdv_usd")), "JUP"),
    ]
    rows_html = "".join(f'<tr><th>{escape(a)}</th><td>{escape(b)}</td><td class="src">{c}</td></tr>' for a, b, c in rows)

    dev_line = ""
    if x.get("dev_pct") is not None:
        dev_line = f'<div class="sub">Deployer wallet: {pct(x["dev_pct"], 2)} of supply' + (f' · {x["dev_mints"]} token{"s" if (x.get("dev_mints") or 0) != 1 else ""} minted' if x.get("dev_mints") is not None else "") + "</div>"

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Before You Buy — {escape(sym)}</title>
<style>
:root{{--bg:#0b0d12;--card:#141821;--ink:#eef1f7;--dim:#9aa5b8;--ok:#3ddc97;--warn:#ffb02e;--bad:#ff5a5f;--line:#232a37}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}}
.wrap{{max-width:880px;margin:0 auto;padding:32px 20px 64px}}
.brand{{color:var(--dim);letter-spacing:.14em;text-transform:uppercase;font-size:11px}}
h1{{font-size:30px;margin:8px 0 2px;letter-spacing:-.01em}}
.mint{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px;color:#5b6a85;word-break:break-all}}
.verdict{{margin:20px 0 8px;padding:18px 20px;border-radius:16px;background:var(--card);border:1px solid var(--line);display:flex;gap:18px;align-items:center}}
.grade{{font-size:40px;font-weight:700;line-height:1;width:62px;height:62px;border-radius:16px;display:grid;place-items:center;background:#1d2330;flex:0 0 auto}}
.grade.ok{{color:var(--ok)}} .grade.warn{{color:var(--warn)}} .grade.bad{{color:var(--bad)}}
.verdict h2{{margin:0;font-size:19px}} .verdict p{{margin:4px 0 0;color:var(--dim);font-size:14px}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px 18px}}
.card h3{{margin:0 0 8px;font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--dim);font-weight:600}}
.big{{font-size:26px;font-weight:650;letter-spacing:-.01em}}
.sub{{color:var(--dim);font-size:13px;margin-top:4px}}
.bar{{height:8px;background:#1d2330;border-radius:99px;overflow:hidden;margin-top:12px}}
.bar span{{display:block;height:100%;background:var(--ok)}}
.bar span.warn{{background:var(--warn)}} .bar span.bad{{background:var(--bad)}}
ul.flags{{list-style:none;padding:0;margin:0}}
ul.flags li{{display:grid;grid-template-columns:1fr auto;gap:2px 10px;padding:11px 0;border-bottom:1px solid var(--line)}}
ul.flags li:last-child{{border-bottom:0}}
ul.flags b{{font-weight:600;font-size:15px}} ul.flags span{{color:var(--warn);font-variant-numeric:tabular-nums}}
ul.flags li.ok span{{color:var(--ok)}} ul.flags li.bad span{{color:var(--bad)}}
ul.flags em{{grid-column:1/-1;font-style:normal;color:var(--dim);font-size:13px}}
table{{width:100%;border-collapse:collapse}}
th,td{{text-align:left;padding:8px 0;border-bottom:1px solid var(--line);font-size:14px}}
th{{font-weight:400;color:var(--dim)}} td{{font-variant-numeric:tabular-nums;text-align:right}}
td.src{{color:#4f5d76;font-size:10px;text-align:right;width:52px;letter-spacing:.04em}}
footer{{margin-top:26px;color:#6b7891;font-size:12px;line-height:1.7}}
@media(max-width:640px){{.grid{{grid-template-columns:1fr}}h1{{font-size:24px}}}}
</style></head><body><div class="wrap">
<div class="brand">Before You Buy · Solana token card</div>
<h1>{escape(title)}</h1>
<div class="mint">{escape(x["mint"])}</div>

<div class="verdict">
  <div class="grade {v['tone']}">{v['grade']}</div>
  <div><h2>{escape(v['head'])}</h2>
  <p>{x['score']}/100 after the checks below · {escape(money(x.get('price_usd')))} · {escape(ch_txt)}</p></div>
</div>

<div class="grid">
  <div class="card"><h3>Your order moves the price</h3>
    <div class="big">{'—' if imp is None else f'{imp}%'}</div>
    <div class="sub">estimated impact of a ${x['notional']:,.0f} buy in the deepest pool, before the DEX fee</div>
    {bar(min(100, (imp or 0) * 10), 'bad' if (imp or 0) >= 3 else ('warn' if (imp or 0) >= 1 else 'ok'))}
  </div>
  <div class="card"><h3>Who holds the supply</h3>
    <div class="big">{pct(t10)}</div>
    <div class="sub">top 10 holders, pool vaults included{f' · {x["holder_count"]:,} holders in total' if x.get('holder_count') else ''}</div>
    {bar(t10 or 0, 'bad' if (t10 or 0) >= 70 else ('warn' if (t10 or 0) >= 50 else 'ok'))}
    {dev_line}
  </div>
  <div class="card"><h3>Which way the money is moving</h3>
    <div class="big">{'—' if ss is None else f'{ss}% sells'}</div>
    <div class="sub">{escape(money(x.get('buy_usd_24h')))} bought · {escape(money(x.get('sell_usd_24h')))} sold in 24h</div>
    {bar(ss or 0, 'bad' if (ss or 0) >= 70 else ('warn' if (ss or 0) >= 55 else 'ok'))}
  </div>
  <div class="card"><h3>Is the trading real</h3>
    <div class="big">{escape((x.get('organic_label') or '—').capitalize())} · {escape('%.0f' % x['organic_score'] if x.get('organic_score') is not None else '—')}/100</div>
    <div class="sub">Jupiter organic score · {pct(og, 0)} of volume flagged organic · {x.get('traders_24h') or '—'} traders in 24h. Majors trade through routing and arbitrage, which the score counts as non-organic, so read the label before the share.</div>
    {bar((x.get('organic_score') or 0), 'bad' if (x.get('organic_score') or 0) < 30 else ('warn' if (x.get('organic_score') or 0) < 60 else 'ok'))}
  </div>
</div>

<div class="card" style="margin-top:14px"><h3>Checks, and what each cost the score</h3>
<ul class="flags">{flags_html}</ul></div>

<div class="card" style="margin-top:14px"><h3>Every number, and where it came from</h3>
<table>{rows_html}</table></div>

<footer>
Read at {escape(x['as_of'])}. Token information, holder distribution, mint and freeze authority, the honeypot flag, pool depth, price and trade history are <b>CoinGecko</b> onchain data (tagged <b>CG</b>, read with a CoinGecko Analyst API key); 24-hour flow, organic score and traders come from Jupiter (tagged <b>JUP</b>); the mint account is read directly from Solana mainnet RPC (tagged <b>RPC</b>).
This card measures what is checkable onchain. It is not an audit, it is not financial advice, and it says nothing
about anyone's intent: a token can score well and still go to zero, and a careful team can score badly on age or
liquidity alone. The scoring rule is written out in <span style="font-family:ui-monospace,Menlo,monospace">README.md</span>;
regenerate this card with <span style="font-family:ui-monospace,Menlo,monospace">python3 check.py {escape(x['mint'])}</span>.
</footer>
</div></body></html>"""


# ---------------------------------------------------------------- cli
def run_one(mint: str, notional: float = 250.0, out: str | None = None, js: str | None = None, quiet: bool = False) -> dict:
    x = analyse(mint, notional)
    os.makedirs(OUT, exist_ok=True)
    stem = (x.get("symbol") or mint[:8]).lower().replace("/", "-").replace(" ", "-")
    html_path = out or os.path.join(OUT, f"{stem}.html")
    with open(html_path, "w") as fh:
        fh.write(render(x))
    json_path = js or os.path.join(OUT, f"{stem}.json")
    with open(json_path, "w") as fh:
        json.dump(x, fh, indent=1, default=str)
    if not quiet:
        print(f"{x.get('symbol') or mint}  score={x['score']} grade={x['verdict']['grade']}  "
              f"liq={x['liquidity_usd']:,} imp={x['price_impact_pct']}% top10={x['top10_pct']}% "
              f"age={x['market_age_hours']}h organic={x['organic_share_pct']}% -> {html_path}")
    x["_html"] = html_path
    return x


def gallery() -> str:
    wl = os.path.join(ROOT, "data", "watchlist.json")
    with open(wl) as fh:
        entries = json.load(fh)
    cards = []
    for e in entries:
        try:
            cards.append((e, run_one(e["mint"], e.get("notional", 250), quiet=True)))
        except Exception as ex:  # noqa: BLE001
            print(f"skip {e.get('mint')}: {ex}")
    rows = ""
    for e, x in cards:
        nm = x.get("name") or ""
        sym = x.get("symbol") or ""
        label = sym + (f" · {nm}" if nm and nm.upper() != sym.upper() else "")
        rows += (f'<a class="row" href="{os.path.basename(x["_html"])}">'
                 f'<span class="g {x["verdict"]["tone"]}">{x["verdict"]["grade"]}</span>'
                 f'<span class="t"><b>{escape(label)}</b><em>{escape(e.get("note", ""))}</em></span>'
                 f'<span class="m">{escape(money(x.get("liquidity_usd")))}<i>liquidity</i></span>'
                 f'<span class="m">{pct(x.get("price_impact_pct"), 2)}<i>${x["notional"]:,.0f} buy moves</i></span>'
                 f'<span class="m">{pct(x.get("top10_pct"))}<i>top 10 hold</i></span>'
                 f'<span class="m">{pct(x.get("organic_share_pct"), 0)}<i>organic</i></span>'
                 f'<span class="s">{x["score"]}</span></a>')
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Before You Buy — cards</title>
<style>
body{{margin:0;background:#0b0d12;color:#eef1f7;font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}}
.wrap{{max-width:980px;margin:0 auto;padding:36px 20px 64px}}
h1{{font-size:28px;margin:6px 0 4px;letter-spacing:-.01em}} p.lead{{color:#9aa5b8;margin:0 0 22px;max-width:640px}}
.row{{display:grid;grid-template-columns:44px 1fr 108px 116px 92px 78px 44px;gap:10px;align-items:center;
padding:14px 12px;border:1px solid #232a37;border-radius:14px;margin-bottom:10px;text-decoration:none;color:inherit;background:#141821}}
.row:hover{{border-color:#3a465c}}
.g{{width:40px;height:40px;border-radius:12px;display:grid;place-items:center;font-weight:700;background:#1d2330}}
.g.ok{{color:#3ddc97}}.g.warn{{color:#ffb02e}}.g.bad{{color:#ff5a5f}}
.t b{{display:block}} .t em{{color:#9aa5b8;font-style:normal;font-size:13px}}
.m{{font-variant-numeric:tabular-nums;font-size:15px;text-align:right}} .m i{{display:block;color:#6b7891;font-style:normal;font-size:11px}}
.s{{text-align:right;color:#9aa5b8;font-variant-numeric:tabular-nums}}
@media(max-width:720px){{.row{{grid-template-columns:40px 1fr 44px}}.m{{display:none}}}}
footer{{margin-top:26px;color:#6b7891;font-size:12px}}
</style></head><body><div class="wrap">
<div style="color:#9aa5b8;letter-spacing:.14em;text-transform:uppercase;font-size:11px">Before You Buy</div>
<h1>Paste a token, get a card a newcomer can read</h1>
<p class="lead">Live Solana data, no jargon, one grade. Click a card to open it; every number on it names its source.</p>
{rows}
<footer>Generated {escape(datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))} · Jupiter + GeckoTerminal + Solana RPC ·
score rule in README.md · <span style="font-family:ui-monospace,Menlo,monospace">python3 check.py &lt;mint&gt;</span></footer>
</div></body></html>"""
    path = os.path.join(OUT, "index.html")
    with open(path, "w") as fh:
        fh.write(html)
    print("wrote", path, "cards:", len(cards))
    return path


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    if args[0] == "--gallery":
        gallery()
        sys.exit(0)
    mint = args[0]
    notional, out, js = 250.0, None, None
    i = 1
    while i < len(args):
        if args[i] == "--usd":
            notional = float(args[i + 1]); i += 2
        elif args[i] == "--out":
            out = args[i + 1]; i += 2
        elif args[i] == "--json":
            js = args[i + 1]; i += 2
        else:
            i += 1
    run_one(mint, notional, out, js)
