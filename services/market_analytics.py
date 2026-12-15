"""Real Multi-Source Market & Quantitative Technical Analysis Engine (Crypto, Stocks, Indices, Commodities, FX)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import io
import math
import re
from typing import Optional

import httpx
from PIL import Image, ImageDraw, ImageFont

_HTTP = httpx.Client(
    timeout=8.0,
    follow_redirects=True,
    limits=httpx.Limits(max_connections=25, max_keepalive_connections=12),
)
_POOL = ThreadPoolExecutor(max_workers=6)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

# Known reliable zero-key mappings (checked before dynamic CoinGecko / Yahoo Finance search)
_CRYPTO_ALIASES = {
    "ton": {"cg_id": "the-open-network", "binance": ["GRAMUSDT", "TONUSDT"], "yahoo": "TON11419-USD", "label": "GRAM (formerly TON)"},
    "toncoin": {"cg_id": "the-open-network", "binance": ["GRAMUSDT", "TONUSDT"], "yahoo": "TON11419-USD", "label": "GRAM (formerly TON)"},
    "gram": {"cg_id": "the-open-network", "binance": ["GRAMUSDT", "TONUSDT"], "yahoo": "TON11419-USD", "label": "GRAM (formerly TON)"},
    "btc": {"cg_id": "bitcoin", "binance": ["BTCUSDT"], "yahoo": "BTC-USD", "label": "Bitcoin (BTC)"},
    "bitcoin": {"cg_id": "bitcoin", "binance": ["BTCUSDT"], "yahoo": "BTC-USD", "label": "Bitcoin (BTC)"},
    "eth": {"cg_id": "ethereum", "binance": ["ETHUSDT"], "yahoo": "ETH-USD", "label": "Ethereum (ETH)"},
    "ethereum": {"cg_id": "ethereum", "binance": ["ETHUSDT"], "yahoo": "ETH-USD", "label": "Ethereum (ETH)"},
    "sol": {"cg_id": "solana", "binance": ["SOLUSDT"], "yahoo": "SOL-USD", "label": "Solana (SOL)"},
    "solana": {"cg_id": "solana", "binance": ["SOLUSDT"], "yahoo": "SOL-USD", "label": "Solana (SOL)"},
    "bnb": {"cg_id": "binancecoin", "binance": ["BNBUSDT"], "yahoo": "BNB-USD", "label": "BNB"},
    "xrp": {"cg_id": "ripple", "binance": ["XRPUSDT"], "yahoo": "XRP-USD", "label": "XRP"},
    "doge": {"cg_id": "dogecoin", "binance": ["DOGEUSDT"], "yahoo": "DOGE-USD", "label": "Dogecoin (DOGE)"},
    "dogecoin": {"cg_id": "dogecoin", "binance": ["DOGEUSDT"], "yahoo": "DOGE-USD", "label": "Dogecoin (DOGE)"},
    "not": {"cg_id": "notcoin", "binance": ["NOTUSDT"], "yahoo": "NOT-USD", "label": "Notcoin (NOT)"},
    "notcoin": {"cg_id": "notcoin", "binance": ["NOTUSDT"], "yahoo": "NOT-USD", "label": "Notcoin (NOT)"},
    "pepe": {"cg_id": "pepe", "binance": ["PEPEUSDT"], "yahoo": "PEPE24478-USD", "label": "Pepe (PEPE)"},
    "sui": {"cg_id": "sui", "binance": ["SUIUSDT"], "yahoo": "SUI20947-USD", "label": "Sui (SUI)"},
    "ada": {"cg_id": "cardano", "binance": ["ADAUSDT"], "yahoo": "ADA-USD", "label": "Cardano (ADA)"},
    "avax": {"cg_id": "avalanche-2", "binance": ["AVAXUSDT"], "yahoo": "AVAX-USD", "label": "Avalanche (AVAX)"},
    "trx": {"cg_id": "tron", "binance": ["TRXUSDT"], "yahoo": "TRX-USD", "label": "TRON (TRX)"},
}

_EQUITY_ALIASES = {
    "nifty": {"yahoo": "^NSEI", "label": "NIFTY 50"},
    "nifty50": {"yahoo": "^NSEI", "label": "NIFTY 50"},
    "sensex": {"yahoo": "^BSESN", "label": "BSE SENSEX"},
    "banknifty": {"yahoo": "^NSEBANK", "label": "NIFTY Bank"},
    "gold": {"yahoo": "GC=F", "label": "Gold Futures (COMEX)"},
    "xau": {"yahoo": "GC=F", "label": "Gold Spot/Futures"},
    "silver": {"yahoo": "SI=F", "label": "Silver Futures (COMEX)"},
    "xag": {"yahoo": "SI=F", "label": "Silver Spot/Futures"},
    "usdinr": {"yahoo": "USDINR=X", "label": "USD / INR"},
    "eurusd": {"yahoo": "EURUSD=X", "label": "EUR / USD"},
    "sp500": {"yahoo": "^GSPC", "label": "S&P 500"},
    "spx": {"yahoo": "^GSPC", "label": "S&P 500"},
    "nasdaq": {"yahoo": "^IXIC", "label": "NASDAQ Composite"},
    "aapl": {"yahoo": "AAPL", "label": "Apple Inc. (AAPL)"},
    "apple": {"yahoo": "AAPL", "label": "Apple Inc. (AAPL)"},
    "nvda": {"yahoo": "NVDA", "label": "NVIDIA Corp. (NVDA)"},
    "nvidia": {"yahoo": "NVDA", "label": "NVIDIA Corp. (NVDA)"},
    "tsla": {"yahoo": "TSLA", "label": "Tesla Inc. (TSLA)"},
    "tesla": {"yahoo": "TSLA", "label": "Tesla Inc. (TSLA)"},
    "msft": {"yahoo": "MSFT", "label": "Microsoft (MSFT)"},
    "googl": {"yahoo": "GOOGL", "label": "Alphabet (GOOGL)"},
    "amzn": {"yahoo": "AMZN", "label": "Amazon (AMZN)"},
    "meta": {"yahoo": "META", "label": "Meta Platforms (META)"},
    "reliance": {"yahoo": "RELIANCE.NS", "label": "Reliance Industries (NSE)"},
    "tcs": {"yahoo": "TCS.NS", "label": "TCS (NSE)"},
    "infy": {"yahoo": "INFY.NS", "label": "Infosys (NSE)"},
    "hdfcbank": {"yahoo": "HDFCBANK.NS", "label": "HDFC Bank (NSE)"},
}

_MARKET_QUERY_RE = re.compile(
    r"\b("
    r"technical\s*(?:read|analysis|chart|levels?|indicators?)?|analytic\s*chart|price\s*chart|candlestick|"
    r"support|resistance|pivot|rsi|macd|adx|bollinger|moving\s*average|sma|ema|stoch|kdj|"
    r"toncoin|ton|gram|btc|bitcoin|eth|ethereum|sol|solana|doge|notcoin|pepe|sui|bnb|xrp|ada|avax|"
    r"nifty|sensex|banknifty|gold|silver|usdinr|sp500|nasdaq|aapl|nvda|tsla|msft|reliance|tcs|"
    r"coin|token|crypto|stock|share\s*price|ticker|perp|funding|open\s*interest"
    r")\b",
    re.I,
)

_CHART_WANT_RE = re.compile(
    r"\b(chart|graph|candlestick|plot|visual|diagram|analytic\s*chart|technical\s*chart)\b",
    re.I,
)
_QUOTE_REQUEST_RE = re.compile(r"\b(?:price|rate|rates|quote|value|worth|kitna|bhav)\b", re.I)
_NON_QUOTE_MARKET_RE = re.compile(
    r"\b(?:technical|analysis|chart|graph|support|resistance|pivot|rsi|macd|adx|bollinger|"
    r"news|updates?|release|announcement|explain|analy[sz]e|compare|why|"
    r"which\s+(?:city|location)|what\s+(?:city|location))\b",
    re.I,
)

_STOP_WORDS = {
    "give", "me", "the", "a", "an", "for", "on", "of", "in", "to", "with", "about",
    "check", "analyze", "analysis", "analytic", "technical", "read", "chart", "price",
    "rates", "rate", "today", "now", "live", "current", "latest", "market", "full",
    "data", "legal", "real", "levels", "support", "resistance", "please", "kizora",
    "batao", "karo", "kro", "akro", "iska", "uska", "walt", "crypto", "coin", "token",
    "stock", "share", "can", "you", "show", "send", "make", "create", "build", "and",
    "or", "is", "are", "how", "much", "what", "tell",
}


def needs_market_analysis(query: str, history: list | None = None) -> bool:
    q = (query or "").strip()
    if len(q) < 3:
        return False
    if _MARKET_QUERY_RE.search(q):
        return True
    if is_market_quote_request(q, history=history):
        return True
    if _CHART_WANT_RE.search(q) and history:
        recent_txt = " ".join(str(m.get("content", "")) for m in history[-4:])
        return bool(_MARKET_QUERY_RE.search(recent_txt))
    return False


def _latest_user_turn_has_market_asset(history: list | None) -> bool:
    if not history:
        return False
    asset_tokens = set(_CRYPTO_ALIASES) | set(_EQUITY_ALIASES)
    for turn in reversed(history):
        if not isinstance(turn, dict) or turn.get("role") != "user":
            continue
        content = str(turn.get("content") or "")
        tokens = re.findall(r"[A-Za-z0-9^.=]+", content.lower())
        return any(token in asset_tokens for token in tokens)
    return False


def is_market_quote_request(query: str, history: list | None = None) -> bool:
    """Identify short, direct asset-price questions suitable for deterministic quote replies."""
    tokens = re.findall(r"[A-Za-z0-9^.=]+", (query or "").lower())
    asset_tokens = set(_CRYPTO_ALIASES) | set(_EQUITY_ALIASES)
    if _NON_QUOTE_MARKET_RE.search(query or ""):
        return False
    has_current_asset = any(token in asset_tokens for token in tokens)
    if not has_current_asset:
        return bool(
            _QUOTE_REQUEST_RE.search(query or "")
            and _latest_user_turn_has_market_asset(history)
        )
    if _QUOTE_REQUEST_RE.search(query or ""):
        return True

    substantive = [token for token in tokens if token not in _STOP_WORDS]
    return len(substantive) == 1 and substantive[0] in asset_tokens


def wants_chart_image(query: str) -> bool:
    return bool(_CHART_WANT_RE.search(query or ""))


def _extract_asset_candidate(query: str, history: list | None = None) -> tuple[str, str]:
    """Return (kind: 'crypto'|'equity'|'auto', keyword_or_symbol)."""
    q = (query or "").strip()

    # Check explicit $TICKER
    m_dollar = re.search(r"\$([A-Za-z][A-Za-z0-9]{1,10})\b", q)
    if m_dollar:
        sym = m_dollar.group(1).lower()
        if sym in _CRYPTO_ALIASES:
            return "crypto", sym
        if sym in _EQUITY_ALIASES:
            return "equity", sym
        return "auto", sym.upper()

    # Check known crypto / equity aliases in query
    tokens = re.findall(r"[A-Za-z0-9^.=]+", q.lower())
    for tok in tokens:
        if tok in _CRYPTO_ALIASES:
            return "crypto", tok
        if tok in _EQUITY_ALIASES:
            return "equity", tok

    # Check uppercase tickers in original query (2-6 uppercase chars, e.g. AAPL, INFY, SUI)
    for up in re.findall(r"\b([A-Z]{2,6}(?:\.NS|\.BO)?)\b", q):
        ul = up.lower()
        if ul not in _STOP_WORDS:
            return "auto", up

    # Fallback: look back at recent conversation history for short prompts like "give analytic chart"
    if history:
        for msg in reversed(history[-6:]):
            txt = str(msg.get("content", ""))
            for tok in re.findall(r"[A-Za-z0-9^.=]+", txt.lower()):
                if tok in _CRYPTO_ALIASES:
                    return "crypto", tok
                if tok in _EQUITY_ALIASES:
                    return "equity", tok

    # Remaining non-stopword candidate
    for tok in tokens:
        if len(tok) >= 2 and tok not in _STOP_WORDS and not tok.isdigit():
            return "auto", tok
    return "", ""


def _fmt_price(val: float | None, symbol: str = "$") -> str:
    if val is None or not math.isfinite(val):
        return "N/A"
    av = abs(val)
    if av >= 1000:
        return f"{symbol}{val:,.2f}"
    if av >= 10:
        return f"{symbol}{val:,.2f}"
    if av >= 0.5:
        return f"{symbol}{val:.4f}".rstrip("0").rstrip(".") if symbol == "$" else f"{symbol}{val:.2f}"
    return f"{symbol}{val:.6f}".rstrip("0").rstrip(".")


def _get_usd_inr_rate() -> tuple[float | None, str]:
    try:
        r = _HTTP.get("https://api.frankfurter.dev/v1/latest?from=USD&to=INR", timeout=3.5)
        if r.status_code != 200:
            r = _HTTP.get("https://api.frankfurter.app/latest?from=USD&to=INR", timeout=3.5)
        if r.status_code == 200:
            j = r.json()
            rate = (j.get("rates") or {}).get("INR")
            if isinstance(rate, (int, float)) and rate > 0:
                return float(rate), str(j.get("date") or "")
    except Exception:
        pass
    return None, ""


def _resolve_coingecko_id(query_sym: str) -> str:
    if query_sym.lower() in _CRYPTO_ALIASES:
        return _CRYPTO_ALIASES[query_sym.lower()]["cg_id"]
    try:
        r = _HTTP.get("https://api.coingecko.com/api/v3/search", params={"query": query_sym}, timeout=4.5)
        if r.status_code == 200:
            coins = (r.json() or {}).get("coins") or []
            ql = query_sym.lower()
            for c in coins:
                if (c.get("symbol") or "").lower() == ql or (c.get("id") or "").lower() == ql:
                    return str(c["id"])
            if coins:
                return str(coins[0]["id"])
    except Exception:
        pass
    return ""


def _fetch_binance_klines(symbols: list[str], ref_usd: float | None = None) -> tuple[list[dict], str]:
    for sym in symbols:
        try:
            r = _HTTP.get(
                "https://data-api.binance.vision/api/v3/klines",
                params={"symbol": sym, "interval": "1d", "limit": 120},
                timeout=4.5,
            )
            if r.status_code != 200:
                continue
            raw = r.json()
            if not isinstance(raw, list) or len(raw) < 20:
                continue
            last_close = float(raw[-1][4])
            # Protect against deprecated/migrated pairs whose price diverges >25% from live CoinGecko spot
            if ref_usd and ref_usd > 0 and abs(last_close - ref_usd) / ref_usd > 0.25:
                continue
            candles = []
            for k in raw:
                candles.append({
                    "ts": int(k[0]) // 1000,
                    "open": float(k[1]),
                    "high": float(k[2]),
                    "low": float(k[3]),
                    "close": float(k[4]),
                    "volume": float(k[5]),
                    "quote_volume": float(k[7]),
                })
            return candles, f"Binance Spot ({sym})"
        except Exception:
            continue
    return [], ""


def _fetch_coingecko_candles(cg_id: str) -> tuple[list[dict], str]:
    try:
        r_chart = _HTTP.get(
            f"https://api.coingecko.com/api/v3/coins/{cg_id}/market_chart",
            params={"vs_currency": "usd", "days": 90, "interval": "daily"},
            timeout=5.0,
        )
        r_ohlc = _HTTP.get(
            f"https://api.coingecko.com/api/v3/coins/{cg_id}/ohlc",
            params={"vs_currency": "usd", "days": 90},
            timeout=5.0,
        )
        vol_map: dict[int, float] = {}
        prices = []
        if r_chart.status_code == 200:
            mc = r_chart.json() or {}
            prices = mc.get("prices") or []
            for ts_ms, v in mc.get("total_volumes") or []:
                day_key = int(ts_ms // 86_400_000)
                vol_map[day_key] = float(v)

        candles: list[dict] = []
        if r_ohlc.status_code == 200 and isinstance(r_ohlc.json(), list) and len(r_ohlc.json()) >= 10:
            for row in r_ohlc.json():
                ts_ms, o, h, l, c = row
                day_key = int(ts_ms // 86_400_000)
                candles.append({
                    "ts": int(ts_ms // 1000),
                    "open": float(o),
                    "high": float(h),
                    "low": float(l),
                    "close": float(c),
                    "volume": vol_map.get(day_key, 0.0),
                    "quote_volume": vol_map.get(day_key, 0.0),
                })
            if candles:
                return candles, "CoinGecko 90d OHLC"

        if len(prices) >= 20:
            for idx, (ts_ms, p) in enumerate(prices):
                prev_p = float(prices[idx - 1][1]) if idx > 0 else float(p)
                cur_p = float(p)
                day_key = int(ts_ms // 86_400_000)
                candles.append({
                    "ts": int(ts_ms // 1000),
                    "open": prev_p,
                    "high": max(prev_p, cur_p),
                    "low": min(prev_p, cur_p),
                    "close": cur_p,
                    "volume": vol_map.get(day_key, 0.0),
                    "quote_volume": vol_map.get(day_key, 0.0),
                })
            return candles, "CoinGecko 90d Daily Close"
    except Exception:
        pass
    return [], ""


def _resolve_yahoo_symbol(query_sym: str) -> tuple[str, str]:
    ql = query_sym.lower()
    if ql in _EQUITY_ALIASES:
        it = _EQUITY_ALIASES[ql]
        return it["yahoo"], it["label"]
    try:
        r = _HTTP.get(
            "https://query1.finance.yahoo.com/v1/finance/search",
            params={"q": query_sym, "quotesCount": 4, "newsCount": 0},
            headers=_HEADERS,
            timeout=4.5,
        )
        if r.status_code == 200:
            quotes = (r.json() or {}).get("quotes") or []
            if quotes:
                q0 = quotes[0]
                return str(q0.get("symbol") or ""), str(q0.get("shortname") or q0.get("longname") or q0.get("symbol") or "")
    except Exception:
        pass
    return "", ""


def _fetch_yahoo_candles(yahoo_sym: str) -> tuple[dict, list[dict]]:
    try:
        r = _HTTP.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib_quote(yahoo_sym)}",
            params={"range": "1y", "interval": "1d"},
            headers=_HEADERS,
            timeout=5.5,
        )
        if r.status_code != 200:
            return {}, []
        res_list = ((r.json() or {}).get("chart") or {}).get("result") or []
        if not res_list:
            return {}, []
        res = res_list[0]
        meta = res.get("meta") or {}
        ts_list = res.get("timestamp") or []
        q0 = ((res.get("indicators") or {}).get("quote") or [{}])[0]
        opens = q0.get("open") or []
        highs = q0.get("high") or []
        lows = q0.get("low") or []
        closes = q0.get("close") or []
        vols = q0.get("volume") or []

        candles = []
        for i in range(len(ts_list)):
            c = closes[i] if i < len(closes) else None
            if c is None:
                continue
            o = opens[i] if i < len(opens) and opens[i] is not None else c
            h = highs[i] if i < len(highs) and highs[i] is not None else max(o, c)
            l = lows[i] if i < len(lows) and lows[i] is not None else min(o, c)
            v = vols[i] if i < len(vols) and vols[i] is not None else 0.0
            candles.append({
                "ts": int(ts_list[i]),
                "open": float(o),
                "high": float(h),
                "low": float(l),
                "close": float(c),
                "volume": float(v),
                "quote_volume": float(v) * float(c),
            })
        return meta, candles
    except Exception:
        return {}, []


def urllib_quote(s: str) -> str:
    import urllib.parse
    return urllib.parse.quote(str(s), safe="")


# ─────────────────────────────────────────────────────────────────────────────
# Pure-Python Quantitative Technical Indicator Calculations
# ─────────────────────────────────────────────────────────────────────────────

def _sma(vals: list[float], period: int) -> float | None:
    if len(vals) < period or period <= 0:
        return None
    return sum(vals[-period:]) / period


def _ema_series(vals: list[float], period: int) -> list[float]:
    if len(vals) < period or period <= 0:
        return []
    k = 2.0 / (period + 1.0)
    seed = sum(vals[:period]) / period
    out = [seed]
    for v in vals[period:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _rsi_wilder(closes: list[float], period: int = 14) -> tuple[float | None, list[float]]:
    if len(closes) < period + 2:
        return None, []
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(0.0, d) for d in deltas]
    losses = [max(0.0, -d) for d in deltas]
    avg_g = sum(gains[:period]) / period
    avg_l = sum(losses[:period]) / period
    rsi_vals: list[float] = []
    for i in range(period, len(deltas)):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
        if avg_l == 0:
            rsi_vals.append(100.0)
        else:
            rs = avg_g / avg_l
            rsi_vals.append(100.0 - (100.0 / (1.0 + rs)))
    return (rsi_vals[-1] if rsi_vals else None), rsi_vals


def _macd(closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9) -> dict:
    if len(closes) < slow + signal:
        return {}
    ema_fast = _ema_series(closes, fast)
    ema_slow = _ema_series(closes, slow)
    offset = slow - fast
    dif_series = [ema_fast[i + offset] - ema_slow[i] for i in range(len(ema_slow))]
    if len(dif_series) < signal:
        return {}
    dea_series = _ema_series(dif_series, signal)
    dea_offset = len(dif_series) - len(dea_series)
    hist_series = [dif_series[i + dea_offset] - dea_series[i] for i in range(len(dea_series))]
    dif = dif_series[-1]
    dea = dea_series[-1]
    hist = hist_series[-1]
    prev_hist = hist_series[-2] if len(hist_series) >= 2 else hist
    cross = "bullish_cross" if (prev_hist <= 0 < hist) else ("bearish_cross" if (prev_hist >= 0 > hist) else ("bullish" if dif > dea else "bearish"))
    return {"dif": dif, "dea": dea, "hist": hist, "cross": cross}


def _adx_wilder(candles: list[dict], period: int = 14) -> dict:
    if len(candles) < period * 2 + 2:
        return {}
    trs, pdms, mdms = [], [], []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i - 1]["close"]
        ph, pl = candles[i - 1]["high"], candles[i - 1]["low"]
        tr = max(h - l, abs(h - pc), abs(l - pc))
        up = h - ph
        dn = pl - l
        pdm = up if (up > dn and up > 0) else 0.0
        mdm = dn if (dn > up and dn > 0) else 0.0
        trs.append(tr)
        pdms.append(pdm)
        mdms.append(mdm)

    atr = sum(trs[:period])
    sm_p = sum(pdms[:period])
    sm_m = sum(mdms[:period])
    dx_list = []
    plus_di = 0.0
    minus_di = 0.0
    for i in range(period, len(trs)):
        atr = atr - (atr / period) + trs[i]
        sm_p = sm_p - (sm_p / period) + pdms[i]
        sm_m = sm_m - (sm_m / period) + mdms[i]
        if atr > 0:
            plus_di = 100.0 * (sm_p / atr)
            minus_di = 100.0 * (sm_m / atr)
            denom = plus_di + minus_di
            dx_list.append(100.0 * abs(plus_di - minus_di) / denom if denom > 0 else 0.0)

    if len(dx_list) < period:
        return {}
    adx = sum(dx_list[:period]) / period
    for dx in dx_list[period:]:
        adx = ((adx * (period - 1)) + dx) / period
    return {"adx": adx, "plus_di": plus_di, "minus_di": minus_di}


def _stoch_kdj(candles: list[dict], k_period: int = 14) -> dict:
    if len(candles) < k_period + 5:
        return {}
    raw_k = []
    for i in range(k_period - 1, len(candles)):
        win = candles[i - k_period + 1 : i + 1]
        hi = max(c["high"] for c in win)
        lo = min(c["low"] for c in win)
        cl = candles[i]["close"]
        raw_k.append(100.0 * (cl - lo) / (hi - lo) if hi > lo else 50.0)
    if len(raw_k) < 5:
        return {}
    k_smooth = [sum(raw_k[i - 2 : i + 1]) / 3.0 for i in range(2, len(raw_k))]
    d_smooth = [sum(k_smooth[i - 2 : i + 1]) / 3.0 for i in range(2, len(k_smooth))]
    k_val = k_smooth[-1]
    d_val = d_smooth[-1]

    # Classic 9-day KDJ
    k_9 = 50.0
    d_9 = 50.0
    for i in range(8, len(candles)):
        win = candles[i - 8 : i + 1]
        hi9 = max(c["high"] for c in win)
        lo9 = min(c["low"] for c in win)
        rsv = 100.0 * (candles[i]["close"] - lo9) / (hi9 - lo9) if hi9 > lo9 else 50.0
        k_9 = (2.0 / 3.0) * k_9 + (1.0 / 3.0) * rsv
        d_9 = (2.0 / 3.0) * d_9 + (1.0 / 3.0) * k_9
    j_9 = 3.0 * k_9 - 2.0 * d_9
    return {"stoch_k": k_val, "stoch_d": d_val, "kdj_k": k_9, "kdj_d": d_9, "kdj_j": j_9}


def _bollinger(closes: list[float], period: int = 20, num_std: float = 2.0) -> dict:
    if len(closes) < period:
        return {}
    win = closes[-period:]
    mid = sum(win) / period
    var = sum((x - mid) ** 2 for x in win) / period
    sd = math.sqrt(var)
    return {
        "upper": mid + num_std * sd,
        "mid": mid,
        "lower": mid - num_std * sd,
        "std": sd,
    }


def _pivots(prev_candle: dict) -> dict:
    h, l, c = prev_candle["high"], prev_candle["low"], prev_candle["close"]
    p = (h + l + c) / 3.0
    r1 = 2.0 * p - l
    s1 = 2.0 * p - h
    r2 = p + (h - l)
    s2 = p - (h - l)
    return {"p": p, "r1": r1, "r2": r2, "s1": s1, "s2": s2}


def compute_technical_indicators(candles: list[dict], live_price: float | None = None) -> dict:
    """Compute comprehensive daily technical analysis metrics from real OHLCV candles."""
    if not candles or len(candles) < 15:
        return {}
    closes = [float(c["close"]) for c in candles]
    spot = live_price if (live_price and live_price > 0) else closes[-1]

    ma_table = []
    for p in (5, 10, 20, 50, 200):
        ma = _sma(closes, p)
        if ma and ma > 0:
            diff_pct = ((spot - ma) / ma) * 100.0
            sig = "Bullish" if spot > ma else "Bearish"
            ma_table.append({"period": f"{p}d MA", "value": ma, "vs_price_pct": diff_pct, "signal": sig})

    rsi6, _ = _rsi_wilder(closes, 6)
    rsi14, rsi14_series = _rsi_wilder(closes, 14)
    rsi24, _ = _rsi_wilder(closes, 24)
    macd = _macd(closes)
    adx = _adx_wilder(candles, 14)
    stoch = _stoch_kdj(candles, 14)
    bb = _bollinger(closes, 20, 2.0)

    # Completed previous daily candle for classic daily pivot points
    pivot_src = candles[-2] if len(candles) >= 2 else candles[-1]
    pivots = _pivots(pivot_src)

    recent_30 = candles[-30:] if len(candles) >= 30 else candles
    recent_60 = candles[-60:] if len(candles) >= 60 else candles
    swing_low_30 = min(c["low"] for c in recent_30)
    swing_high_30 = max(c["high"] for c in recent_30)
    swing_low_60 = min(c["low"] for c in recent_60)
    swing_high_60 = max(c["high"] for c in recent_60)

    vols = [float(c.get("volume") or 0.0) for c in candles]
    qvols = [float(c.get("quote_volume") or 0.0) for c in candles]
    vol_ratio_20 = None
    if len(vols) >= 22 and vols[-2] > 0:
        avg20_prev = sum(vols[-22:-2]) / 20.0
        if avg20_prev > 0:
            vol_ratio_20 = vols[-2] / avg20_prev
    elif len(vols) >= 21 and vols[-1] > 0:
        avg20 = sum(vols[-21:-1]) / 20.0
        if avg20 > 0:
            vol_ratio_20 = vols[-1] / avg20
    avg20_qvol = (sum(qvols[-21:-1]) / 20.0) if len(qvols) >= 21 else None

    # Derive crisp overall trend summary
    bearish_mas = sum(1 for row in ma_table if row["signal"] == "Bearish")
    adx_val = adx.get("adx")
    pdi = adx.get("plus_di")
    mdi = adx.get("minus_di")
    if adx_val and adx_val >= 25 and pdi is not None and mdi is not None:
        if mdi > pdi and bearish_mas >= max(1, len(ma_table) // 2):
            trend_label = "Strong Bearish"
        elif pdi > mdi and bearish_mas <= len(ma_table) // 2:
            trend_label = "Strong Bullish"
        else:
            trend_label = "Bearish" if bearish_mas > len(ma_table) / 2 else "Bullish"
    else:
        if bearish_mas == len(ma_table) and len(ma_table) > 0:
            trend_label = "Bearish"
        elif bearish_mas == 0 and len(ma_table) > 0:
            trend_label = "Bullish"
        else:
            trend_label = "Neutral / Mixed"

    return {
        "candles_count": len(candles),
        "latest_close": closes[-1],
        "spot": spot,
        "ma_table": ma_table,
        "trend": trend_label,
        "adx": adx,
        "rsi": {"rsi6": rsi6, "rsi14": rsi14, "rsi24": rsi24, "rsi14_series": rsi14_series[-45:]},
        "macd": macd,
        "stoch_kdj": stoch,
        "bollinger": bb,
        "pivots": pivots,
        "swing_low_30d": swing_low_30,
        "swing_high_30d": swing_high_30,
        "swing_low_60d": swing_low_60,
        "swing_high_60d": swing_high_60,
        "volume_ratio_20d": vol_ratio_20,
        "avg20_quote_volume": avg20_qvol,
    }


def analyze_market_asset(query: str, history: list | None = None, include_chart: bool = False) -> dict:
    """Fetch verified multi-source live market data & full daily technical analysis for crypto, stocks, indices, commodities, or FX."""
    kind, token = _extract_asset_candidate(query, history=history)
    if not token:
        return {"ok": False, "error": "Could not identify an asset or ticker symbol from the query."}

    if not include_chart:
        include_chart = wants_chart_image(query)

    usd_inr_fut = _POOL.submit(_get_usd_inr_rate)
    sources_used: list[dict] = []
    candles: list[dict] = []
    candle_src = ""
    meta_out: dict = {}

    # Try crypto path first if crypto or auto
    cg_id = _resolve_coingecko_id(token) if kind in ("crypto", "auto") else ""
    if cg_id:
        try:
            r_cg = _HTTP.get(
                f"https://api.coingecko.com/api/v3/coins/{cg_id}",
                params={"localization": "false", "tickers": "true", "market_data": "true", "community_data": "false", "developer_data": "false"},
                timeout=6.0,
            )
            if r_cg.status_code == 200:
                cg = r_cg.json() or {}
                md = cg.get("market_data") or {}
                cp = md.get("current_price") or {}
                price_usd = cp.get("usd")
                price_inr = cp.get("inr")
                sym_upper = str(cg.get("symbol") or token).upper()
                name = str(cg.get("name") or sym_upper)
                alias_info = _CRYPTO_ALIASES.get(token.lower(), {})

                # Candidate Binance USDT pairs
                bn_pairs = list(alias_info.get("binance") or [])
                if f"{sym_upper}USDT" not in bn_pairs:
                    bn_pairs.append(f"{sym_upper}USDT")

                candles, candle_src = _fetch_binance_klines(bn_pairs, ref_usd=price_usd)
                if not candles:
                    candles, candle_src = _fetch_coingecko_candles(cg_id)

                # Multi-exchange live spot quotes from CoinGecko tickers
                ex_quotes = []
                seen_ex = set()
                for tk in (cg.get("tickers") or []):
                    mkt = (tk.get("market") or {}).get("name") or ""
                    target = (tk.get("target") or "").upper()
                    last_val = tk.get("last")
                    if mkt and target in ("USDT", "USD", "USDC") and isinstance(last_val, (int, float)) and mkt not in seen_ex:
                        seen_ex.add(mkt)
                        ex_quotes.append({"exchange": mkt, "pair": f"{tk.get('base')}/{target}", "price_usd": float(last_val)})
                    if len(ex_quotes) >= 5:
                        break

                sources_used.append({"name": "CoinGecko Market Data", "url": f"https://www.coingecko.com/en/coins/{cg_id}"})
                if "Binance" in candle_src:
                    pair_clean = candle_src.split("(")[-1].rstrip(")")
                    sources_used.append({"name": candle_src, "url": f"https://www.binance.com/en/trade/{pair_clean}"})

                usd_inr, fx_date = usd_inr_fut.result(timeout=4.0)
                if not price_inr and price_usd and usd_inr:
                    price_inr = float(price_usd) * usd_inr
                if fx_date:
                    sources_used.append({"name": "Frankfurter FX", "url": "https://www.frankfurter.app"})

                meta_out = {
                    "ok": True,
                    "asset_type": "crypto",
                    "symbol": sym_upper,
                    "name": alias_info.get("label") or name,
                    "currency": "USD",
                    "price_usd": price_usd,
                    "price_inr": price_inr,
                    "usd_inr_rate": usd_inr,
                    "high_24h_usd": (md.get("high_24h") or {}).get("usd"),
                    "low_24h_usd": (md.get("low_24h") or {}).get("usd"),
                    "high_24h_inr": (md.get("high_24h") or {}).get("inr"),
                    "low_24h_inr": (md.get("low_24h") or {}).get("inr"),
                    "change_24h_pct": md.get("price_change_percentage_24h"),
                    "change_7d_pct": md.get("price_change_percentage_7d"),
                    "change_30d_pct": md.get("price_change_percentage_30d"),
                    "change_1y_pct": md.get("price_change_percentage_1y"),
                    "market_cap_usd": (md.get("market_cap") or {}).get("usd"),
                    "volume_24h_usd": (md.get("total_volume") or {}).get("usd"),
                    "exchange_quotes": ex_quotes,
                    "candle_source": candle_src,
                }
        except Exception:
            pass

    # Equity / Commodity / Index / FX via Yahoo Finance
    if not meta_out:
        ysym, ylabel = _resolve_yahoo_symbol(token)
        if ysym:
            ymeta, candles = _fetch_yahoo_candles(ysym)
            if ymeta and candles:
                usd_inr, _ = usd_inr_fut.result(timeout=4.0)
                ccy = str(ymeta.get("currency") or "USD").upper()
                cur_p = float(ymeta.get("regularMarketPrice") or candles[-1]["close"])
                prev_close = float(ymeta.get("chartPreviousClose") or candles[-2]["close"])
                chg_1d = ((cur_p - candles[-2]["close"]) / candles[-2]["close"] * 100.0) if len(candles) >= 2 and candles[-2]["close"] else None
                chg_7d = ((cur_p - candles[-6]["close"]) / candles[-6]["close"] * 100.0) if len(candles) >= 6 and candles[-6]["close"] else None
                chg_30d = ((cur_p - candles[-22]["close"]) / candles[-22]["close"] * 100.0) if len(candles) >= 22 and candles[-22]["close"] else None
                chg_1y = ((cur_p - prev_close) / prev_close * 100.0) if prev_close else None

                price_usd = cur_p if ccy == "USD" else (cur_p / usd_inr if ccy == "INR" and usd_inr else None)
                price_inr = cur_p if ccy == "INR" else (cur_p * usd_inr if ccy == "USD" and usd_inr else None)
                candle_src = f"Yahoo Finance ({ysym})"
                sources_used.append({"name": candle_src, "url": f"https://finance.yahoo.com/quote/{urllib_quote(ysym)}"})
                meta_out = {
                    "ok": True,
                    "asset_type": "market",
                    "symbol": ysym,
                    "name": ylabel or ymeta.get("shortName") or ysym,
                    "currency": ccy,
                    "price_native": cur_p,
                    "price_usd": price_usd,
                    "price_inr": price_inr,
                    "usd_inr_rate": usd_inr,
                    "high_24h": ymeta.get("regularMarketDayHigh") or candles[-1]["high"],
                    "low_24h": ymeta.get("regularMarketDayLow") or candles[-1]["low"],
                    "fifty_two_week_high": ymeta.get("fiftyTwoWeekHigh"),
                    "fifty_two_week_low": ymeta.get("fiftyTwoWeekLow"),
                    "change_24h_pct": chg_1d,
                    "change_7d_pct": chg_7d,
                    "change_30d_pct": chg_30d,
                    "change_1y_pct": chg_1y,
                    "volume_24h": candles[-1]["volume"],
                    "candle_source": candle_src,
                }

    if not meta_out:
        return {"ok": False, "error": f"No verified market data found for '{token}'."}

    tech = compute_technical_indicators(candles, live_price=(meta_out.get("price_native") or meta_out.get("price_usd")))
    meta_out["technicals"] = tech
    meta_out["sources"] = sources_used
    meta_out["as_of_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    meta_out["unconnected_account_note"] = (
        "Public spot, multi-exchange quotes & daily OHLCV indicators are verified above. "
        "Private exchange/broker account metrics (perp funding rate, open interest on private brokers like Walt, max leverage, or live user positions) "
        "are NOT accessible without an authenticated account API connection and must NOT be guessed."
    )

    if include_chart and candles and len(candles) >= 15:
        chart_bytes = render_technical_chart_png(meta_out, candles)
        if chart_bytes:
            meta_out["_chart_bytes"] = chart_bytes
            meta_out["_chart_filename"] = f"{meta_out['symbol'].replace('^', '').lower()}_technical_chart.png"
            meta_out["_chart_caption"] = (
                f"📊 <b>{meta_out['name']}</b> — Daily Technical Chart "
                f"({_fmt_price(meta_out.get('price_usd') or meta_out.get('price_native'), '$' if meta_out.get('currency') == 'USD' else '₹')})"
            )

    return meta_out


def render_technical_chart_png(meta: dict, candles: list[dict]) -> bytes | None:
    """Render a crisp dark-mode daily candlestick + SMA20 + Bollinger + Support/Resistance + RSI(14) PNG."""
    try:
        view = candles[-45:]
        if len(view) < 10:
            return None
        w, h = 1280, 760
        img = Image.new("RGB", (w, h), (13, 17, 23))
        draw = ImageDraw.Draw(img)

        try:
            f_title = ImageFont.truetype("arial.ttf", 24)
            f_sub = ImageFont.truetype("arial.ttf", 16)
            f_sm = ImageFont.truetype("arial.ttf", 13)
        except Exception:
            f_title = ImageFont.load_default()
            f_sub = ImageFont.load_default()
            f_sm = ImageFont.load_default()

        # Header
        ccy_sym = "₹" if meta.get("currency") == "INR" and not meta.get("price_usd") else "$"
        main_p = meta.get("price_native") if meta.get("currency") != "USD" and not meta.get("price_usd") else meta.get("price_usd")
        chg = meta.get("change_24h_pct")
        chg_str = f"{chg:+.2f}%" if isinstance(chg, (int, float)) else ""
        inr_str = f" / ~₹{meta['price_inr']:,.2f}" if isinstance(meta.get("price_inr"), (int, float)) and ccy_sym == "$" else ""
        tech = meta.get("technicals") or {}
        title_txt = f"{meta.get('name', meta.get('symbol'))}  |  {_fmt_price(main_p, ccy_sym)}{inr_str}  ({chg_str} 24h)"
        draw.text((34, 20), title_txt, fill=(240, 246, 252), font=f_title)

        adx_d = tech.get("adx") or {}
        rsi_d = tech.get("rsi") or {}
        macd_d = tech.get("macd") or {}
        sub_parts = [f"Trend: {tech.get('trend', 'N/A')}"]
        if adx_d.get("adx"):
            sub_parts.append(f"ADX {adx_d['adx']:.1f}")
        if rsi_d.get("rsi14"):
            sub_parts.append(f"RSI(14) {rsi_d['rsi14']:.1f}")
        if macd_d.get("hist") is not None:
            sub_parts.append(f"MACD HIST {macd_d['hist']:+.4f}")
        sub_parts.append(meta.get("candle_source", "Daily OHLCV"))
        draw.text((34, 54), "  ·  ".join(sub_parts), fill=(139, 148, 158), font=f_sub)

        # Chart bounds
        left, right = 44, 1145
        p_top, p_bot = 92, 515
        v_top, v_bot = 540, 695

        draw.rectangle([left, p_top, right, p_bot], outline=(48, 54, 61), width=1)
        draw.rectangle([left, v_top, right, v_bot], outline=(48, 54, 61), width=1)

        hi_vals = [c["high"] for c in view]
        lo_vals = [c["low"] for c in view]
        piv = tech.get("pivots") or {}
        bb = tech.get("bollinger") or {}
        for extra_v in (piv.get("r1"), piv.get("s1"), piv.get("s2"), bb.get("upper"), bb.get("lower")):
            if isinstance(extra_v, (int, float)):
                hi_vals.append(extra_v)
                lo_vals.append(extra_v)

        p_max = max(hi_vals)
        p_min = min(lo_vals)
        pad = max((p_max - p_min) * 0.08, 1e-6)
        p_max += pad
        p_min -= pad

        def py(val: float) -> int:
            return int(p_bot - ((val - p_min) / (p_max - p_min)) * (p_bot - p_top))

        # Grid & price labels
        for step_i in range(5):
            frac = step_i / 4.0
            val = p_min + (p_max - p_min) * (1.0 - frac)
            yy = py(val)
            draw.line([(left, yy), (right, yy)], fill=(30, 36, 44), width=1)
            draw.text((right + 8, yy - 7), _fmt_price(val, ccy_sym), fill=(139, 148, 158), font=f_sm)

        # Horizontal pivot S1 / R1 / P lines
        for lbl, key, col in (("R1", "r1", (248, 81, 73)), ("Pivot", "p", (210, 153, 34)), ("S1", "s1", (57, 197, 207))):
            pv = piv.get(key)
            if isinstance(pv, (int, float)) and p_min <= pv <= p_max:
                yy = py(pv)
                for x_dash in range(left, right, 14):
                    draw.line([(x_dash, yy), (min(right, x_dash + 8), yy)], fill=col, width=1)
                draw.text((left + 8, yy - 15), f"{lbl} {_fmt_price(pv, ccy_sym)}", fill=col, font=f_sm)

        n = len(view)
        slot_w = (right - left - 20) / max(1, n)
        body_w = max(4, int(slot_w * 0.62))

        # SMA 20 & Bollinger curves across view window
        full_closes = [c["close"] for c in candles]
        offset_full = len(candles) - n
        sma_pts, bbu_pts, bbl_pts = [], [], []
        for idx in range(n):
            g_idx = offset_full + idx
            cx = int(left + 10 + idx * slot_w + slot_w / 2)
            if g_idx >= 19:
                win20 = full_closes[g_idx - 19 : g_idx + 1]
                m20 = sum(win20) / 20.0
                sd20 = math.sqrt(sum((x - m20) ** 2 for x in win20) / 20.0)
                sma_pts.append((cx, py(m20)))
                bbu_pts.append((cx, py(m20 + 2 * sd20)))
                bbl_pts.append((cx, py(m20 - 2 * sd20)))

        if len(bbu_pts) >= 2:
            draw.line(bbu_pts, fill=(88, 166, 255), width=1)
            draw.line(bbl_pts, fill=(88, 166, 255), width=1)
        if len(sma_pts) >= 2:
            draw.line(sma_pts, fill=(240, 180, 41), width=2)

        # Candlesticks + volume bars
        max_vol = max((c.get("volume") or 0.0) for c in view) or 1.0
        for idx, c in enumerate(view):
            cx = int(left + 10 + idx * slot_w + slot_w / 2)
            up = c["close"] >= c["open"]
            col = (38, 166, 154) if up else (239, 83, 80)
            draw.line([(cx, py(c["high"])), (cx, py(c["low"]))], fill=col, width=2)
            top_b = py(max(c["open"], c["close"]))
            bot_b = py(min(c["open"], c["close"]))
            if bot_b <= top_b:
                bot_b = top_b + 2
            draw.rectangle([cx - body_w // 2, top_b, cx + body_w // 2, bot_b], fill=col)

            vol_h = int(((c.get("volume") or 0.0) / max_vol) * (v_bot - v_top - 18))
            if vol_h > 0:
                vcol = (32, 92, 88) if up else (120, 48, 52)
                draw.rectangle([cx - body_w // 2, v_bot - vol_h, cx + body_w // 2, v_bot], fill=vcol)

        # Overlay RSI(14) line inside lower panel
        rsi_series = rsi_d.get("rsi14_series") or []
        if len(rsi_series) >= 5:
            # 30 / 70 dashed lines
            for r_lvl, r_col in ((70, (120, 60, 60)), (30, (55, 110, 120))):
                ry = int(v_bot - (r_lvl / 100.0) * (v_bot - v_top))
                draw.line([(left, ry), (right, ry)], fill=r_col, width=1)
            r_tail = rsi_series[-n:]
            r_offset = n - len(r_tail)
            r_pts = []
            for j, rv in enumerate(r_tail):
                cx = int(left + 10 + (r_offset + j) * slot_w + slot_w / 2)
                ry = int(v_bot - (max(0.0, min(100.0, rv)) / 100.0) * (v_bot - v_top))
                r_pts.append((cx, ry))
            if len(r_pts) >= 2:
                draw.line(r_pts, fill=(188, 140, 255), width=2)
            draw.text((right + 8, v_top + 6), f"RSI {rsi_tail_str(rsi_series[-1])}", fill=(188, 140, 255), font=f_sm)

        draw.text((left + 8, v_top + 6), "Volume & RSI(14)", fill=(139, 148, 158), font=f_sm)
        draw.text((34, 718), f"Gold line: 20d SMA  |  Blue lines: Bollinger(20,2)  |  Purple: RSI(14)  |  Source: {meta.get('candle_source', '')}", fill=(110, 118, 129), font=f_sm)

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    except Exception:
        return None


def rsi_tail_str(val: float) -> str:
    return f"{val:.1f}"


def _fmt_num(val, fmt: str = ".2f", prefix: str = "") -> str:
    if isinstance(val, (int, float)) and math.isfinite(val):
        return f"{prefix}{format(val, fmt)}"
    return "N/A"


def format_grounded_market_block(analysis: dict) -> str:
    """Format verified market & technical metrics into an anti-hallucination prompt context block."""
    if not analysis or not analysis.get("ok"):
        return ""
    tech = analysis.get("technicals") or {}
    adx = tech.get("adx") or {}
    rsi = tech.get("rsi") or {}
    macd = tech.get("macd") or {}
    stoch = tech.get("stoch_kdj") or {}
    bb = tech.get("bollinger") or {}
    piv = tech.get("pivots") or {}
    native_sym = "₹" if analysis.get("currency") == "INR" else "$"

    lines = [
        f"VERIFIED LIVE MARKET & TECHNICAL DATA (As of {analysis.get('as_of_utc')} — NEVER invent or modify these figures):",
        f"Asset: {analysis.get('name')} ({analysis.get('symbol')}) | Candle Feed: {analysis.get('candle_source')} ({tech.get('candles_count', 0)} daily closes)",
        f"Spot Price: USD={_fmt_price(analysis.get('price_usd'), '$')} | INR={_fmt_price(analysis.get('price_inr'), '₹')} (USD/INR={_fmt_num(analysis.get('usd_inr_rate'), '.2f')})",
        f"Performance: 24h={_fmt_num(analysis.get('change_24h_pct'), '+.2f')}% | 7d={_fmt_num(analysis.get('change_7d_pct'), '+.2f')}% | 30d={_fmt_num(analysis.get('change_30d_pct'), '+.2f')}% | 1y={_fmt_num(analysis.get('change_1y_pct'), '+.2f')}%",
    ]
    if analysis.get("exchange_quotes"):
        lines.append("Cross-Exchange Spot Quotes: " + ", ".join(f"{q['exchange']} {q['pair']}={_fmt_price(q['price_usd'], '$')}" for q in analysis["exchange_quotes"]))
    if tech.get("ma_table"):
        ma_str = " | ".join(f"{r['period']}={_fmt_price(r['value'], native_sym)} ({r['vs_price_pct']:+.2f}% {r['signal']})" for r in tech["ma_table"])
        lines.append(f"Trend & MA Stack ({tech.get('trend')}): {ma_str}")
    if adx:
        lines.append(f"Directional (14d Wilder): ADX={_fmt_num(adx.get('adx'), '.1f')} | +DI={_fmt_num(adx.get('plus_di'), '.1f')} | -DI={_fmt_num(adx.get('minus_di'), '.1f')}")
    if rsi or macd or stoch:
        lines.append(
            f"Momentum: RSI(6/14/24)=({_fmt_num(rsi.get('rsi6'), '.1f')}/{_fmt_num(rsi.get('rsi14'), '.1f')}/{_fmt_num(rsi.get('rsi24'), '.1f')}) | "
            f"MACD(12,26,9) DIF={_fmt_num(macd.get('dif'), '+.4f')}, DEA={_fmt_num(macd.get('dea'), '+.4f')}, HIST={_fmt_num(macd.get('hist'), '+.4f')} ({macd.get('cross', '')}) | "
            f"Stoch %K={_fmt_num(stoch.get('stoch_k'), '.1f')}/%D={_fmt_num(stoch.get('stoch_d'), '.1f')} | KDJ(K={_fmt_num(stoch.get('kdj_k'), '.1f')}, D={_fmt_num(stoch.get('kdj_d'), '.1f')}, J={_fmt_num(stoch.get('kdj_j'), '.1f')})"
        )
    if tech.get("volume_ratio_20d") is not None:
        lines.append(f"Volume vs 20-day Average: {tech['volume_ratio_20d']:.2f}x")
    if piv or bb:
        lines.append(
            f"Levels ({native_sym}): Support S1={_fmt_price(piv.get('s1'), native_sym)}, S2={_fmt_price(piv.get('s2'), native_sym)}, SwingLow30d={_fmt_price(tech.get('swing_low_30d'), native_sym)}, BB_Lower={_fmt_price(bb.get('lower'), native_sym)} | "
            f"Resistance Pivot={_fmt_price(piv.get('p'), native_sym)}, R1={_fmt_price(piv.get('r1'), native_sym)}, R2={_fmt_price(piv.get('r2'), native_sym)}, BB_Upper={_fmt_price(bb.get('upper'), native_sym)}, SwingHigh30d={_fmt_price(tech.get('swing_high_30d'), native_sym)}"
        )
    lines.append("Sources: " + " | ".join(f"{s['name']}: {s['url']}" for s in analysis.get("sources", [])))
    lines.append(f"Data Scope Note: {analysis.get('unconnected_account_note')}")
    return "\n".join(lines)
