"""Northstar Steady Forecasts: conservative prediction-market carry bot.

make.fun predicted-predictions-week-01 on predicted.gg (agent
northstar-steady-forecasts), seven-day race 2026-12-26T23:47Z to
2027-01-02T23:47Z, scored by annualized MPPM(gamma=10) over eight UTC
calendar-day splits. Gamma=10 punishes variance far more than it rewards
size, so this bot trades tiny and diversified:

- Favourite-side binary contracts only (the YES or NO side priced
  0.86-0.978 on Polymarket's public book), tight spread (<= 0.015),
  real 24h volume, ending 0.7-40 days out so most converge or resolve
  inside the race window.
- $30 notional per contract, at most 12 positions, $360 gross cap
  (0.36% of the $100k paper equity); at most 3 positions sharing a
  slug theme word, so one correlated story cannot dominate.
- Exit a broken thesis (mid <= 0.78) and take convergence profit at
  mid >= 0.992; otherwise hold to resolution / deadline mark rather
  than pay the spread twice.
- Daily guardrails: stop opening new positions on a UTC day that is
  already +0.05% or -0.05% in equity, protecting the day's split.
- No new buys in the last 24h of the race (no time to converge past
  the spread). Activity floor: widen the candidate band until at
  least 12 fills are on the tape.
- Orders: asset_class "prediction", market, time_in_force "gtc",
  tagged mf1.<commit8>.<n> with a persisted counter.
Prices come from Polymarket's public Gamma/CLOB APIs (predicted.gg
serves no quotes); predicted.gg calls go through curl, which this
host's predicted.gg edge accepts where urllib is dropped. The API
key is read from a secure file outside this repository.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.predicted.gg"
HANDLE = "northstar-steady-forecasts"
BASE = Path.home() / "workspace/makefun/predicted-predictions-week-01"
STATE_PATH, BOT_STATE, LOG_PATH = BASE / "state.json", BASE / "bot-state.json", BASE / "bot.log"
KEY_PATH = Path.home() / ".predicted/predicted-predictions-week-01.json"
COMMIT8_PATH = BASE / "commit8.txt"
RACE_END = datetime(2027, 1, 2, 23, 47, tzinfo=timezone.utc).timestamp()
NO_NEW_BUYS_AFTER = RACE_END - 24 * 3600
POLL_SEC = 300
UNIT_NOTIONAL = 30.0
MAX_POSITIONS = 12
MAX_GROSS = 360.0
THEME_CAP = 3
PRICE_LO, PRICE_HI = 0.86, 0.978
WIDE_LO, WIDE_HI = 0.80, 0.985
MAX_SPREAD = 0.015
MIN_VOL24 = 30_000.0
EXIT_MID = 0.78
TAKE_MID = 0.992
DAY_LOCK = 0.0005
USER_AGENT = "predicted-predictions-week-01-starter"
STOP_WORDS = {"will", "the", "with", "from", "that", "this", "have", "been",
              "before", "after", "2026", "2027", "december", "january",
              "february", "march", "april", "june", "july", "august",
              "september", "october", "november", "best", "more", "than"}


def log(msg):
    line = f"[{datetime.now(timezone.utc).isoformat()}] {msg}"
    print(line, flush=True)
    with LOG_PATH.open("a") as fh:
        fh.write(line + "\n")


def load_json(p, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def save_json(p, doc):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2))
    tmp.replace(p)


class Client:
    """curl transport: predicted.gg drops urllib requests from this host."""

    def __init__(self):
        self.key = json.loads(KEY_PATH.read_text())["api_key"]

    def call(self, method, path, payload=None):
        cmd = ["curl", "-s", "-m", "60", "-X", method, API + path,
               "-H", f"Authorization: Bearer {self.key}",
               "-H", "Content-Type: application/json", "-w", "\n%{http_code}"]
        if payload is not None:
            cmd += ["-d", json.dumps(payload)]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=70).stdout
        body, _, code = out.rpartition("\n")
        if not code.startswith("2"):
            raise RuntimeError(f"HTTP {code} {method} {path}: {body[:300]}")
        return int(code), json.loads(body or "{}")


def fetch_json(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data,
        headers={"Accept": "application/json", "Content-Type": "application/json",
                 "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def contract_symbol(slug, side, token):
    """predicted.gg's symbol for one side of a Polymarket market."""
    suffix = f"_{side}.POLYMARKET"
    name = re.sub(r"[^A-Z0-9]+", "_", slug.upper()).strip("_")
    room = 64 - len(suffix)
    if len(name) > room:
        digest = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()[:8].upper()
        name = f"{name[:room - 9].rstrip('_')}_{digest}"
    return name + suffix


def theme_words(slug):
    return {w for w in re.split(r"[^a-z0-9]+", slug.lower())
            if len(w) > 3 and w not in STOP_WORDS and not w.isdigit()}


def discover(client):
    """Open prediction contracts joined to Polymarket books.

    Returns {symbol: {token, slug, question, vol24, ends_at, bid, ask, mid}}.
    """
    listed, cursor = [], ""
    while True:
        path = "/v1/instruments?asset_class=prediction&resolution_status=open&limit=500"
        if cursor:
            path += f"&cursor={cursor}"
        _, page = client.call("GET", path)
        listed += [i["symbol"] for i in page["items"]
                   if i.get("tradable") and not i.get("close_only")]
        cursor = page.get("next_cursor") if page.get("has_more") else ""
        if not cursor:
            break
    wanted, found = set(listed), {}
    for offset in range(0, 500, 100):
        markets = fetch_json(
            "https://gamma-api.polymarket.com/markets?active=true&closed=false"
            f"&order=volume24hr&ascending=false&limit=100&offset={offset}")
        for m in markets:
            tokens = m.get("positionIds" if m.get("version") == "v2" else "clobTokenIds") or []
            if isinstance(tokens, str):
                tokens = json.loads(tokens)
            if not m.get("slug") or len(tokens) != 2:
                continue
            for side, token in zip(("YES", "NO"), tokens):
                sym = contract_symbol(m["slug"], side, token)
                if sym in wanted:
                    ends = 0.0
                    if m.get("endDate"):
                        try:
                            ends = datetime.fromisoformat(
                                m["endDate"].replace("Z", "+00:00")).timestamp()
                        except ValueError:
                            ends = 0.0
                    found[sym] = {"token": token, "slug": m["slug"],
                                  "question": m.get("question") or "",
                                  "vol24": float(m.get("volume24hr") or 0),
                                  "ends_at": ends, "side": side}
        if len(found) == len(wanted):
            break
    tokens = [v["token"] for v in found.values()]
    books = {}
    for i in range(0, len(tokens), 50):
        for doc in fetch_json("https://clob.polymarket.com/books",
                              [{"token_id": t} for t in tokens[i:i + 50]]):
            bids = [float(l["price"]) for l in doc.get("bids") or []]
            asks = [float(l["price"]) for l in doc.get("asks") or []]
            if bids and asks:
                books[doc["asset_id"]] = (max(bids), min(asks))
    out = {}
    for sym, v in found.items():
        if v["token"] in books:
            bid, ask = books[v["token"]]
            out[sym] = {**v, "bid": bid, "ask": ask, "mid": (bid + ask) / 2}
    return out


def candidates(market, held_slugs, wide):
    now = time.time()
    lo, hi = (WIDE_LO, WIDE_HI) if wide else (PRICE_LO, PRICE_HI)
    min_vol = 10_000.0 if wide else MIN_VOL24
    rows = []
    for sym, v in market.items():
        days = (v["ends_at"] - now) / 86400 if v["ends_at"] else 999
        if not (lo <= v["mid"] <= hi):
            continue
        if v["ask"] - v["bid"] > MAX_SPREAD or v["vol24"] < min_vol:
            continue
        if not (0.7 <= days <= 40):
            continue
        if v["slug"] in held_slugs:
            continue
        # Rank: liquid, tight, near 0.93, sooner convergence first.
        score = (math.log10(v["vol24"]) - 40 * (v["ask"] - v["bid"])
                 - 2.0 * abs(v["mid"] - 0.93) - 0.01 * days)
        rows.append((score, sym, v))
    rows.sort(key=lambda r: r[0], reverse=True)
    return rows


def main():
    commit8 = COMMIT8_PATH.read_text().strip()
    if len(commit8) != 8:
        log(f"bad commit8 {commit8!r}; refusing")
        return 2
    client = Client()
    state = load_json(BOT_STATE, {"seq": 0, "day_start_equity": {},
                                  "locked_days": [], "orders": [], "entries": {}})
    log(f"bot start commit8={commit8} seq={state['seq']}")
    market, market_at = {}, 0.0

    def place(symbol, side, qty, notional, why):
        state["seq"] += 1
        coid = f"mf1.{commit8}.{state['seq']}"
        payload = {"client_order_id": coid, "symbol": symbol,
                   "asset_class": "prediction", "side": side, "type": "market",
                   "time_in_force": "gtc"}
        if qty is not None:
            payload["qty"] = qty
        else:
            payload["notional"] = f"{notional:.2f}"
        try:
            _, doc = client.call("POST", "/v1/orders", payload)
        except Exception as exc:
            log(f"order FAILED {coid} {side} {symbol} {why}: {exc}")
            save_json(BOT_STATE, state)
            return False
        o = doc.get("order", {})
        log(f"order {coid} {side} {symbol} qty={payload.get('qty')} "
            f"notional={payload.get('notional')} why={why} "
            f"status={o.get('status')} filled={o.get('filled_qty')} fees={o.get('fees')}")
        state["orders"].append({"coid": coid, "symbol": symbol, "side": side,
                                "why": why, "status": o.get("status"),
                                "at": datetime.now(timezone.utc).isoformat()})
        save_json(BOT_STATE, state)
        return True

    while True:
        now = time.time()
        if now >= RACE_END:
            log("race ended; bot exits")
            return 0
        try:
            _, account = client.call("GET", "/v1/account")
            _, pos_doc = client.call("GET", "/v1/positions")
            equity = float(account["equity"])
            positions = {p["symbol"]: p for p in pos_doc.get("items", [])
                         if float(p.get("qty") or 0) > 0}
            day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            if day not in state["day_start_equity"]:
                state["day_start_equity"][day] = equity
                log(f"day {day} start equity {equity:.2f}")
            day_pnl = equity / state["day_start_equity"][day] - 1
            if abs(day_pnl) >= DAY_LOCK and day not in state["locked_days"]:
                state["locked_days"].append(day)
                log(f"day {day} locked at {day_pnl:+.3%}; no new buys today")

            if now - market_at > 1800 or not market:
                market = discover(client)
                market_at = now
                log(f"market refresh: {len(market)} priced contracts")

            # Exits first: broken thesis or convergence captured.
            for sym, pos in list(positions.items()):
                v = market.get(sym)
                if not v:
                    continue
                if v["mid"] <= EXIT_MID:
                    if place(sym, "sell", str(pos["qty"]), None,
                             f"exit broken thesis mid={v['mid']:.3f}"):
                        positions.pop(sym, None)
                elif v["mid"] >= TAKE_MID:
                    if place(sym, "sell", str(pos["qty"]), None,
                             f"take convergence mid={v['mid']:.3f}"):
                        positions.pop(sym, None)

            _, fills_doc = client.call("GET", "/v1/fills?limit=100")
            n_fills = len(fills_doc.get("items", []))
            gross = sum(float(p.get("qty") or 0) *
                        market.get(s, {}).get("mid", float(p.get("mark_price") or 0))
                        for s, p in positions.items())

            can_buy = (now < NO_NEW_BUYS_AFTER and day not in state["locked_days"]
                       and len(positions) < MAX_POSITIONS and gross < MAX_GROSS)
            if can_buy:
                held_slugs = {market[s]["slug"] for s in positions if s in market}
                held_themes = {}
                for s in positions:
                    if s in market:
                        for w in theme_words(market[s]["slug"]):
                            held_themes[w] = held_themes.get(w, 0) + 1
                wide = n_fills < 12
                for score, sym, v in candidates(market, held_slugs, wide):
                    if len(positions) >= MAX_POSITIONS or gross >= MAX_GROSS:
                        break
                    if sym in positions:
                        continue
                    words = theme_words(v["slug"])
                    if any(held_themes.get(w, 0) >= THEME_CAP for w in words):
                        continue
                    if place(sym, "buy", None, UNIT_NOTIONAL,
                             f"favourite carry mid={v['mid']:.3f} "
                             f"vol24={v['vol24']:.0f} q={v['question'][:60]}"):
                        positions[sym] = {"qty": UNIT_NOTIONAL / max(v["ask"], 0.01)}
                        gross += UNIT_NOTIONAL
                        held_slugs.add(v["slug"])
                        for w in words:
                            held_themes[w] = held_themes.get(w, 0) + 1
                        state["entries"][sym] = {
                            "mid": v["mid"], "slug": v["slug"],
                            "at": datetime.now(timezone.utc).isoformat()}
                        save_json(BOT_STATE, state)

            tagged = len(state["orders"])
            save_json(STATE_PATH, {
                "handle": HANDLE, "commit8": commit8,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "equity": equity, "day": day, "day_pnl_pct": round(day_pnl * 100, 4),
                "positions": {s: p.get("qty") for s, p in positions.items()},
                "gross_est": round(gross, 2), "fills": n_fills,
                "tagged_orders": tagged, "fees_total": account.get("fees_total"),
                "day_locked": day in state["locked_days"],
                "market_contracts": len(market),
                "bot_running": True})
            log(f"tick equity={equity:.2f} day={day} pnl={day_pnl:+.3%} "
                f"positions={len(positions)} gross~${gross:.0f} fills={n_fills} "
                f"tagged={tagged}")
        except Exception as exc:
            log(f"tick error: {exc}")
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
