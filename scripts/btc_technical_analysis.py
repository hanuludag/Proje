#!/usr/bin/env python3
"""
Multi-timeframe technical analysis for a crypto pair (default: BTCUSDT).

Fetches live data from the Binance public REST API, computes SMA/EMA/RSI/
MACD/Bollinger indicators plus support-resistance levels on 1h/1d/1w
timeframes, prints a signal summary table, renders candlestick charts with
mplfinance, and ends with a plain-language explanation for beginners.

Usage:
    pip install -r requirements.txt
    python btc_technical_analysis.py

No API key required — only public market-data endpoints are used.
"""

import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless-safe; charts are saved as PNG files

import matplotlib.pyplot as plt  # noqa: E402
import mplfinance as mpf  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import requests  # noqa: E402
from tabulate import tabulate  # noqa: E402

# Opsiyonel bagimliliklar: yoksa bot calismaya devam eder, sadece haber/duygu
# analizi atlanir. (Colab: !pip install feedparser vaderSentiment)
try:
    import feedparser  # RSS haber basliklari icin
except ImportError:
    feedparser = None
try:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
except ImportError:
    SentimentIntensityAnalyzer = None
try:
    import yfinance as yf  # endeks / ETF / doviz / hisse verisi icin
except ImportError:
    yf = None

# ============================================================================
# CONFIGURATION — change the pair or timeframes here
# ============================================================================
# Piyasa tipi: veri kaynagini ve davranisi belirler.
#   "crypto" → Binance public API (SYMBOL ornegi: BTCUSDT)
#   "stock" | "etf" | "index" | "forex" → Yahoo Finance (yfinance gerekir)
MARKET_TYPE = "crypto"
SYMBOL = "BTCUSDT"

# Hazir semboller: SYMBOL = PRESETS["bist100"] gibi kullanabilirsin.
PRESETS = {
    # Endeksler
    "sp500": "^GSPC", "nasdaq": "^IXIC", "bist100": "XU100.IS",
    "dax": "^GDAXI", "nikkei": "^N225", "vix": "^VIX",
    # ETF'ler
    "spy": "SPY", "qqq": "QQQ", "gold_etf": "GLD", "btc_etf": "IBIT",
    # Doviz
    "eurusd": "EURUSD=X", "usdtry": "USDTRY=X", "eurtry": "EURTRY=X",
    "gbpusd": "GBPUSD=X",
}

# ETF → takip ettigi dayanak varlik (tracking dogrulugu kiyasi icin)
ETF_UNDERLYING = {
    "SPY": ("^GSPC", "S&P 500 endeksi"),
    "QQQ": ("^IXIC", "Nasdaq-100 / Nasdaq endeksi"),
    "GLD": ("GC=F", "altin (ons, vadeli)"),
    "IBIT": ("BTC-USD", "Bitcoin spot fiyati"),
}

# --- Coklu varlik karsilastirma modu ----------------------------------------
# "1 yil once hepsine esit yatirsaydim bugun ne olurdu?" — hepsi 100'e
# normalize edilip TEK grafige cizilir; korelasyon matrisi ve siralama basar.
COMPARE_MODE = False
COMPARE_ASSETS = ["XU100.IS", "USDTRY=X", "GC=F", "BTC-USD"]
COMPARE_PERIOD_DAYS = 365

# Yahoo tabanli piyasalarda kullanilacak zaman dilimleri (Yahoo 4h vermez).
# Anahtarlar bot icinde aynen kullanilir; Yahoo'ya ceviri fetch katmaninda.
YF_TIMEFRAMES = {"1h": 100, "1d": 365, "1w": 104}
YF_INTERVAL = {"1h": "1h", "1d": "1d", "1w": "1wk"}
YF_PERIOD = {"1h": "30d", "1d": "2y", "1w": "5y"}

# timeframe -> number of candles to fetch (Binance interval strings)
TIMEFRAMES = {
    "1h": 100,
    "4h": 180,
    "1d": 365,
    "1w": 104,
}

CHART_TIMEFRAME = "1h"   # timeframe for the indicator/candlestick chart
SR_TIMEFRAME = "1d"      # timeframe for the support/resistance chart

# weight of each timeframe in the overall market-bias score
TIMEFRAME_WEIGHTS = {"1h": 1.0, "4h": 1.5, "1d": 2.0, "1w": 3.0}

# --- Haber & duygu analizi ayarlari -----------------------------------------
# Fear & Greed Index (korku/acgozluluk endeksi) — alternative.me ucretsiz API
FNG_URL = "https://api.alternative.me/fng/"
FNG_DAYS = 30  # kac gunluk gecmis cekilecek

# Ucretsiz RSS kaynaklari (API anahtari gerekmez)
RSS_FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "CoinTelegraph": "https://cointelegraph.com/rss",
}
NEWS_LIMIT = 20  # en fazla kac baslik analiz edilecek

# Bu kelimeleri iceren basliklar "HIGH IMPACT" (yuksek etkili) sayilir
HIGH_IMPACT_KEYWORDS = ["etf", "sec", "regulation", "hack", "halving",
                        "fed", "rate cut"]

# Nihai Market Score agirliklari (Prompt 6 ile 5 bilesen):
# teknik %40 + turev %15 + haber %15 + Fear&Greed %15 + on-chain %15
# Veri alinamayan bilesen notr (50) sayilir ve raporda "veri yok" gorunur.
SCORE_WEIGHTS = {"technical": 0.40, "derivatives": 0.15, "news": 0.15,
                 "fng": 0.15, "onchain": 0.15}

# --- Turev piyasa verileri (Binance Futures public — anahtar gerekmez) ------
FUTURES_BASE = "https://fapi.binance.com"

# --- On-chain metrikler (blockchain.info public charts API — anahtar yok) ---
ONCHAIN_METRICS = {
    "n-unique-addresses": "Aktif adres sayisi",
    "n-transactions": "Islem sayisi",
    "estimated-transaction-volume-usd": "Islem hacmi (USD)",
}
ONCHAIN_URL = "https://api.blockchain.info/charts/{metric}"

# --- Makro katman sembolleri (yfinance uzerinden, anahtar yok) --------------
MACRO_SYMBOLS = {"DXY": "DX-Y.NYB", "US10Y": "^TNX", "VIX": "^VIX"}

# --- Ekonomik takvim (API yok — ELLE guncellenen sozluk) --------------------
# Tarih formati YYYY-MM-DD. Yeni etkinlik eklemek icin satir ekle yeter.
# Kaynak: federalreserve.gov (FOMC), bls.gov (CPI/NFP takvimleri).
ECONOMIC_CALENDAR = {
    # FOMC faiz karari toplantilari (2026, ikinci gun = karar gunu)
    "2026-01-28": "FOMC faiz karari", "2026-03-18": "FOMC faiz karari",
    "2026-04-29": "FOMC faiz karari", "2026-06-17": "FOMC faiz karari",
    "2026-07-29": "FOMC faiz karari", "2026-09-16": "FOMC faiz karari",
    "2026-10-28": "FOMC faiz karari", "2026-12-09": "FOMC faiz karari",
    # Aylik CPI (enflasyon) aciklamalari (2026, yaklasik — BLS takvimini
    # yilbasinda kontrol edip elle guncelle)
    "2026-01-13": "ABD CPI (enflasyon)", "2026-02-11": "ABD CPI (enflasyon)",
    "2026-03-11": "ABD CPI (enflasyon)", "2026-04-10": "ABD CPI (enflasyon)",
    "2026-05-12": "ABD CPI (enflasyon)", "2026-06-10": "ABD CPI (enflasyon)",
    "2026-07-14": "ABD CPI (enflasyon)", "2026-08-12": "ABD CPI (enflasyon)",
    "2026-09-11": "ABD CPI (enflasyon)", "2026-10-13": "ABD CPI (enflasyon)",
    "2026-11-12": "ABD CPI (enflasyon)", "2026-12-10": "ABD CPI (enflasyon)",
    # NFP (tarim disi istihdam) — genellikle ayin ilk cumasi
    "2026-01-02": "ABD NFP (istihdam)", "2026-02-06": "ABD NFP (istihdam)",
    "2026-03-06": "ABD NFP (istihdam)", "2026-04-03": "ABD NFP (istihdam)",
    "2026-05-01": "ABD NFP (istihdam)", "2026-06-05": "ABD NFP (istihdam)",
    "2026-07-02": "ABD NFP (istihdam)", "2026-08-07": "ABD NFP (istihdam)",
    "2026-09-04": "ABD NFP (istihdam)", "2026-10-02": "ABD NFP (istihdam)",
    "2026-11-06": "ABD NFP (istihdam)", "2026-12-04": "ABD NFP (istihdam)",
}

# --- Sanal portfoy / sinyal kayit defteri -----------------------------------
# Her uretilen kurulum CSV'ye yazilir; sonraki calistirmalarda TP/SL kontrol
# edilir. Boylece botun GERCEK sinyal istatistigi zamanla birikir.
LEDGER_FILE = Path(__file__).resolve().parent / "signals_log.csv"

# --- Trade Setup Engine (SADECE EGITIM AMACLI SIMULASYON) -------------------
# Gercek emir GONDERILMEZ; tum hesaplar sanal bir hesap uzerinden yapilir.
ACCOUNT_SIZE_USD = 1000.0   # simule hesap buyuklugu (USDT)
RISK_PER_TRADE = 0.01       # islem basina risk: %1 (onerilen)
MAX_RISK_PER_TRADE = 0.02   # asla %2'yi gecme
MAX_OPEN_SETUPS = 2         # ayni anda en fazla 2 acik kurulum
OPEN_SETUP_COUNT = 0        # su an acik simule kurulum sayisi
DAILY_LOSS_LIMIT = 0.03     # gunluk zarar limiti: %3 → gun biter
SIM_DAILY_PNL = 0.0         # bugunku simule P&L orani (ornek: -0.031 = -%3.1)
MAX_LEVERAGE = 3.0          # asla 3x uzeri onerme
ATR_SL_MULT = 1.5           # stop-loss = giris ± 1.5 × ATR(14)
SETUP_TIMEFRAME = "1d"      # kurulum hesaplari bu zaman dilimini kullanir
BACKTEST_DAYS = 90          # backtest penceresi (gun)

# Terminal renkleri (yesil = pozitif, kirmizi = negatif)
GREEN, RED, RESET = "\033[92m", "\033[91m", "\033[0m"

BINANCE_BASE = "https://api.binance.com"
OUTPUT_DIR = Path(__file__).resolve().parent / "charts"

# When two moving averages sit within this fraction of each other the trend
# is considered undecided and the signal falls back to WAIT.
SMA_GAP_THRESHOLD = 0.003  # 0.3 %

# Chart colors (colorblind-checked categorical palette)
C_SMA7, C_SMA25, C_SMA99 = "#2a78d6", "#eda100", "#4a3aa7"
C_EMA12, C_EMA26 = "#1baf7a", "#e87ba4"
C_UP, C_DOWN = "#1baf7a", "#e34948"

DISCLAIMER = (
    "=" * 78 + "\n"
    "  DISCLAIMER: This tool is for EDUCATIONAL purposes only. Nothing it\n"
    "  prints is financial advice. Cryptocurrency markets are volatile and\n"
    "  technical indicators can and do give false signals. Never trade with\n"
    "  money you cannot afford to lose.\n" + "=" * 78
)


# ============================================================================
# Data collection
# ============================================================================
def _get(path: str, params: dict, retries: int = 3) -> object:
    """GET a Binance public endpoint with simple retry/backoff."""
    last_err = None
    for attempt in range(retries):
        try:
            resp = requests.get(BINANCE_BASE + path, params=params, timeout=15)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as err:
            last_err = err
            time.sleep(2**attempt)
    raise SystemExit(f"Could not reach Binance API ({path}): {last_err}")


def fetch_ticker_24h(symbol: str) -> dict:
    """Current price plus 24h statistics for the symbol."""
    data = _get("/api/v3/ticker/24hr", {"symbol": symbol})
    return {
        "price": float(data["lastPrice"]),
        "change_pct": float(data["priceChangePercent"]),
        "high": float(data["highPrice"]),
        "low": float(data["lowPrice"]),
        "volume": float(data["volume"]),
        "quote_volume": float(data["quoteVolume"]),
    }


def fetch_klines(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    """OHLCV candles as a DataFrame indexed by open time (UTC)."""
    raw = _get(
        "/api/v3/klines",
        {"symbol": symbol, "interval": interval, "limit": limit},
    )
    df = pd.DataFrame(
        raw,
        columns=[
            "open_time", "Open", "High", "Low", "Close", "Volume",
            "close_time", "quote_volume", "trades",
            "taker_base", "taker_quote", "ignore",
        ],
    )
    df["Date"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df = df.set_index("Date")[["Open", "High", "Low", "Close", "Volume"]]
    return df.astype(float)


# --- Yahoo Finance katmani (endeks / ETF / doviz / hisse) -------------------
def _require_yf():
    if yf is None:
        raise SystemExit("Bu piyasa tipi icin yfinance gerekli: "
                         "pip install yfinance")


def fetch_yf_klines(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    """Yahoo Finance'ten OHLCV ceker; Binance formatiyla ayni DataFrame doner."""
    _require_yf()
    df = yf.Ticker(symbol).history(period=YF_PERIOD[interval],
                                   interval=YF_INTERVAL[interval],
                                   auto_adjust=False)
    if df.empty:
        raise SystemExit(f"Yahoo Finance {symbol} icin veri dondurmedi "
                         f"({interval}). Sembolu kontrol et.")
    df = df[["Open", "High", "Low", "Close", "Volume"]].tail(limit).copy()
    df.index = pd.to_datetime(df.index, utc=True)
    df.index.name = "Date"
    return df.astype(float)


def fetch_yf_ticker(symbol: str) -> dict:
    """Guncel fiyat + gunluk degisim (Binance ticker sozlugu ile ayni yapida)."""
    daily = fetch_yf_klines(symbol, "1d", 10)
    last, prev = daily["Close"].iloc[-1], daily["Close"].iloc[-2]
    vol = float(daily["Volume"].iloc[-1])
    return {
        "price": float(last),
        "change_pct": float((last / prev - 1) * 100),
        "high": float(daily["High"].iloc[-1]),
        "low": float(daily["Low"].iloc[-1]),
        "volume": vol,
        "quote_volume": None,  # Yahoo USDT karsiligi vermez
    }


def fetch_yf_info(symbol: str) -> dict:
    """ticker.info sozlugu — alinamazsa bos dict (bot devam eder)."""
    _require_yf()
    try:
        return yf.Ticker(symbol).info or {}
    except Exception as err:
        print(f"[uyari] {symbol} icin ticker.info alinamadi: {err}")
        return {}


def fetch_yf_closes(symbol: str, days: int) -> pd.Series:
    """Karsilastirma/tracking icin gunluk kapanis serisi (hata → bos seri)."""
    _require_yf()
    try:
        period = "2y" if days > 365 else "1y" if days > 180 else "6mo"
        s = yf.Ticker(symbol).history(period=period, interval="1d",
                                      auto_adjust=False)["Close"]
        s.index = pd.to_datetime(s.index, utc=True).tz_convert("UTC").normalize()
        return s.tail(days)
    except Exception as err:
        print(f"[uyari] {symbol} kapanis verisi alinamadi: {err}")
        return pd.Series(dtype=float)


def fetch_fear_greed(days: int = FNG_DAYS):
    """Fear & Greed Index (0=asiri korku, 100=asiri acgozluluk).

    API'ye ulasilamazsa None doner ve bot bu bolumu atlayarak devam eder.
    """
    try:
        resp = requests.get(FNG_URL, params={"limit": days}, timeout=15)
        resp.raise_for_status()
        rows = resp.json()["data"]
        df = pd.DataFrame({
            "date": [pd.to_datetime(int(r["timestamp"]), unit="s", utc=True)
                     for r in rows],
            "value": [int(r["value"]) for r in rows],
            "label": [r["value_classification"] for r in rows],
        }).sort_values("date").reset_index(drop=True)
        return df
    except Exception as err:  # ag hatasi, format degisikligi vs.
        print(f"[uyari] Fear & Greed verisi alinamadi: {err}")
        return None


def fetch_news(limit: int = NEWS_LIMIT) -> list:
    """RSS kaynaklarindan en guncel kripto haber basliklarini ceker.

    feedparser kurulu degilse veya aglar kapaliysa bos liste doner.
    """
    if feedparser is None:
        print("[uyari] feedparser kurulu degil — haber analizi atlaniyor "
              "(pip install feedparser)")
        return []
    items = []
    for source, url in RSS_FEEDS.items():
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries:
                items.append({
                    "title": entry.get("title", "").strip(),
                    "source": source,
                    "published": entry.get("published", ""),
                })
        except Exception as err:
            print(f"[uyari] {source} RSS okunamadi: {err}")
    items = [it for it in items if it["title"]]
    if not items:
        print("[uyari] Hic haber basligi alinamadi — duygu analizi atlaniyor.")
    return items[:limit]


# ============================================================================
# Indicators
# ============================================================================
def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    close = df["Close"]

    df["SMA7"] = close.rolling(7).mean()
    df["SMA25"] = close.rolling(25).mean()
    df["SMA99"] = close.rolling(99).mean()
    df["EMA12"] = close.ewm(span=12, adjust=False).mean()
    df["EMA26"] = close.ewm(span=26, adjust=False).mean()

    # RSI 14 (Wilder smoothing)
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df["RSI14"] = 100 - 100 / (1 + rs)

    # MACD 12/26/9
    df["MACD"] = df["EMA12"] - df["EMA26"]
    df["MACD_signal"] = df["MACD"].ewm(span=9, adjust=False).mean()
    df["MACD_hist"] = df["MACD"] - df["MACD_signal"]

    # Bollinger Bands 20 / 2σ
    mid = close.rolling(20).mean()
    std = close.rolling(20).std()
    df["BB_mid"] = mid
    df["BB_upper"] = mid + 2 * std
    df["BB_lower"] = mid - 2 * std

    # Stochastic RSI: RSI'nin son 14 periyottaki min-max araligindaki yeri.
    # 80 ustu asiri alim, 20 alti asiri satim olarak yorumlanir.
    rsi = df["RSI14"]
    rsi_min = rsi.rolling(14).min()
    rsi_span = (rsi.rolling(14).max() - rsi_min).replace(0, np.nan)
    stoch = 100 * (rsi - rsi_min) / rsi_span
    df["StochRSI_K"] = stoch.rolling(3).mean()   # %K (3 ile yumusatilmis)
    df["StochRSI_D"] = df["StochRSI_K"].rolling(3).mean()  # %D sinyal cizgisi

    # ATR(14) — Average True Range: ortalama mum hareket genisligi.
    # Volatilite olcusudur; stop-loss mesafesi belirlemede kullanilir.
    prev_close = close.shift(1)
    tr = pd.concat([
        df["High"] - df["Low"],
        (df["High"] - prev_close).abs(),
        (df["Low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    df["ATR14"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    return df


def classify_trend(df: pd.DataFrame) -> str:
    """Zaman dilimi trendini 5 sinifa ayirir.

    Mantik: SMA7/SMA25 farki yon verir; fiyat > SMA25 > SMA99 dizilimi
    ("stack") ve RSI teyidi trendi "Strong" yapar.
    """
    last = df.iloc[-1]
    if pd.isna(last["SMA25"]):
        return "Unknown"
    gap = (last["SMA7"] - last["SMA25"]) / last["SMA25"]
    if abs(gap) < SMA_GAP_THRESHOLD:
        return "Sideways"
    has_sma99 = pd.notna(last["SMA99"])
    if gap > 0:
        stacked = has_sma99 and last["Close"] > last["SMA25"] > last["SMA99"]
        return "Strong Uptrend" if stacked and last["RSI14"] > 55 else "Uptrend"
    stacked = has_sma99 and last["Close"] < last["SMA25"] < last["SMA99"]
    return "Strong Downtrend" if stacked and last["RSI14"] < 45 else "Downtrend"


def cross_points(fast: pd.Series, slow: pd.Series):
    """Boolean Series marking bars where fast crosses above / below slow."""
    above = fast > slow
    cross_up = above & ~above.shift(1, fill_value=False)
    cross_down = ~above & above.shift(1, fill_value=True)
    valid = fast.notna() & slow.notna() & fast.shift(1).notna() & slow.shift(1).notna()
    return cross_up & valid, cross_down & valid


def find_support_resistance(df: pd.DataFrame, lookback: int = 5,
                            cluster_pct: float = 0.005):
    """Support/resistance levels from swing lows/highs, clustered."""
    highs, lows = df["High"], df["Low"]
    swing_highs, swing_lows = [], []
    for i in range(lookback, len(df) - lookback):
        window = slice(i - lookback, i + lookback + 1)
        if highs.iloc[i] >= highs.iloc[window].max():
            swing_highs.append(highs.iloc[i])
        if lows.iloc[i] <= lows.iloc[window].min():
            swing_lows.append(lows.iloc[i])

    def cluster(levels):
        merged = []
        for lvl in sorted(levels):
            if merged and abs(lvl - merged[-1][-1]) / merged[-1][-1] < cluster_pct:
                merged[-1].append(lvl)
            else:
                merged.append([lvl])
        return [float(np.mean(group)) for group in merged]

    price = df["Close"].iloc[-1]
    supports = [l for l in cluster(swing_lows) if l < price]
    resistances = [l for l in cluster(swing_highs) if l > price]
    return sorted(supports, reverse=True)[:3], sorted(resistances)[:3]


def volume_analysis(df: pd.DataFrame) -> dict:
    vols = df["Volume"]
    recent = vols.tail(10).mean()
    previous = vols.iloc[-20:-10].mean() if len(vols) >= 20 else vols.mean()
    trend = "increasing" if recent > previous else "decreasing"
    # Son mumun hacmi, 20 periyotluk ortalamanin kac kati?
    avg20 = vols.rolling(20).mean().iloc[-1]
    ratio = float(vols.iloc[-1] / avg20) if pd.notna(avg20) and avg20 > 0 else np.nan
    return {"recent_avg": recent, "prev_avg": previous, "trend": trend,
            "vs_avg20": ratio}


# ============================================================================
# Haber duygu analizi (VADER)
# ============================================================================
def analyze_news(items: list):
    """Basliklari VADER ile puanlar.

    Dondurdukleri: (DataFrame, genel skor -100..+100) — haber yoksa (None, None).
    VADER compound skoru -1..+1 arasidir; >0.05 pozitif, <-0.05 negatif sayilir
    (kutuphanenin kendi esik degerleri).
    """
    if not items or SentimentIntensityAnalyzer is None:
        if items and SentimentIntensityAnalyzer is None:
            print("[uyari] vaderSentiment kurulu degil — duygu analizi "
                  "atlaniyor (pip install vaderSentiment)")
        return None, None
    analyzer = SentimentIntensityAnalyzer()
    rows = []
    for it in items:
        compound = analyzer.polarity_scores(it["title"])["compound"]
        label = ("Positive" if compound > 0.05
                 else "Negative" if compound < -0.05 else "Neutral")
        title_lc = it["title"].lower()
        impact = ("HIGH" if any(kw in title_lc for kw in HIGH_IMPACT_KEYWORDS)
                  else "normal")
        rows.append({**it, "compound": compound, "sentiment": label,
                     "impact": impact})
    df = pd.DataFrame(rows)
    overall = round(float(df["compound"].mean()) * 100)  # -100..+100 olcegi
    return df, overall


def print_news_table(news_df: pd.DataFrame, overall: int):
    print("\n--- Kripto Haber Basliklari & Duygu Analizi " + "-" * 34)
    rows = [
        [(it.title[:65] + "…") if len(it.title) > 65 else it.title,
         it.source, it.sentiment,
         "⚠ HIGH" if it.impact == "HIGH" else ""]
        for it in news_df.itertuples()
    ]
    print(tabulate(rows, headers=["Headline", "Source", "Sentiment", "Impact"],
                   tablefmt="rounded_grid"))
    color = GREEN if overall >= 0 else RED
    print(f"Genel Haber Duygu Skoru: {color}{overall:+d}{RESET} (-100..+100)")
    n_high = int((news_df["impact"] == "HIGH").sum())
    if n_high:
        print(f"⚠ {n_high} adet YUKSEK ETKILI baslik tespit edildi "
              "(ETF/SEC/regulasyon/hack/halving/Fed) — bu tur haberler kisa "
              "vadede teknik gorunumu gecersiz kilabilir.")


# ============================================================================
# Turev piyasa verileri (funding, open interest, long/short orani)
# ============================================================================
def fetch_derivatives(symbol: str):
    """Binance Futures public endpoint'lerinden turev verisi ceker.

    Ulasilamazsa None doner; Market Score'da bilesen notr sayilir.
    """
    try:
        def fut(path, params):
            r = requests.get(FUTURES_BASE + path, params=params, timeout=15)
            r.raise_for_status()
            return r.json()

        # Funding rate: 8 saatte bir odenir → 7 gun = son 21 kayit
        funding = fut("/fapi/v1/fundingRate", {"symbol": symbol, "limit": 21})
        f_hist = pd.DataFrame({
            "time": [pd.to_datetime(int(x["fundingTime"]), unit="ms", utc=True)
                     for x in funding],
            "rate": [float(x["fundingRate"]) * 100 for x in funding],  # yuzde
        })

        oi_now = float(fut("/fapi/v1/openInterest",
                           {"symbol": symbol})["openInterest"])
        oi_hist = fut("/futures/data/openInterestHist",
                      {"symbol": symbol, "period": "1d", "limit": 7})
        oi_series = [float(x["sumOpenInterest"]) for x in oi_hist]

        ls = fut("/futures/data/globalLongShortAccountRatio",
                 {"symbol": symbol, "period": "1d", "limit": 7})
        ls_ratio = float(ls[-1]["longShortRatio"]) if ls else None

        return {"funding_hist": f_hist,
                "funding_now": f_hist["rate"].iloc[-1],
                "funding_avg7d": f_hist["rate"].mean(),
                "oi_now": oi_now, "oi_series": oi_series,
                "oi_rising": (len(oi_series) >= 2
                              and oi_series[-1] > oi_series[0]),
                "ls_ratio": ls_ratio}
    except Exception as err:
        print(f"[uyari] Turev verisi alinamadi: {err}")
        return None


def analyze_derivatives(d: dict):
    """Turev verisini sade dille yorumlar ve 0-100 alt-skor uretir.

    Mantik TERSINE (contrarian) calisir: herkes long'a yigilmissa
    (funding cok pozitif + OI artiyor) dusus riski artar; funding negatifse
    short'lar long'lara odeme yapiyordur ve short squeeze yakiti birikir.
    """
    if d is None:
        return None, None
    score = 50.0
    lines = []
    f = d["funding_avg7d"]  # 8 saatlik funding, % olarak (0.01 = tipik/notr)
    if f >= 0.05:
        score -= 20
        lines.append(f"Funding guclu POZITIF (%{f:.3f}/8s): long'lar short'lara "
                     "odeme yapiyor → piyasa kalabalik long, squeeze riski var.")
    elif f >= 0.02:
        score -= 8
        lines.append(f"Funding hafif pozitif (%{f:.3f}/8s): long agirlikli ama "
                     "asiri degil.")
    elif f <= -0.01:
        score += 15
        lines.append(f"Funding NEGATIF (%{f:.3f}/8s): short'lar long'lara "
                     "odeme yapiyor → potansiyel short squeeze yakiti.")
    else:
        lines.append(f"Funding notr bantta (%{f:.3f}/8s).")

    if d["oi_rising"] and f >= 0.02:
        score -= 10
        lines.append("Acik pozisyon (OI) da artiyor: kaldiracli long yigilmasi "
                     "buyuyor — ani dususlerde zincirleme likidasyon riski.")
    elif d["oi_rising"]:
        lines.append("Acik pozisyon (OI) artiyor: piyasaya yeni para giriyor.")
    else:
        lines.append("Acik pozisyon (OI) azaliyor/yatay: kaldirac cozuluyor.")

    if d["ls_ratio"] is not None:
        ls = d["ls_ratio"]
        if ls >= 2.0:
            score -= 10
            lines.append(f"Long/Short orani {ls:.2f}: hesaplarin buyuk cogunlugu "
                         "long — kalabalik taraf genelde cezalandirilir.")
        elif ls <= 0.7:
            score += 10
            lines.append(f"Long/Short orani {ls:.2f}: cogunluk short — "
                         "yukari sikisma ihtimali artar.")
        else:
            lines.append(f"Long/Short orani {ls:.2f}: dengeli.")

    return float(np.clip(score, 0, 100)), lines


def print_derivatives(d: dict, lines: list):
    print("\n--- Turev Piyasa Verileri (Binance Futures) " + "-" * 34)
    ls_txt = f"{d['ls_ratio']:.2f}" if d["ls_ratio"] is not None else "n/a"
    print(f"Anlik funding: %{d['funding_now']:.4f}/8s · 7 gun ort: "
          f"%{d['funding_avg7d']:.4f}/8s · OI: {d['oi_now']:,.0f} "
          f"· L/S orani: {ls_txt}")
    for ln in lines:
        print(f"  • {ln}")


# ============================================================================
# On-chain metrikler (blockchain.info — yalnizca BTC icin anlamli)
# ============================================================================
def fetch_onchain(days: int = 30):
    """30 gunluk aktif adres / islem sayisi / islem hacmi serileri."""
    out = {}
    for metric, label in ONCHAIN_METRICS.items():
        try:
            r = requests.get(ONCHAIN_URL.format(metric=metric),
                             params={"timespan": f"{days}days",
                                     "format": "json"}, timeout=15)
            r.raise_for_status()
            vals = r.json()["values"]
            s = pd.Series([v["y"] for v in vals],
                          index=[pd.to_datetime(v["x"], unit="s", utc=True)
                                 for v in vals], name=label)
            if len(s) >= 10:
                out[label] = s
        except Exception as err:
            print(f"[uyari] On-chain '{metric}' alinamadi: {err}")
    return out or None


def analyze_onchain(onchain: dict, price_series: pd.Series):
    """30 gunluk trendler + fiyat/aktivite uyumsuzlugu kontrolu.

    Kural: ag aktivitesi artarken fiyat artisi 'organik taleptir'; fiyat
    artarken aktivite dusuyorsa ralli zayif olabilir (divergence uyarisi).
    """
    if not onchain:
        return None, None
    lines, trends = [], []
    for label, s in onchain.items():
        first, last = s.iloc[:5].mean(), s.iloc[-5:].mean()
        pct = (last / first - 1) * 100 if first else 0.0
        trends.append(pct)
        arrow = "yukseliyor" if pct > 3 else "dusuyor" if pct < -3 else "yatay"
        lines.append(f"{label}: 30 gunde {pct:+.1f}% ({arrow})")

    score = float(np.clip(50 + np.mean(trends) * 1.5, 0, 100))

    # Divergence: fiyat son 30 gunde yukari ama aktif adres dusuyor
    price_30d = (price_series.iloc[-1] / price_series.iloc[-min(30, len(price_series))]
                 - 1) * 100
    addr = onchain.get("Aktif adres sayisi")
    if addr is not None and price_30d > 3:
        addr_pct = (addr.iloc[-5:].mean() / addr.iloc[:5].mean() - 1) * 100
        if addr_pct < -3:
            score = max(score - 10, 0)
            lines.append(f"{RED}⚠ UYUMSUZLUK: fiyat 30 gunde {price_30d:+.1f}% "
                         f"yukselirken aktif adres {addr_pct:+.1f}% dustu — "
                         f"ralli zayif olabilir (talep fiyati dogrulamiyor).{RESET}")
    return score, lines


def print_onchain(lines: list):
    print("\n--- On-Chain Aktivite (Bitcoin agi, 30 gun) " + "-" * 34)
    for ln in lines:
        print(f"  • {ln}")


# ============================================================================
# Makro katman (DXY, ABD 10y faiz, VIX) — skor disinda baglam saglar
# ============================================================================
def fetch_macro():
    """DXY/US10Y/VIX 30 gunluk kapanislari (yfinance yoksa None)."""
    if yf is None:
        return None
    out = {}
    for name, sym in MACRO_SYMBOLS.items():
        s = fetch_yf_closes(sym, 30)
        if len(s) >= 10:
            out[name] = s
    return out or None


def analyze_macro(macro: dict):
    """Risk-ON / Risk-OFF ozeti. VIX dusuk + dolar zayifliyor = risk istahi."""
    if not macro:
        return None, None
    lines = []
    dxy = macro.get("DXY")
    vix = macro.get("VIX")
    tnx = macro.get("US10Y")
    dxy_chg = ((dxy.iloc[-1] / dxy.iloc[0] - 1) * 100) if dxy is not None else None
    vix_now = float(vix.iloc[-1]) if vix is not None else None

    if dxy_chg is not None:
        arrow = "guclenniyor" if dxy_chg > 0.5 else \
                "zayifliyor" if dxy_chg < -0.5 else "yatay"
        lines.append(f"DXY dolar endeksi 30 gunde {dxy_chg:+.1f}% ({arrow}). "
                     "Guclu dolar tarihsel olarak kripto ve altini baskilar.")
    if tnx is not None:
        t_now = float(tnx.iloc[-1])
        t_chg = (t_now - float(tnx.iloc[0]))
        lines.append(f"ABD 10 yillik tahvil faizi: %{t_now:.2f} "
                     f"(30 gunde {t_chg:+.2f} puan). Yukselen faiz riskli "
                     "varliklardan para cikartir.")
    if vix_now is not None:
        lines.append(f"VIX: {vix_now:.1f} "
                     + ("(sakin)" if vix_now < 20 else
                        "(gergin)" if vix_now < 30 else "(panik bolgesi)"))

    # Rejim karari: VIX seviyesi + dolar yonu
    if vix_now is not None and dxy_chg is not None:
        if vix_now < 20 and dxy_chg <= 0.5:
            regime = "Risk-ON"
            summary = ("RISK-ON ortami: volatilite dusuk, dolar baski "
                       "yapmiyor → riskli varliklar icin destekleyici zemin.")
        elif vix_now > 25 or dxy_chg > 1.5:
            regime = "Risk-OFF"
            summary = ("RISK-OFF ortami: korku yuksek ve/veya dolar "
                       "gucleniyor → riskli varliklarda temkin zamani.")
        else:
            regime = "Karisik"
            summary = "Makro sinyaller karisik: net bir rejim yok."
    else:
        regime, summary = "Bilinmiyor", "Makro rejim icin veri yetersiz."
    lines.append(summary)
    return regime, lines


def print_macro(regime: str, lines: list):
    print("\n--- Makro Ortam (DXY / US10Y / VIX) " + "-" * 42)
    for ln in lines:
        print(f"  • {ln}")


# ============================================================================
# Ekonomik takvim kontrolu (elle guncellenen sozluk)
# ============================================================================
def check_calendar(today=None) -> list:
    """Bugun/yarin ±1 gun icinde buyuk etkinlik var mi?"""
    today = today or pd.Timestamp.now(tz="UTC").normalize().tz_localize(None)
    warnings = []
    for date_str, name in ECONOMIC_CALENDAR.items():
        event = pd.Timestamp(date_str)
        delta = (event - today).days
        if -1 <= delta <= 1:
            when = {1: "YARIN", 0: "BUGUN", -1: "dun"}[delta]
            warnings.append(
                f"⚠️ YUKSEK ETKILI ETKINLIK {when}: {name} ({date_str}) — "
                "volatilite beklenir, sinyaller daha az guvenilirdir; islem "
                "acmayi ertelemeyi dusun.")
    return warnings


# ============================================================================
# Periyodik degisim raporu
# ============================================================================
def build_change_report(df_1d: pd.DataFrame) -> dict:
    """24s/7g/30g/90g/1y degisimleri + volatilite + ATH/52w istatistikleri."""
    close = df_1d["Close"]
    periods = {"24h": 1, "7d": 7, "30d": 30, "90d": 90, "1y": 365}
    changes = {}
    for name, bars in periods.items():
        if len(close) > bars:
            changes[name] = float((close.iloc[-1] / close.iloc[-1 - bars] - 1) * 100)
        else:
            changes[name] = None  # yeterli mum yok

    returns = close.pct_change().dropna()
    vol_w = float(returns.tail(7).std() * 100) if len(returns) >= 7 else None
    vol_m = float(returns.tail(30).std() * 100) if len(returns) >= 30 else None

    # Not: "ATH" cekilen pencere icindeki en yuksek degerdir (1y veriyle
    # 52 haftalik zirveye esittir); tum zamanlarin zirvesi icin daha uzun
    # gecmis gerekir.
    ath = float(df_1d["High"].max())
    low_52w = float(df_1d["Low"].tail(365).min())
    price = float(close.iloc[-1])
    return {
        "changes": changes,
        "vol_weekly": vol_w,
        "vol_monthly": vol_m,
        "ath": ath,
        "from_ath_pct": (price / ath - 1) * 100,
        "low_52w": low_52w,
        "from_52w_low_pct": (price / low_52w - 1) * 100,
    }


def print_change_report(rep: dict):
    print("\n--- Periyodik Degisim Raporu " + "-" * 49)
    rows = []
    for name, val in rep["changes"].items():
        if val is None:
            rows.append([name, "veri yok"])
        else:
            color = GREEN if val >= 0 else RED
            rows.append([name, f"{color}{val:+.2f}%{RESET}"])
    print(tabulate(rows, headers=["Period", "Change"], tablefmt="rounded_grid"))
    if rep["vol_weekly"] is not None:
        print(f"Haftalik volatilite (gunluk getiri std): {rep['vol_weekly']:.2f}%")
    if rep["vol_monthly"] is not None:
        print(f"Aylik volatilite  (gunluk getiri std): {rep['vol_monthly']:.2f}%")
    print(f"Zirveden uzaklik (pencere ATH ${rep['ath']:,.0f}): "
          f"{rep['from_ath_pct']:+.1f}%")
    print(f"52 haftalik dipten uzaklik (${rep['low_52w']:,.0f}): "
          f"{rep['from_52w_low_pct']:+.1f}%")


# ============================================================================
# Signal logic
# ============================================================================
def generate_signal(df: pd.DataFrame) -> dict:
    last = df.iloc[-1]
    rsi = last["RSI14"]
    macd_bull = last["MACD"] > last["MACD_signal"]
    result = {
        "rsi": rsi,
        "rsi_state": "overbought" if rsi > 70 else "oversold" if rsi < 30 else "neutral",
        "macd_bull": macd_bull,
        "macd_status": "Bullish" if macd_bull else "Bearish",
        "trend_class": classify_trend(df),  # 5 sinifli trend etiketi
        "stoch_k": last.get("StochRSI_K", np.nan),
        "atr": last.get("ATR14", np.nan),
    }

    if pd.isna(last["SMA25"]):
        result.update(signal="WAIT", reason="not enough candles for SMA25",
                      trend="Unknown")
        return result

    sma_fast, sma_slow = last["SMA7"], last["SMA25"]
    gap = abs(sma_fast - sma_slow) / sma_slow
    trend = "Up" if sma_fast > sma_slow else "Down"
    if gap < SMA_GAP_THRESHOLD:
        trend = "Sideways"
    result["trend"] = trend

    cross_up, cross_down = cross_points(df["SMA7"], df["SMA25"])
    result["recent_cross"] = (
        "up" if cross_up.tail(3).any()
        else "down" if cross_down.tail(3).any()
        else None
    )

    if gap < SMA_GAP_THRESHOLD:
        result.update(signal="WAIT",
                      reason=f"SMA7/SMA25 within {SMA_GAP_THRESHOLD:.1%} of each other")
    elif sma_fast > sma_slow and rsi < 70 and macd_bull:
        result.update(signal="BUY", reason="SMA7 above SMA25, RSI < 70, MACD bullish")
    elif sma_fast < sma_slow and rsi > 30 and not macd_bull:
        result.update(signal="SELL", reason="SMA7 below SMA25, RSI > 30, MACD bearish")
    else:
        result.update(signal="WAIT", reason="indicators conflict")
    return result


def market_bias(signals: dict) -> dict:
    """Combine per-timeframe signals into one weighted bias + confidence."""
    score_map = {"BUY": 1.0, "SELL": -1.0, "WAIT": 0.0}
    total_w = sum(TIMEFRAME_WEIGHTS.get(tf, 1.0) for tf in signals)
    score = sum(
        score_map[s["signal"]] * TIMEFRAME_WEIGHTS.get(tf, 1.0)
        for tf, s in signals.items()
    ) / total_w

    if score >= 0.6:
        label = "Strongly Bullish"
    elif score >= 0.2:
        label = "Bullish"
    elif score <= -0.6:
        label = "Strongly Bearish"
    elif score <= -0.2:
        label = "Bearish"
    else:
        label = "Neutral"

    # Confidence: how many of the 3 sub-indicators per timeframe (trend,
    # MACD, RSI side) agree with the dominant direction.
    votes = []
    for s in signals.values():
        votes.append(1 if s.get("trend") == "Up" else -1 if s.get("trend") == "Down" else 0)
        votes.append(1 if s["macd_bull"] else -1)
        votes.append(1 if s["rsi"] >= 50 else -1)
    direction = 1 if score >= 0 else -1
    agree = sum(1 for v in votes if v == direction)
    confidence = round(100 * agree / len(votes)) if votes else 0
    return {"score": score, "label": label, "confidence": confidence}


def compute_market_score(signals: dict, news_score, fng_df,
                         deriv_score=None, onchain_score=None) -> dict:
    """Nihai Market Score (0-100), 5 bilesen:
    teknik %40 + turev %15 + haber %15 + Fear&Greed %15 + on-chain %15.

    Verisi olmayan bilesen notr (50) sayilir ve raporda "veri yok" gorunur.
    """
    # Teknik bilesen: BUY=100, WAIT=50, SELL=0 (zaman dilimi agirlikli)
    sig_val = {"BUY": 100.0, "WAIT": 50.0, "SELL": 0.0}
    total_w = sum(TIMEFRAME_WEIGHTS.get(tf, 1.0) for tf in signals)
    technical = sum(sig_val[s["signal"]] * TIMEFRAME_WEIGHTS.get(tf, 1.0)
                    for tf, s in signals.items()) / total_w

    news = (news_score + 100) / 2 if news_score is not None else 50.0
    fng = float(fng_df["value"].iloc[-1]) if fng_df is not None else 50.0
    deriv = float(deriv_score) if deriv_score is not None else 50.0
    onchain = float(onchain_score) if onchain_score is not None else 50.0

    score = (SCORE_WEIGHTS["technical"] * technical
             + SCORE_WEIGHTS["derivatives"] * deriv
             + SCORE_WEIGHTS["news"] * news
             + SCORE_WEIGHTS["fng"] * fng
             + SCORE_WEIGHTS["onchain"] * onchain)

    if score >= 70:
        verdict = "Strongly Bullish"
    elif score >= 57.5:
        verdict = "Bullish"
    elif score > 42.5:
        verdict = "Neutral"
    elif score > 30:
        verdict = "Bearish"
    else:
        verdict = "Strongly Bearish"

    # Guven: bilesenlerin ayni yonu gosterme orani (50 = notr referans)
    directions = [np.sign(technical - 50)]
    if news_score is not None:
        directions.append(np.sign(news - 50))
    if fng_df is not None:
        directions.append(np.sign(fng - 50))
    if deriv_score is not None:
        directions.append(np.sign(deriv - 50))
    if onchain_score is not None:
        directions.append(np.sign(onchain - 50))
    non_zero = [d for d in directions if d != 0]
    dominant = np.sign(score - 50)
    if dominant == 0 or not non_zero:
        confidence = 50
    else:
        confidence = round(100 * sum(1 for d in non_zero if d == dominant)
                           / len(directions))
    return {"score": round(score, 1), "verdict": verdict,
            "confidence": confidence,
            "components": {
                "technical": round(technical, 1),
                "derivatives": round(deriv, 1) if deriv_score is not None else None,
                "news": round(news, 1) if news_score is not None else None,
                "fng": round(fng, 1) if fng_df is not None else None,
                "onchain": round(onchain, 1) if onchain_score is not None else None,
            }}


def explain_market_score(signals: dict, ms: dict, news_score, fng_df,
                         deriv_score=None, onchain_score=None,
                         macro_regime=None) -> str:
    """Hangi gostergeler ayni yonde, hangileri celisiyor — sade Turkce.
    Turev + on-chain + makro baglami da nihai karara dahil edilir."""
    bullish, bearish = [], []
    for tf, s in signals.items():
        (bullish if s["trend_class"].endswith("Uptrend") else
         bearish if s["trend_class"].endswith("Downtrend") else []).append(
            f"{tf} trendi ({s['trend_class']})")
        (bullish if s["macd_bull"] else bearish).append(f"{tf} MACD")
    if news_score is not None:
        (bullish if news_score > 5 else bearish if news_score < -5 else []
         ).append(f"haber duygu skoru ({news_score:+d})")
    if fng_df is not None:
        fng = int(fng_df["value"].iloc[-1])
        label = fng_df["label"].iloc[-1]
        (bullish if fng > 55 else bearish if fng < 45 else []).append(
            f"Fear&Greed {fng} ({label})")
    if deriv_score is not None:
        (bullish if deriv_score > 55 else bearish if deriv_score < 45 else []
         ).append(f"turev piyasa dengesi ({deriv_score:.0f}/100)")
    if onchain_score is not None:
        (bullish if onchain_score > 55 else bearish if onchain_score < 45
         else []).append(f"on-chain aktivite ({onchain_score:.0f}/100)")
    if macro_regime == "Risk-ON":
        bullish.append("makro ortam (Risk-ON)")
    elif macro_regime == "Risk-OFF":
        bearish.append("makro ortam (Risk-OFF)")

    def fmt(key):
        v = ms["components"].get(key)
        return "veri yok" if v is None else f"{v}"

    lines = [f"Nihai Market Score: {ms['score']}/100 → {ms['verdict']} "
             f"(guven %{ms['confidence']})"]
    lines.append(f"Bilesenler → Teknik: {fmt('technical')}/100 (%40), "
                 f"Turev: {fmt('derivatives')} (%15), "
                 f"Haber: {fmt('news')} (%15), "
                 f"Fear&Greed: {fmt('fng')} (%15), "
                 f"On-chain: {fmt('onchain')} (%15)"
                 + (f" · Makro rejim: {macro_regime} (baglam, skora dahil "
                    "degil)" if macro_regime else ""))
    if bullish:
        lines.append("Yukari yonu destekleyenler: " + ", ".join(bullish) + ".")
    if bearish:
        lines.append("Asagi yonu destekleyenler: " + ", ".join(bearish) + ".")
    if bullish and bearish:
        lines.append("Gostergeler celisiyor — boyle zamanlarda deneyimli "
                     "yatirimcilar genellikle net bir trend olusana kadar bekler.")
    return "\n".join(lines)


# ============================================================================
# Charts
# ============================================================================
def _mpf_style():
    mc = mpf.make_marketcolors(up=C_UP, down=C_DOWN, edge="inherit",
                               wick="inherit", volume="in")
    return mpf.make_mpf_style(marketcolors=mc, gridstyle=":",
                              gridcolor="#dddddd", facecolor="white",
                              figcolor="white", rc={"font.size": 9})


def plot_indicator_chart(df: pd.DataFrame, tf: str, path: Path):
    """Candles + SMA/EMA/Bollinger, RSI panel, MACD panel, volume panel."""
    aps = []
    for col, color, label in [
        ("SMA7", C_SMA7, "SMA 7"), ("SMA25", C_SMA25, "SMA 25"),
        ("SMA99", C_SMA99, "SMA 99"), ("EMA12", C_EMA12, "EMA 12"),
        ("EMA26", C_EMA26, "EMA 26"),
    ]:
        if df[col].notna().any():
            aps.append(mpf.make_addplot(df[col], color=color, width=1.1,
                                        label=label))
    for col in ("BB_upper", "BB_lower"):
        if df[col].notna().any():
            aps.append(mpf.make_addplot(df[col], color="#999999", width=0.9,
                                        linestyle="--"))

    # BUY / SELL arrows at SMA crossovers that pass the RSI + MACD filters
    cross_up, cross_down = cross_points(df["SMA7"], df["SMA25"])
    buys = df["Low"].where(cross_up & (df["RSI14"] < 70)
                           & (df["MACD"] > df["MACD_signal"])) * 0.997
    sells = df["High"].where(cross_down & (df["RSI14"] > 30)
                             & (df["MACD"] < df["MACD_signal"])) * 1.003
    if buys.notna().any():
        aps.append(mpf.make_addplot(buys, type="scatter", marker="^",
                                    markersize=130, color="green", label="BUY"))
    if sells.notna().any():
        aps.append(mpf.make_addplot(sells, type="scatter", marker="v",
                                    markersize=130, color="red", label="SELL"))

    # RSI panel with 70/30 guide lines
    aps.append(mpf.make_addplot(df["RSI14"], panel=1, color=C_SMA99,
                                width=1.2, ylabel="RSI", ylim=(0, 100)))
    for level, color in ((70, C_DOWN), (30, C_UP)):
        aps.append(mpf.make_addplot(pd.Series(level, index=df.index), panel=1,
                                    color=color, width=0.8, linestyle="--"))

    # MACD panel: line, signal, histogram split by sign (all on ONE axis)
    aps.append(mpf.make_addplot(df["MACD"], panel=2, color=C_SMA7,
                                width=1.2, ylabel="MACD", secondary_y=False))
    aps.append(mpf.make_addplot(df["MACD_signal"], panel=2, color=C_SMA25,
                                width=1.0, secondary_y=False))
    hist_pos = df["MACD_hist"].where(df["MACD_hist"] >= 0)
    hist_neg = df["MACD_hist"].where(df["MACD_hist"] < 0)
    if hist_pos.notna().any():
        aps.append(mpf.make_addplot(hist_pos, panel=2, type="bar",
                                    color=C_UP, alpha=0.55, secondary_y=False))
    if hist_neg.notna().any():
        aps.append(mpf.make_addplot(hist_neg, panel=2, type="bar",
                                    color=C_DOWN, alpha=0.55, secondary_y=False))

    fill = None
    if df["BB_upper"].notna().any():
        fill = dict(y1=df["BB_lower"].values, y2=df["BB_upper"].values,
                    alpha=0.07, color=C_SMA7)

    # Forex modunda hacim paneli cizilmez (Yahoo forex hacmi guvenilmez)
    show_volume = MARKET_TYPE != "forex"
    vol_kwargs = (dict(volume=True, volume_panel=3,
                       panel_ratios=(6, 2, 2, 1.5)) if show_volume
                  else dict(volume=False, panel_ratios=(6, 2, 2)))
    fig, axes = mpf.plot(
        df, type="candle", style=_mpf_style(), addplot=aps,
        fill_between=fill, figsize=(14, 11), returnfig=True,
        title=f"\n{SYMBOL} {tf} — price, Bollinger(20,2), RSI(14), MACD(12,26,9)",
        xrotation=15, **vol_kwargs,
    )
    axes[0].legend(loc="upper left", fontsize=8, ncol=4, framealpha=0.9)
    axes[2].set_yticks([30, 50, 70])  # declutter RSI axis
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def plot_sr_chart(df: pd.DataFrame, supports, resistances, tf: str, path: Path):
    """Daily candles with horizontal support/resistance lines."""
    levels = supports + resistances
    colors = [C_UP] * len(supports) + [C_DOWN] * len(resistances)
    aps = []
    if df["SMA25"].notna().any():
        aps.append(mpf.make_addplot(df["SMA25"], color=C_SMA25, width=1.1,
                                    label="SMA 25"))
    fig, axes = mpf.plot(
        df, type="candle", style=_mpf_style(), addplot=aps or None,
        volume=MARKET_TYPE != "forex", figsize=(14, 8), returnfig=True,
        hlines=dict(hlines=levels, colors=colors, linestyle="--",
                    linewidths=1.1) if levels else None,
        title=f"\n{SYMBOL} {tf} — support (green) / resistance (red)",
        xrotation=15,
    )
    for lvl in supports:
        axes[0].annotate(f"S {lvl:,.0f}", xy=(0.5, lvl), color=C_UP,
                         fontsize=8, va="bottom")
    for lvl in resistances:
        axes[0].annotate(f"R {lvl:,.0f}", xy=(0.5, lvl), color=C_DOWN,
                         fontsize=8, va="bottom")
    if aps:
        axes[0].legend(loc="upper left", fontsize=8)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


# ============================================================================
# Gelismis teknik sinyaller (saf OHLC matematigi — ek veri kaynagi gerekmez)
# ============================================================================
def _swing_points(df: pd.DataFrame, k: int = 3):
    """(index, deger) listeleri olarak swing tepe/dipleri dondurur."""
    highs, lows = [], []
    H, L = df["High"], df["Low"]
    for i in range(k, len(df) - k):
        if H.iloc[i] >= H.iloc[i - k:i + k + 1].max():
            highs.append((i, float(H.iloc[i])))
        if L.iloc[i] <= L.iloc[i - k:i + k + 1].min():
            lows.append((i, float(L.iloc[i])))
    return highs, lows


def detect_rsi_divergence(df: pd.DataFrame, lookback: int = 60) -> list:
    """Klasik (regular) RSI uyumsuzlugu: fiyat ve RSI zit yonlu dip/tepe
    yapiyorsa trend donusu sinyali olabilir."""
    sub = df.tail(lookback).reset_index(drop=True)
    if sub["RSI14"].isna().all():
        return []
    highs, lows = _swing_points(sub)
    found = []
    # Bullish: fiyat DAHA DUSUK dip yapar ama RSI DAHA YUKSEK dip yapar
    if len(lows) >= 2:
        (i1, p1), (i2, p2) = lows[-2], lows[-1]
        r1, r2 = sub["RSI14"].iloc[i1], sub["RSI14"].iloc[i2]
        if p2 < p1 and r2 > r1 and pd.notna(r1) and pd.notna(r2):
            found.append("Regular BULLISH divergence: fiyat dusuk dip, RSI "
                         f"yuksek dip ({r1:.0f}→{r2:.0f}) — dusus ivmesi "
                         "zayifliyor olabilir")
    # Bearish: fiyat DAHA YUKSEK tepe yapar ama RSI DAHA DUSUK tepe yapar
    if len(highs) >= 2:
        (i1, p1), (i2, p2) = highs[-2], highs[-1]
        r1, r2 = sub["RSI14"].iloc[i1], sub["RSI14"].iloc[i2]
        if p2 > p1 and r2 < r1 and pd.notna(r1) and pd.notna(r2):
            found.append("Regular BEARISH divergence: fiyat yuksek tepe, RSI "
                         f"dusuk tepe ({r1:.0f}→{r2:.0f}) — yukselis ivmesi "
                         "zayifliyor olabilir")
    return found


def detect_candle_patterns(df: pd.DataFrame, n: int = 5) -> list:
    """Son n mumda formasyon tarar: engulfing, doji, pin bar. Kutuphanesiz,
    saf OHLC matematigi."""
    out = []
    for i in range(max(1, len(df) - n), len(df)):
        o, h, l, c = (float(df["Open"].iloc[i]), float(df["High"].iloc[i]),
                      float(df["Low"].iloc[i]), float(df["Close"].iloc[i]))
        po, pc = float(df["Open"].iloc[i - 1]), float(df["Close"].iloc[i - 1])
        rng, body = h - l, abs(c - o)
        if rng <= 0:
            continue
        date = df.index[i].strftime("%m-%d %H:%M")
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)
        # Doji: govde toplam araligin %10'undan kucuk = kararsizlik
        if body <= 0.1 * rng:
            out.append((date, "Doji (kararsizlik)"))
        # Pin bar / hammer: uzun alt fitil = alicilar dusuk fiyati reddetti
        elif lower_wick >= 2 * body and upper_wick <= body:
            out.append((date, "Pin bar / Hammer (bullish reddetme)"))
        # Shooting star: uzun ust fitil = saticilar yuksek fiyati reddetti
        elif upper_wick >= 2 * body and lower_wick <= body:
            out.append((date, "Shooting star (bearish reddetme)"))
        # Engulfing: govde onceki mumun govdesini tamamen yutar
        if c > o and pc < po and c >= po and o <= pc:
            out.append((date, "Bullish engulfing (yutan boga)"))
        elif c < o and pc > po and c <= po and o >= pc:
            out.append((date, "Bearish engulfing (yutan ayi)"))
    return out


def find_liquidity_zones(df: pd.DataFrame, tolerance: float = 0.001,
                         window: int = 100) -> dict:
    """SMC tarzi likidite havuzlari: esit tepeler / esit dipler (%0.1
    tolerans). Esit seviyelerin hemen otesinde stop emirleri birikir; fiyat
    oraya 'stop avina' gidebilir."""
    sub = df.tail(window)
    highs, lows = _swing_points(sub.reset_index(drop=True))

    def equal_levels(points):
        levels = []
        vals = sorted(v for _, v in points)
        cluster = []
        for v in vals:
            if cluster and (v - cluster[-1]) / cluster[-1] > tolerance:
                if len(cluster) >= 2:  # en az 2 esit seviye = havuz
                    levels.append(float(np.mean(cluster)))
                cluster = []
            cluster.append(v)
        if len(cluster) >= 2:
            levels.append(float(np.mean(cluster)))
        return levels

    price = float(df["Close"].iloc[-1])
    eq_highs = equal_levels(highs)
    eq_lows = equal_levels(lows)
    return {"above": [l for l in eq_highs if l > price],
            "below": [l for l in eq_lows if l < price]}


def print_advanced_signals(frames: dict, setup_tf: str):
    """Gelismis sinyalleri (divergence, formasyon, likidite) yazdirir."""
    print("\n--- Gelismis Teknik Sinyaller " + "-" * 48)
    tfs = [tf for tf in ("4h", "1d") if tf in frames] or [setup_tf]
    any_out = False
    for tf in tfs:
        for d in detect_rsi_divergence(frames[tf]):
            print(f"  [{tf}] {d}")
            any_out = True
        pats = detect_candle_patterns(frames[tf])
        if pats:
            print(f"  [{tf}] Son 5 mumda formasyonlar: "
                  + ", ".join(f"{name} ({date})" for date, name in pats))
            any_out = True
    zones = find_liquidity_zones(frames[setup_tf])
    if zones["above"] or zones["below"]:
        any_out = True
        if zones["above"]:
            print("  Likidite havuzu USTTE (esit tepeler): "
                  + ", ".join(f"{l:,.0f}" for l in zones["above"][:3])
                  + " → uzerinde stop avi (stop hunt) riski")
        if zones["below"]:
            print("  Likidite havuzu ALTTA (esit dipler): "
                  + ", ".join(f"{l:,.0f}" for l in zones["below"][:3])
                  + " → altinda stop avi (stop hunt) riski")
    if not any_out:
        print("  Su an kayda deger divergence/formasyon/likidite sinyali yok.")
    return zones


# ============================================================================
# Piyasa tipine ozel raporlar (endeks / ETF / doviz)
# ============================================================================
def print_index_report(df_1d: pd.DataFrame, symbol: str):
    """Endeksler icin: temel analiz karti YOKTUR (P/E endekste anlamsizdir);
    onun yerine YTD, zirveden uzaklik ve ardisik gun sayaci gosterilir."""
    close = df_1d["Close"]
    print("\n--- Endeks Raporu " + "-" * 60)

    # YTD (yilbasindan bu yana) performans
    this_year = close[close.index.year == close.index[-1].year]
    if len(this_year) > 1:
        ytd = (this_year.iloc[-1] / this_year.iloc[0] - 1) * 100
        color = GREEN if ytd >= 0 else RED
        print(f"YTD performans: {color}{ytd:+.2f}%{RESET}")

    ath = float(df_1d["High"].max())
    print(f"Zirveden uzaklik (pencere ATH {ath:,.0f}): "
          f"{(close.iloc[-1] / ath - 1) * 100:+.1f}%")

    # Ardisik yukari/asagi gun sayisi
    diff = close.diff().dropna()
    streak, direction = 0, 0
    for d in reversed(diff.tolist()):
        s = 1 if d > 0 else -1 if d < 0 else 0
        if streak == 0:
            direction = s
        if s == direction and s != 0:
            streak += 1
        else:
            break
    if direction > 0:
        print(f"Ardisik yukari gun: {streak}")
    elif direction < 0:
        print(f"Ardisik asagi gun: {streak}")

    # VIX ozel yorumu: "korku endeksi" diger varliklar icin sinyal tasir
    if symbol.upper() == "^VIX":
        v = float(close.iloc[-1])
        if v > 30:
            msg = ("VIX 30 UZERINDE = piyasada yuksek korku. Hisse/kripto "
                   "gibi riskli varliklarda sert dalgalanma beklenir; "
                   "tarihsel olarak asiri korku donemleri dip bolgelerine "
                   "denk gelebilir ama volatilite cok yuksektir.")
        elif v < 15:
            msg = ("VIX 15 ALTINDA = asiri rahatlik (complacency). Piyasa "
                   "riski fiyatlamiyor olabilir; ani soklara karsi "
                   "kirilganlik artar.")
        else:
            msg = "VIX normal bantta (15-30): olagan piyasa volatilitesi."
        print(f"VIX = {v:.1f} → {msg}")


def print_etf_report(symbol: str, df_1d: pd.DataFrame):
    """ETF'ler icin: masraf orani, buyukluk, temettu, kategori + tracking."""
    print("\n--- ETF Raporu " + "-" * 63)
    info = fetch_yf_info(symbol)

    def show(label, key, fmt=None):
        val = info.get(key)
        if val in (None, ""):
            print(f"{label}: veri yok")
        else:
            print(f"{label}: {fmt(val) if fmt else val}")

    # yfinance surumune gore bu alanlar bazen oran (0.0009), bazen yuzde
    # (0.09) olarak gelir; cok kucuk degerleri oran kabul edip %'ye ceviririz.
    def as_pct(v, frac_threshold):
        return f"%{v * 100:.2f}" if v < frac_threshold else f"%{v:.2f}"

    show("Masraf orani (expense ratio)", "netExpenseRatio",
         lambda v: as_pct(v, 0.01))
    show("Toplam varlik (AUM)", "totalAssets", lambda v: f"${v:,.0f}")
    show("Temettu verimi", "dividendYield", lambda v: as_pct(v, 0.05))
    show("Fon kategorisi", "category")

    under = ETF_UNDERLYING.get(symbol.upper())
    if under:
        u_sym, u_name = under
        print(f"Bu ETF sunu takip eder: {u_name} ({u_sym})")
        # Tracking dogrulugu: ayni donemde ETF ve dayanagin getirisi kiyaslanir
        u_close = fetch_yf_closes(u_sym, 365)
        etf_close = df_1d["Close"].copy()
        etf_close.index = etf_close.index.normalize()
        both = pd.concat([etf_close.rename("etf"), u_close.rename("under")],
                         axis=1).dropna()
        if len(both) >= 30:
            r_etf = (both["etf"].iloc[-1] / both["etf"].iloc[0] - 1) * 100
            r_und = (both["under"].iloc[-1] / both["under"].iloc[0] - 1) * 100
            corr = both.pct_change().corr().iloc[0, 1]
            print(f"Tracking ({len(both)} gun): ETF {r_etf:+.2f}% vs dayanak "
                  f"{r_und:+.2f}% → fark {r_etf - r_und:+.2f} puan, gunluk "
                  f"getiri korelasyonu {corr:.3f}")
        else:
            print("Tracking kiyasi icin dayanak verisi alinamadi.")


def fx_session_note() -> str:
    """UTC saatine gore aktif forex seansi. En cok hareket London+NY
    cakismasindadir (~13:00-16:30 UTC)."""
    hour = pd.Timestamp.now(tz="UTC").hour
    active = []
    if hour < 9:
        active.append("Asya (Tokyo)")
    if 7 <= hour < 16:
        active.append("Londra")
    if 12 <= hour < 21:
        active.append("New York")
    if not active:
        active.append("seans arasi (dusuk likidite)")
    note = f"Aktif seans(lar) [UTC {hour:02d}:xx]: " + " + ".join(active)
    if 12 <= hour < 16:
        note += " — LONDRA+NY CAKISMASI: gunun en hareketli saatleri."
    else:
        note += ". Not: en cok hareket Londra+NY cakismasinda olur (~13-16 UTC)."
    return note


def print_forex_report(frames: dict, symbol: str, ticker: dict):
    """Doviz ciftleri icin: ters kur, TRY ozeli ve seans bilgisi."""
    print("\n--- Doviz Raporu " + "-" * 61)
    price = ticker["price"]
    pair = symbol.replace("=X", "").upper()
    base, quote = (pair[:3], pair[3:6]) if len(pair) >= 6 else (pair, "")
    print(f"{base}/{quote}: {price:.4f}   |   ters kur {quote}/{base}: "
          f"{1 / price:.6f}")

    # TRY ciftleri: yillik deger kaybi/kazanci — alim gucu perspektifi
    if "TRY" in pair:
        close = frames["1d"]["Close"]
        if len(close) > 252:
            yearly = (close.iloc[-1] / close.iloc[-253] - 1) * 100
            if yearly > 0:
                print(f"{RED}TL son 1 yilda {base} karsisinda %{yearly:.1f} "
                      f"deger KAYBETTI{RESET} (kur yukseldi)")
            else:
                print(f"{GREEN}TL son 1 yilda {base} karsisinda "
                      f"%{-yearly:.1f} deger KAZANDI{RESET} (kur dustu)")

    print(fx_session_note())
    print("Not: forex hacim verisi (Yahoo) guvenilir degildir; hacim "
          "gostergeleri bu modda devre disidir.")


def plot_try_5y(symbol: str, path: Path):
    """TRY ciftleri icin 5 yillik haftalik trend grafigi."""
    df = fetch_yf_klines(symbol, "1w", 260)  # ~5 yil haftalik
    pair = symbol.replace("=X", "")
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(df.index, df["Close"], color=C_SMA7, linewidth=1.6)
    total = (df["Close"].iloc[-1] / df["Close"].iloc[0] - 1) * 100
    ax.set_title(f"{pair} — 5 yillik trend ({total:+.0f}%)")
    ax.grid(linestyle=":", color="#dddddd")
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate(rotation=20)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return True


# ============================================================================
# Coklu varlik karsilastirma modu (COMPARE_MODE)
# ============================================================================
def run_compare_mode(assets=None, days: int = COMPARE_PERIOD_DAYS):
    """Secilen varliklari 100'e normalize edip tek grafikte kiyaslar.

    Soru sudur: "X gun once hepsine esit para yatirsaydim bugun hangisi
    kacta olurdu?" Ayrica korelasyon matrisi ve performans siralamasi basar.
    """
    assets = assets or COMPARE_ASSETS
    print("\n" + "=" * 78)
    print(f"  COKLU VARLIK KARSILASTIRMASI — son {days} gun, hepsi 100'den baslar")
    print("=" * 78)

    closes = {}
    for sym in assets:
        s = fetch_yf_closes(sym, days)
        if len(s) >= 30:
            closes[sym] = s
        else:
            print(f"[uyari] {sym} icin yeterli veri yok — kiyastan cikarildi")
    if len(closes) < 2:
        print("[uyari] Karsilastirma icin en az 2 varlik verisi gerekli.")
        return None

    # Ortak tarihlere hizala (farkli borsalarin tatil gunleri icin ffill)
    df = pd.DataFrame(closes).ffill().dropna()
    norm = df / df.iloc[0] * 100

    # Tek grafik — sabit sirali kategorik renkler, dogrudan etiketli
    palette = [C_SMA7, C_EMA12, C_SMA25, C_SMA99]  # mavi, yesil, sari, mor
    fig, ax = plt.subplots(figsize=(11, 6))
    for i, col in enumerate(norm.columns):
        color = palette[i % len(palette)]
        ax.plot(norm.index, norm[col], color=color, linewidth=1.7, label=col)
        ax.annotate(f"{col} ({norm[col].iloc[-1]:.0f})",
                    xy=(norm.index[-1], norm[col].iloc[-1]),
                    xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=9, color=color)
    ax.axhline(100, color="#999999", linewidth=0.8, linestyle="--")
    ax.set_title(f"Esit yatirim kiyasi — {days} gun once 100 birim "
                 "yatirilsaydi bugun kacta olurdu?")
    ax.set_ylabel("Normalize deger (baslangic = 100)")
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(linestyle=":", color="#dddddd")
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate(rotation=20)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / "compare_normalized.png"
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    print(f"Grafik kaydedildi: {path}")

    # Korelasyon matrisi (gunluk getiriler): +1 birlikte hareket, -1 zit
    corr = df.pct_change().corr().round(2)
    print("\nGunluk getiri korelasyon matrisi:")
    print(tabulate(corr, headers="keys", showindex=True,
                   tablefmt="rounded_grid"))
    print("(+1'e yakin = birlikte hareket ederler; 0 = iliskisiz; "
          "-1'e yakin = zit yonlu. Portfoy cesitlendirmesi dusuk "
          "korelasyonla saglanir.)")

    # 30g / 90g / 1y performans siralamasi
    rows = []
    for col in df.columns:
        s = df[col]
        row = [col]
        for n in (30, 90, len(s) - 1):
            if len(s) > n:
                chg = (s.iloc[-1] / s.iloc[-1 - n] - 1) * 100
                row.append(f"{chg:+.1f}%")
            else:
                row.append("n/a")
        rows.append(row)
    rows.sort(key=lambda r: float(r[-1].rstrip("%").replace("+", ""))
              if r[-1] != "n/a" else -1e9, reverse=True)
    print("\nPerformans siralamasi:")
    print(tabulate(rows, headers=["Varlik", "30d", "90d", f"{days}d"],
                   tablefmt="rounded_grid"))
    return norm


# ============================================================================
# Trade Setup Engine — EGITIM AMACLI SIMULASYON (gercek emir yok)
# ============================================================================
#
# Kavramlar (yeni baslayanlar icin):
#   R (risk birimi): giris ile stop-loss arasindaki mesafedir. Kar hedefleri
#     bunun katlari olarak olculur: TP2 = 2R demek "riskimin 2 kati kar".
#   R:R (risk/odul orani): 1:2 demek 1 birim risk karsiliginda 2 birim
#     potansiyel kar. Uzun vadede kazanmanin sirri yuksek R:R + disiplindir.
#   Pozisyon buyuklugu: "kac dolarlik alayim?" sorusunun cevabi asla his
#     degildir; formulu: riske edilecek tutar / stop mesafesi yuzdesi.
#   Likidasyon: kaldiracli islemde zarar teminati eritirse borsa pozisyonu
#     zorla kapatir. Kaldirac buyudukce likidasyon fiyati girise yaklasir —
#     10x ve uzeri kaldirac istatistiksel olarak cogu bireysel hesabi sifirlar.


def check_risk_rules(df: pd.DataFrame, signals: dict, fng_df) -> list:
    """Islem oncesi risk filtreleri. Bos liste = engel yok."""
    blocks = []

    # Gunluk zarar limiti: %3 asilirsa o gun islem ACILMAZ
    if SIM_DAILY_PNL <= -DAILY_LOSS_LIMIT:
        blocks.append(f"Gunluk zarar limiti asildi ({SIM_DAILY_PNL:+.1%}) — "
                      "TRADING PAUSED FOR TODAY")

    # Ayni anda en fazla MAX_OPEN_SETUPS acik kurulum
    if OPEN_SETUP_COUNT >= MAX_OPEN_SETUPS:
        blocks.append(f"Acik kurulum limiti dolu ({OPEN_SETUP_COUNT}/"
                      f"{MAX_OPEN_SETUPS}) — yeni kurulum acilmaz")

    # Volatilite filtresi: ATR, 20 periyot ortalamasinin 2 katini asarsa
    # piyasa "kaotik" demektir; kenardan izlemek daha guvenlidir.
    atr = df["ATR14"]
    atr_avg20 = atr.rolling(20).mean().iloc[-1]
    if pd.notna(atr_avg20) and atr.iloc[-1] > 2 * atr_avg20:
        blocks.append(f"ATR ({atr.iloc[-1]:,.0f}) 20-periyot ortalamasinin "
                      f"({atr_avg20:,.0f}) 2 katindan buyuk — volatilite asiri")

    # Asiri korku/acgozluluk + celisen teknikler = tuzak riski
    if fng_df is not None:
        fng = int(fng_df["value"].iloc[-1])
        sigs = {s["signal"] for s in signals.values()}
        if (fng <= 20 or fng >= 80) and "BUY" in sigs and "SELL" in sigs:
            blocks.append(f"Fear&Greed asiri bolgede ({fng}) ve zaman "
                          "dilimleri celisiyor — no-trade filtresi devrede")
    return blocks


def _nearest(levels, price, below: bool):
    """Fiyata en yakin destek (below=True) veya direnc (below=False)."""
    pool = [l for l in levels if (l < price if below else l > price)]
    if not pool:
        return None
    return max(pool) if below else min(pool)


def build_trade_setup(df: pd.DataFrame, signals: dict, ms: dict,
                      supports: list, resistances: list) -> dict:
    """Yon + giris + stop + hedefler + boyut + kaldirac oneren kurulum.

    Gecersiz/dusuk kaliteli kurulumda {'skip_reason': ...} doner.
    """
    price = float(df["Close"].iloc[-1])
    atr = float(df["ATR14"].iloc[-1])
    atr_avg20 = float(df["ATR14"].rolling(20).mean().iloc[-1])

    # 1) Yon: Market Score'a gore (57.5+ long bolgesi, 42.5- short bolgesi)
    if ms["score"] >= 57.5:
        direction = "LONG"
    elif ms["score"] <= 42.5:
        direction = "SHORT"
    else:
        return {"skip_reason": f"Market Score {ms['score']} notr bolgede "
                               "(42.5-57.5) — NO TRADE"}

    # 2) Guc: zaman dilimi sinyallerinin uyumuna gore
    agree = sum(1 for s in signals.values()
                if s["signal"] == ("BUY" if direction == "LONG" else "SELL"))
    strength = ("Strong" if agree >= 3 else
                "Moderate" if agree == 2 else "Weak")

    long = direction == "LONG"

    # 2b) Coklu zaman dilimi teyidi (confluence): "Strong" etiketi ancak
    # 1d trend yonu + giris zaman diliminin (4h varsa) sinyali ayni yonu
    # gosterirse gecerlidir. Celisen dilimler gucu "Weak"e dusurur.
    entry_tf = "4h" if "4h" in signals else "1h"
    trend_1d = signals.get("1d", {}).get("trend_class", "")
    aligned_1d = (trend_1d.endswith("Uptrend") if long
                  else trend_1d.endswith("Downtrend"))
    entry_match = (signals.get(entry_tf, {}).get("signal")
                   == ("BUY" if long else "SELL"))
    if aligned_1d and entry_match:
        pass  # teyit tam — mevcut guc etiketi gecerli
    elif aligned_1d or entry_match:
        if strength == "Strong":
            strength = "Moderate"  # kismi teyit: Strong verilemez
    else:
        strength = "Weak"  # 1d ve giris dilimi ikisi de celisiyor

    # 3) Giris bolgesi: long icin "en yakin destek → guncel fiyat" araligi.
    #    Destek cok uzaktaysa (>%3) ATR tabanli bir geri cekilme bolgesi kullan.
    level = _nearest(supports if long else resistances, price, below=long)
    if level is None or abs(price - level) / price > 0.03:
        level = price - 0.5 * atr if long else price + 0.5 * atr
    zone = (min(level, price), max(level, price))
    entry = (zone[0] + zone[1]) / 2  # hesaplarda bolge ortasi kullanilir

    # Giris tipi: fiyat bolge kenarina zaten yakinsa Market, degilse Limit
    # (geri cekilme bekle). 0.25×ATR "yakin" esigidir.
    if abs(price - entry) <= 0.25 * atr:
        entry_type = "Market (fiyat zaten bolgede)"
    else:
        entry_type = f"Limit — ${entry:,.0f} seviyesine geri cekilme bekle"

    # 4) Stop-loss: ATR tabanli (birincil) + yapi tabanli (alternatif)
    sl_atr = entry - ATR_SL_MULT * atr if long else entry + ATR_SL_MULT * atr
    swing = (float(df["Low"].tail(10).min()) * 0.995 if long
             else float(df["High"].tail(10).max()) * 1.005)
    sl = sl_atr  # boyutlandirma birincil (ATR) stop ile yapilir
    r_dist = abs(entry - sl)
    if r_dist <= 0 or not np.isfinite(r_dist):
        return {"skip_reason": "stop mesafesi hesaplanamadi"}

    # Gecersizlik: birincil stopun otesinde GUNLUK KAPANIS = kurulum coptur
    invalidation = sl

    # 5) Kar hedefleri: TP1=1R, TP2=2R, TP3=3R; yakinda S/R varsa oraya "yapis"
    def snap(target):
        pool = resistances if long else supports
        for lvl in pool:
            if abs(lvl - target) / target < 0.01:  # %1 icindeyse seviyeye cek
                return lvl
        return target

    sign = 1 if long else -1
    tp1 = snap(entry + sign * 1 * r_dist)
    tp2 = snap(entry + sign * 2 * r_dist)
    tp3 = snap(entry + sign * 3 * r_dist)

    rr_tp2 = abs(tp2 - entry) / r_dist
    if rr_tp2 < 2.0:
        return {"skip_reason": f"R:R too low ({rr_tp2:.2f} < 2.0 @ TP2), skip"}

    # 6) Pozisyon boyutu: riske edilen tutar / stop mesafesi yuzdesi
    risk_pct = min(RISK_PER_TRADE, MAX_RISK_PER_TRADE)
    risk_usd = ACCOUNT_SIZE_USD * risk_pct
    sl_dist_pct = r_dist / entry
    size_usdt = risk_usd / sl_dist_pct
    size_btc = size_usdt / entry

    # 7) Kaldirac (muhafazakar): stop mesafesi × kaldirac, teminatin %30'unu
    #    asmamali. Ayrica ATR yuksekse 1x (spot) oner.
    lev_vol_cap = 0.30 / sl_dist_pct
    leverage = min(MAX_LEVERAGE, max(1.0, np.floor(lev_vol_cap * 10) / 10))
    atr_elevated = pd.notna(atr_avg20) and atr > 1.5 * atr_avg20
    if atr_elevated:
        leverage = 1.0
    # Piyasa tipi kurali: endeks/ETF/hisse icin HER ZAMAN 1x (spot);
    # kaldirac onerisi yalnizca kripto ve forex'te (tavan 3x) verilir.
    if MARKET_TYPE in ("index", "etf", "stock"):
        leverage = 1.0
    # Yaklasik likidasyon (izole marjin, bakim marjini ihmal edilmistir):
    # long icin giris × (1 - 1/kaldirac); 1x'te likidasyon fiili olarak yoktur.
    if leverage > 1.0:
        liq = entry * (1 - 1 / leverage) if long else entry * (1 + 1 / leverage)
        liq_dist_pct = (liq - entry) / entry * 100
    else:
        liq, liq_dist_pct = None, None

    reason = (f"Market Score {ms['score']} → {direction}; {agree}/"
              f"{len(signals)} zaman dilimi ayni yonde, "
              f"{'destek' if long else 'direnc'} ${level:,.0f} referans")

    # Likidite kontrolu: giris/stop, esit tepe-dip havuzuna cok yakinsa
    # "stop avi" uyarisi ekle (havuzlarin hemen otesi stop toplama bolgesidir)
    liq_warning = None
    zones = find_liquidity_zones(df)
    for lvl in zones["above"] + zones["below"]:
        if abs(lvl - entry) <= 0.5 * atr or abs(lvl - sl) <= 0.5 * atr:
            liq_warning = (f"Giris/stop, {lvl:,.0f} likidite havuzuna cok "
                           "yakin — STOP AVI (stop hunt) bolgesi; stop'u "
                           "havuzun biraz otesine koymayi dusun.")
            break

    return {
        "liq_warning": liq_warning,
        "direction": direction, "strength": strength,
        "confidence": ms["confidence"], "price": price,
        "zone": zone, "entry": entry, "entry_type": entry_type,
        "invalidation": invalidation,
        "sl": sl, "sl_atr": sl_atr, "sl_struct": swing,
        "sl_dist_pct": sl_dist_pct * 100,
        "tp1": tp1, "tp2": tp2, "tp3": tp3, "r_dist": r_dist,
        "rr_tp2": rr_tp2,
        "risk_pct": risk_pct, "risk_usd": risk_usd,
        "size_usdt": size_usdt, "size_btc": size_btc,
        "leverage": leverage, "atr_elevated": atr_elevated,
        "liq": liq, "liq_dist_pct": liq_dist_pct,
        "reason": reason,
    }


def print_trade_card(s: dict):
    """Kurulumu tek bakista okunur 'TRADE CARD' olarak yazdirir."""
    long = s["direction"] == "LONG"
    color = GREEN if long else RED
    line = "═" * 74
    print(f"\n╔{line}╗")
    print(f"║ TRADE CARD (SIMULASYON) — {color}{s['direction']}{RESET} "
          f"· {s['strength']} · guven %{s['confidence']}")
    print(f"╠{line}╣")
    print(f"║ Guncel fiyat : ${s['price']:,.2f}")
    print(f"║ Giris bolgesi: ${s['zone'][0]:,.0f} — ${s['zone'][1]:,.0f} "
          f"(hesap referansi ${s['entry']:,.0f})")
    print(f"║ Giris tipi   : {s['entry_type']}")
    print(f"║ Stop-loss    : ${s['sl']:,.0f}  ({s['sl_dist_pct']:.2f}% mesafe) "
          f"[ATR tabanli]")
    print(f"║   alternatif : ${s['sl_struct']:,.0f} [yapi tabanli: son swing "
          f"{'dip' if long else 'tepe'}]")
    print(f"║ Gecersizlik  : gunluk kapanis ${s['invalidation']:,.0f} "
          f"{'altinda' if long else 'ustunde'} kalirsa kurulum IPTAL")
    print(f"║ TP1 (1R)     : ${s['tp1']:,.0f}  → pozisyonun %50'sini kapat, "
          "stopu girise cek (breakeven)")
    print(f"║ TP2 (2R)     : ${s['tp2']:,.0f}  → %30 kapat "
          f"(R:R {s['rr_tp2']:.1f})")
    print(f"║ TP3 (3R)     : ${s['tp3']:,.0f}  → kalan %20 iz suren stopla")
    print(f"╠{line}╣")
    print(f"║ Pozisyon boyutu: ${s['size_usdt']:,.0f} USDT "
          f"({s['size_btc']:.5f} BTC)")
    print(f"║   formul: risk ${s['risk_usd']:.0f} "
          f"(hesap ${ACCOUNT_SIZE_USD:,.0f} × %{s['risk_pct']*100:.0f}) "
          f"/ stop mesafesi %{s['sl_dist_pct']:.2f} = ${s['size_usdt']:,.0f}")
    if MARKET_TYPE in ("index", "etf", "stock"):
        lev_note = " — bu piyasa tipinde SADECE 1x/spot onerilir"
    elif s["atr_elevated"]:
        lev_note = " (ATR yuksek → spot/1x onerildi)"
    else:
        lev_note = ""
    print(f"║ Kaldirac     : {s['leverage']:.1f}x{lev_note}")
    if s["liq"] is not None:
        print(f"║ Likidasyon   : ~${s['liq']:,.0f} "
              f"({s['liq_dist_pct']:+.1f}% girisden, yaklasik)")
    else:
        print("║ Likidasyon   : yok (1x / spot)")
    print(f"║ Gerekce      : {s['reason']}")
    if s.get("liq_warning"):
        print(f"║ ⚠ Likidite   : {s['liq_warning']}")
    print(f"╠{line}╣")
    print("║ ⚠ 10x+ kaldirac istatistiksel olarak cogu bireysel hesabi "
          "SIFIRLAR.")
    print("║ ⚠ Bu bir simulasyondur; gercek emir gonderilmez, tavsiye "
          "degildir.")
    print(f"╚{line}╝")


def backtest(df: pd.DataFrame, days: int = BACKTEST_DAYS) -> dict:
    """Sinyal mantigini son `days` gunluk mumda kosturur (long + short).

    Kurallar: sinyal mum kapanisinda uretilir, giris ERTESI mumun acilisinda
    yapilir (gelecegi gorme yok). Stop = giris ± 1.5×ATR, hedef = 2R.
    Ayni mumda hem stop hem hedef vurulursa stop sayilir (muhafazakar).
    Islem basina risk %1; kasa bilesik buyur/kuculur.
    """
    start = max(30, len(df) - days)  # gostergelerin isinmis olmasi icin
    equity = ACCOUNT_SIZE_USD
    peak, max_dd = equity, 0.0
    trades, open_trade = [], None

    for i in range(start, len(df)):
        bar = df.iloc[i]

        # Acik islemi yonet: once stop (muhafazakar), sonra hedef kontrolu
        if open_trade:
            t = open_trade
            hit_sl = (bar["Low"] <= t["sl"]) if t["long"] else (bar["High"] >= t["sl"])
            hit_tp = (bar["High"] >= t["tp"]) if t["long"] else (bar["Low"] <= t["tp"])
            r_result = None
            if hit_sl:
                r_result = -1.0
            elif hit_tp:
                r_result = 2.0
            if r_result is not None:
                equity *= 1 + r_result * RISK_PER_TRADE
                trades.append(r_result)
                open_trade = None
                peak = max(peak, equity)
                max_dd = max(max_dd, (peak - equity) / peak)
                continue  # ayni mumda yeni islem acma

        # Yeni sinyal: onceki mumun kapanisina kadarki veriyle uret
        if open_trade is None and i >= 30:
            sig = generate_signal(df.iloc[:i])["signal"]
            if sig in ("BUY", "SELL"):
                is_long = sig == "BUY"
                entry = float(bar["Open"])
                atr = float(df["ATR14"].iloc[i - 1])
                if not np.isfinite(atr) or atr <= 0:
                    continue
                sl = entry - ATR_SL_MULT * atr if is_long else entry + ATR_SL_MULT * atr
                r = abs(entry - sl)
                tp = entry + 2 * r if is_long else entry - 2 * r
                open_trade = {"long": is_long, "entry": entry, "sl": sl,
                              "tp": tp, "r": r}

    # Pencere sonunda hala acik islem varsa son kapanisla kapat
    if open_trade:
        t = open_trade
        last = float(df["Close"].iloc[-1])
        r_result = ((last - t["entry"]) if t["long"]
                    else (t["entry"] - last)) / t["r"]
        equity *= 1 + r_result * RISK_PER_TRADE
        trades.append(round(r_result, 2))
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)

    wins = [t for t in trades if t > 0]
    return {
        "n_trades": len(trades),
        "win_rate": 100 * len(wins) / len(trades) if trades else None,
        "avg_r": float(np.mean(trades)) if trades else None,
        "max_dd_pct": max_dd * 100,
        "final_equity": equity,
        "pnl_usd": equity - ACCOUNT_SIZE_USD,
        "pnl_pct": (equity / ACCOUNT_SIZE_USD - 1) * 100,
    }


def print_backtest(bt: dict):
    print(f"\n--- Backtest (son {BACKTEST_DAYS} gun, 1d sinyalleri, "
          f"%{RISK_PER_TRADE*100:.0f} risk/islem) " + "-" * 20)
    if bt["n_trades"] == 0:
        print("Bu pencerede hic islem sinyali olusmadi.")
        return
    color = GREEN if bt["pnl_usd"] >= 0 else RED
    print(tabulate([
        ["Islem sayisi", bt["n_trades"]],
        ["Kazanma orani", f"{bt['win_rate']:.0f}%"],
        ["Ortalama R", f"{bt['avg_r']:+.2f}"],
        ["Maksimum dusus (drawdown)", f"{bt['max_dd_pct']:.1f}%"],
        ["Simule P&L", f"{color}${bt['pnl_usd']:+,.2f} "
                       f"({bt['pnl_pct']:+.2f}%){RESET}"],
        ["Son kasa", f"${bt['final_equity']:,.2f}"],
    ], tablefmt="rounded_grid"))
    print("Not: backtest gecmis veriyle yapilan bir simulasyondur; gelecek "
          "performansi garanti etmez. Komisyon ve kayma (slippage) dahil "
          "edilmemistir.")


# ============================================================================
# Sanal portfoy & sinyal kayit defteri (signals_log.csv)
# ============================================================================
# Bot her calistiginda: (1) acik simule pozisyonlari guncel mumlara gore
# kontrol eder (TP2 = +2R, SL = -1R; ayni mumda ikisi de vurulduysa
# muhafazakar olarak SL sayilir), (2) yeni kurulum varsa deftere ekler,
# (3) kumulatif istatistik ve kasa (equity) grafigini basar.
LEDGER_COLUMNS = ["id", "timestamp", "symbol", "direction", "entry", "sl",
                  "tp1", "tp2", "tp3", "size_usdt", "risk_usd", "status",
                  "result_r", "closed_at", "balance_after"]


def load_ledger() -> pd.DataFrame:
    if LEDGER_FILE.exists():
        try:
            return pd.read_csv(LEDGER_FILE)
        except Exception as err:
            print(f"[uyari] {LEDGER_FILE.name} okunamadi ({err}) — "
                  "yeni defter aciliyor")
    return pd.DataFrame(columns=LEDGER_COLUMNS)


def update_ledger(ledger: pd.DataFrame, df_1d: pd.DataFrame) -> pd.DataFrame:
    """Acik pozisyonlari giris zamanindan bugune olan mumlarla test eder."""
    now = pd.Timestamp.now(tz="UTC").isoformat()
    for idx, row in ledger[ledger["status"] == "OPEN"].iterrows():
        if row["symbol"] != SYMBOL:
            continue  # baska sembolun pozisyonuna dokunma
        since = df_1d[df_1d.index > pd.Timestamp(row["timestamp"])]
        if since.empty:
            continue
        long = row["direction"] == "LONG"
        sl, tp2 = float(row["sl"]), float(row["tp2"])
        hit_sl = (since["Low"].min() <= sl) if long else (since["High"].max() >= sl)
        hit_tp = (since["High"].max() >= tp2) if long else (since["Low"].min() <= tp2)
        if hit_sl:  # muhafazakar: SL onceligi
            ledger.loc[idx, ["status", "result_r", "closed_at"]] = ["SL", -1.0, now]
        elif hit_tp:
            ledger.loc[idx, ["status", "result_r", "closed_at"]] = ["TP2", 2.0, now]

    # Kapali islemler uzerinden kasayi bastan hesapla (sira: kayit sirasi)
    balance = ACCOUNT_SIZE_USD
    for idx, row in ledger.iterrows():
        if pd.notna(row.get("result_r")) and row["status"] in ("SL", "TP2"):
            balance *= 1 + float(row["result_r"]) * RISK_PER_TRADE
            ledger.loc[idx, "balance_after"] = round(balance, 2)
    return ledger


def log_setup(ledger: pd.DataFrame, setup: dict) -> pd.DataFrame:
    """Yeni kurulumu deftere yazar (ayni yonlu OPEN kayit varsa yazmaz —
    botu gunde 10 kez calistirmak 10 pozisyon acmasin)."""
    dup = ledger[(ledger["status"] == "OPEN")
                 & (ledger["symbol"] == SYMBOL)
                 & (ledger["direction"] == setup["direction"])]
    if not dup.empty:
        print(f"[defter] Ayni yonde acik kayit zaten var (id "
              f"{int(dup.iloc[0]['id'])}) — yeni kayit eklenmedi.")
        return ledger
    new_id = int(ledger["id"].max()) + 1 if len(ledger) else 1
    row = {"id": new_id,
           "timestamp": pd.Timestamp.now(tz="UTC").isoformat(),
           "symbol": SYMBOL, "direction": setup["direction"],
           "entry": round(setup["entry"], 2), "sl": round(setup["sl"], 2),
           "tp1": round(setup["tp1"], 2), "tp2": round(setup["tp2"], 2),
           "tp3": round(setup["tp3"], 2),
           "size_usdt": round(setup["size_usdt"], 2),
           "risk_usd": round(setup["risk_usd"], 2),
           "status": "OPEN", "result_r": np.nan, "closed_at": "",
           "balance_after": np.nan}
    print(f"[defter] Yeni kurulum kaydedildi: id {new_id} "
          f"{setup['direction']} @ ${setup['entry']:,.0f}")
    return pd.concat([ledger, pd.DataFrame([row])], ignore_index=True)


def print_ledger_stats(ledger: pd.DataFrame):
    print("\n--- Sanal Portfoy Istatistikleri (signals_log.csv) " + "-" * 27)
    closed = ledger[ledger["status"].isin(["SL", "TP2"])]
    n_open = int((ledger["status"] == "OPEN").sum())
    if closed.empty:
        print(f"Toplam sinyal: {len(ledger)} (acik: {n_open}) — henuz "
              "kapanan islem yok; istatistik icin botu duzenli calistir.")
        return
    rs = closed["result_r"].astype(float)
    balance = float(closed["balance_after"].iloc[-1])
    curve = pd.concat([pd.Series([ACCOUNT_SIZE_USD]),
                       closed["balance_after"].astype(float)])
    dd = ((curve.cummax() - curve) / curve.cummax()).max() * 100
    color = GREEN if balance >= ACCOUNT_SIZE_USD else RED
    print(tabulate([
        ["Toplam sinyal", f"{len(ledger)} (acik: {n_open})"],
        ["Kapanan islem", len(closed)],
        ["Kazanma orani", f"{100 * (rs > 0).mean():.0f}%"],
        ["Ortalama R", f"{rs.mean():+.2f}"],
        ["Maksimum dusus", f"{dd:.1f}%"],
        ["Guncel sanal kasa", f"{color}${balance:,.2f}{RESET} "
                              f"(baslangic ${ACCOUNT_SIZE_USD:,.0f})"],
    ], tablefmt="rounded_grid"))


def plot_equity_curve(ledger: pd.DataFrame, path: Path):
    closed = ledger[ledger["status"].isin(["SL", "TP2"])]
    if closed.empty:
        return False
    curve = [ACCOUNT_SIZE_USD] + closed["balance_after"].astype(float).tolist()
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.plot(range(len(curve)), curve, color=C_SMA7, linewidth=1.8,
            marker="o", markersize=4)
    ax.axhline(ACCOUNT_SIZE_USD, color="#999999", linewidth=0.8,
               linestyle="--")
    ax.set_title("Sanal kasa (equity) egrisi — kapanan islem basina")
    ax.set_xlabel("Kapanan islem #")
    ax.set_ylabel("Kasa (USDT)")
    ax.grid(linestyle=":", color="#dddddd")
    ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return True


def run_trade_engine(frames, signals, ms, supports, resistances, fng_df):
    """Trade Setup Engine'i calistirir ve sonuclari yazdirir."""
    df = frames[SETUP_TIMEFRAME]
    print("\n" + "=" * 78)
    print("  TRADE SETUP ENGINE — EGITIM AMACLI SIMULASYON (gercek emir yok)")
    print("=" * 78)
    print(f"Risk kurallari: max {MAX_OPEN_SETUPS} acik kurulum · islem basina "
          f"%{RISK_PER_TRADE*100:.0f} risk (limit %{MAX_RISK_PER_TRADE*100:.0f}) · "
          f"gunluk zarar limiti %{DAILY_LOSS_LIMIT*100:.0f} · kaldirac tavani "
          f"{MAX_LEVERAGE:.0f}x")
    print(f"Acik kurulum: {OPEN_SETUP_COUNT}/{MAX_OPEN_SETUPS} · bugunku "
          f"simule P&L: {SIM_DAILY_PNL:+.1%}")

    valid_setup = None
    blocks = check_risk_rules(df, signals, fng_df)
    if blocks:
        print("\nKurulum ACILMADI — risk filtreleri:")
        for b in blocks:
            print(f"  ✗ {b}")
    else:
        setup = build_trade_setup(df, signals, ms, supports, resistances)
        if "skip_reason" in setup:
            print(f"\nNO TRADE → {setup['skip_reason']}")
        else:
            print_trade_card(setup)
            valid_setup = setup

    # Kayit defteri: acik pozisyonlari guncelle, yeni kurulumu yaz, kaydet
    try:
        ledger = load_ledger()
        ledger = update_ledger(ledger, frames["1d"])
        if valid_setup:
            ledger = log_setup(ledger, valid_setup)
        ledger.to_csv(LEDGER_FILE, index=False)
        print_ledger_stats(ledger)
        if plot_equity_curve(ledger, OUTPUT_DIR / "equity_curve.png"):
            print(f"Equity grafigi: {OUTPUT_DIR / 'equity_curve.png'}")
    except Exception as err:
        print(f"[uyari] kayit defteri islenemedi: {err}")

    print_backtest(backtest(frames["1d"]))
    return valid_setup


def plot_period_changes(rep: dict, path: Path):
    """Haftalik / aylik / ceyreklik % degisim bar grafigi."""
    wanted = [("7d", "Weekly"), ("30d", "Monthly"), ("90d", "Quarterly")]
    labels, values = [], []
    for key, label in wanted:
        if rep["changes"].get(key) is not None:
            labels.append(label)
            values.append(rep["changes"][key])
    if not values:
        return False
    fig, ax = plt.subplots(figsize=(7, 4.5))
    colors = [C_UP if v >= 0 else C_DOWN for v in values]
    bars = ax.bar(labels, values, color=colors, width=0.55)
    ax.bar_label(bars, fmt="%+.1f%%", fontsize=10, padding=3)
    ax.axhline(0, color="#999999", linewidth=0.8)
    ax.set_ylabel("Change %")
    ax.set_title(f"{SYMBOL} — periodic price change")
    ax.grid(axis="y", linestyle=":", color="#dddddd")
    ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return True


def plot_fear_greed(fng_df: pd.DataFrame, path: Path):
    """30 gunluk Fear & Greed cizgi grafigi, bolge bantlariyla."""
    fig, ax = plt.subplots(figsize=(9, 4.5))
    # Arka plan bantlari: 0-25 asiri korku, 75-100 asiri acgozluluk
    ax.axhspan(0, 25, color=C_DOWN, alpha=0.08)
    ax.axhspan(75, 100, color=C_UP, alpha=0.08)
    ax.axhline(50, color="#999999", linewidth=0.8, linestyle="--")
    ax.plot(fng_df["date"], fng_df["value"], color=C_SMA99, linewidth=1.8)
    last = fng_df.iloc[-1]
    ax.annotate(f"{int(last['value'])} ({last['label']})",
                xy=(last["date"], last["value"]),
                xytext=(8, 0), textcoords="offset points",
                va="center", fontsize=10, color=C_SMA99)
    ax.set_ylim(0, 100)
    ax.set_title("Fear & Greed Index — last 30 days")
    ax.text(0.01, 0.05, "extreme fear", transform=ax.transAxes,
            fontsize=8, color=C_DOWN)
    ax.text(0.01, 0.92, "extreme greed", transform=ax.transAxes,
            fontsize=8, color=C_UP)
    ax.grid(axis="y", linestyle=":", color="#dddddd")
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate(rotation=20)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def plot_sentiment_pie(news_df: pd.DataFrame, path: Path):
    """Haber duygu dagilimi pasta grafigi."""
    counts = news_df["sentiment"].value_counts()
    order = [s for s in ("Positive", "Neutral", "Negative") if s in counts]
    colors = {"Positive": C_UP, "Neutral": "#b0b0b0", "Negative": C_DOWN}
    fig, ax = plt.subplots(figsize=(5.5, 5.5))
    ax.pie([counts[s] for s in order],
           labels=[f"{s} ({counts[s]})" for s in order],
           colors=[colors[s] for s in order],
           autopct="%1.0f%%", startangle=90,
           wedgeprops=dict(width=0.45, edgecolor="white", linewidth=2))
    ax.set_title(f"News sentiment — last {len(news_df)} headlines")
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def _panel_no_data(ax, msg="veri yok"):
    ax.text(0.5, 0.5, msg, ha="center", va="center", fontsize=10,
            color="#888888", transform=ax.transAxes)
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)


def plot_dashboard(ticker, signals, ms, rep, fng_df, path: Path,
                   deriv=None, onchain=None, macro=None, macro_regime=None,
                   ledger=None):
    """3x3 ozet panosu: skor, sinyaller, F&G, degisimler, funding, L/S,
    on-chain, makro rejim ve sanal kasa egrisi."""
    fig, axes = plt.subplots(3, 3, figsize=(16, 11))
    fig.suptitle(f"{SYMBOL} dashboard — {ticker['price']:,.2f} "
                 f"({ticker['change_pct']:+.2f}% 24h)", fontsize=14)

    # (0,0) Market Score + 5 bilesen bari
    ax = axes[0][0]
    score_color = (C_UP if ms["score"] >= 57.5
                   else C_DOWN if ms["score"] <= 42.5 else "#b0851f")
    ax.text(0.5, 0.85, f"{ms['score']:.0f}", ha="center", fontsize=38,
            color=score_color, transform=ax.transAxes, fontweight="bold")
    ax.text(0.5, 0.68, f"{ms['verdict']} — guven %{ms['confidence']}",
            ha="center", fontsize=10, transform=ax.transAxes)
    comp = ms["components"]
    items = [("Teknik %40", comp["technical"]),
             ("Turev %15", comp["derivatives"]),
             ("Haber %15", comp["news"]),
             ("F&G %15", comp["fng"]),
             ("On-chain %15", comp["onchain"])]
    for j, (name, val) in enumerate(items):
        y = 0.52 - j * 0.115
        shown = 50 if val is None else val
        ax.barh(y, shown / 100 * 0.8, height=0.055, left=0.1,
                color=C_SMA7 if val is not None else "#cccccc",
                alpha=0.8, transform=ax.transAxes)
        label = f"{name}: {'veri yok' if val is None else f'{shown:.0f}'}"
        ax.text(0.1, y + 0.042, label, fontsize=7.5, transform=ax.transAxes)
    ax.set_title("Market Score (0-100)")
    ax.axis("off")

    # (0,1) Zaman dilimi sinyalleri
    ax = axes[0][1]
    ax.axis("off")
    ax.set_title("Sinyaller")
    sig_color = {"BUY": C_UP, "SELL": C_DOWN, "WAIT": "#b0851f"}
    for i, (tf, s) in enumerate(signals.items()):
        y = 0.82 - i * 0.2
        ax.text(0.03, y, tf, fontsize=10, transform=ax.transAxes)
        ax.text(0.16, y, s["signal"], fontsize=10, fontweight="bold",
                color=sig_color[s["signal"]], transform=ax.transAxes)
        rsi_txt = f"RSI {s['rsi']:.0f}" if pd.notna(s["rsi"]) else "RSI n/a"
        ax.text(0.34, y, f"{rsi_txt} · MACD {s['macd_status']} · "
                         f"{s['trend_class']}",
                fontsize=8, transform=ax.transAxes)

    # (0,2) Fear & Greed
    ax = axes[0][2]
    if fng_df is not None:
        ax.axhspan(0, 25, color=C_DOWN, alpha=0.08)
        ax.axhspan(75, 100, color=C_UP, alpha=0.08)
        ax.plot(fng_df["date"], fng_df["value"], color=C_SMA99, linewidth=1.5)
        ax.set_ylim(0, 100)
        ax.grid(axis="y", linestyle=":", color="#dddddd")
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(axis="x", rotation=20, labelsize=7)
    else:
        _panel_no_data(ax, "Fear & Greed verisi yok")
    ax.set_title("Fear & Greed (30d)")

    # (1,0) Periyodik degisimler
    ax = axes[1][0]
    period_items = [(k, v) for k, v in rep["changes"].items() if v is not None]
    if period_items:
        labels = [k for k, _ in period_items]
        vals = [v for _, v in period_items]
        bars = ax.bar(labels, vals,
                      color=[C_UP if v >= 0 else C_DOWN for v in vals],
                      width=0.55)
        ax.bar_label(bars, fmt="%+.1f%%", fontsize=7, padding=2)
        ax.axhline(0, color="#999999", linewidth=0.8)
        ax.grid(axis="y", linestyle=":", color="#dddddd")
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=8)
    else:
        _panel_no_data(ax)
    ax.set_title("Donemsel degisim")

    # (1,1) Funding rate gecmisi (7 gun, 8 saatlik)
    ax = axes[1][1]
    if deriv is not None:
        fh = deriv["funding_hist"]
        ax.bar(range(len(fh)), fh["rate"],
               color=[C_UP if v >= 0 else C_DOWN for v in fh["rate"]],
               width=0.7)
        ax.axhline(0, color="#999999", linewidth=0.8)
        ax.axhline(0.01, color="#bbbbbb", linewidth=0.7, linestyle="--")
        ax.grid(axis="y", linestyle=":", color="#dddddd")
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_xticks([])
        ax.tick_params(labelsize=8)
        ax.set_ylabel("%/8s", fontsize=8)
    else:
        _panel_no_data(ax, "turev verisi yok")
    ax.set_title("Funding rate (7 gun)")

    # (1,2) Long/Short orani gostergesi
    ax = axes[1][2]
    if deriv is not None and deriv.get("ls_ratio") is not None:
        ls = deriv["ls_ratio"]
        long_pct = ls / (1 + ls) * 100
        ax.barh(0.5, long_pct, height=0.3, color=C_UP, alpha=0.85)
        ax.barh(0.5, 100 - long_pct, left=long_pct, height=0.3,
                color=C_DOWN, alpha=0.85)
        ax.axvline(50, color="white", linewidth=2)
        ax.text(long_pct / 2, 0.5, f"Long %{long_pct:.0f}", ha="center",
                va="center", fontsize=9, color="white", fontweight="bold")
        ax.text(long_pct + (100 - long_pct) / 2, 0.5,
                f"Short %{100 - long_pct:.0f}", ha="center", va="center",
                fontsize=9, color="white", fontweight="bold")
        ax.set_xlim(0, 100)
        ax.set_ylim(0, 1)
        ax.axis("off")
        ax.text(0.5, 0.1, f"L/S orani: {ls:.2f}", ha="center", fontsize=9,
                transform=ax.transAxes)
    else:
        _panel_no_data(ax, "L/S verisi yok")
    ax.set_title("Hesap bazli Long/Short")

    # (2,0) On-chain aktivite (30 gun, 100'e normalize)
    ax = axes[2][0]
    if onchain:
        palette = [C_SMA7, C_EMA12, C_SMA25]
        for j, (label, s) in enumerate(onchain.items()):
            norm = s / s.iloc[0] * 100
            ax.plot(norm.index, norm.values, color=palette[j % 3],
                    linewidth=1.4, label=label)
        ax.axhline(100, color="#999999", linewidth=0.7, linestyle="--")
        ax.legend(fontsize=6.5, loc="best")
        ax.grid(axis="y", linestyle=":", color="#dddddd")
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(axis="x", rotation=20, labelsize=7)
    else:
        _panel_no_data(ax, "on-chain verisi yok")
    ax.set_title("On-chain aktivite (norm=100)")

    # (2,1) Makro rejim
    ax = axes[2][1]
    ax.axis("off")
    if macro_regime:
        col = (C_UP if macro_regime == "Risk-ON"
               else C_DOWN if macro_regime == "Risk-OFF" else "#b0851f")
        ax.text(0.5, 0.62, macro_regime, ha="center", fontsize=24,
                color=col, fontweight="bold", transform=ax.transAxes)
        if macro:
            y = 0.4
            for name, s in macro.items():
                chg = (s.iloc[-1] / s.iloc[0] - 1) * 100
                ax.text(0.5, y, f"{name}: {s.iloc[-1]:,.2f} "
                                f"({chg:+.1f}%/30g)",
                        ha="center", fontsize=8.5, transform=ax.transAxes)
                y -= 0.13
    else:
        _panel_no_data(ax, "makro verisi yok")
    ax.set_title("Makro rejim (DXY/US10Y/VIX)")

    # (2,2) Sanal kasa egrisi
    ax = axes[2][2]
    closed = (ledger[ledger["status"].isin(["SL", "TP2"])]
              if ledger is not None and len(ledger) else None)
    if closed is not None and len(closed):
        curve = [ACCOUNT_SIZE_USD] + closed["balance_after"].astype(float).tolist()
        ax.plot(range(len(curve)), curve, color=C_SMA7, linewidth=1.6,
                marker="o", markersize=3)
        ax.axhline(ACCOUNT_SIZE_USD, color="#999999", linewidth=0.7,
                   linestyle="--")
        ax.grid(linestyle=":", color="#dddddd")
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=8)
    else:
        _panel_no_data(ax, "henuz kapanan simule islem yok")
    ax.set_title("Sanal kasa egrisi")

    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


# ============================================================================
# Reporting
# ============================================================================
def print_summary(ticker, signals, volumes, bias):
    vol_txt = ""
    if MARKET_TYPE != "forex" and ticker.get("volume"):
        vol_txt = f"   24h volume: {ticker['volume']:,.1f}"
        if ticker.get("quote_volume"):
            vol_txt += f" (≈ ${ticker['quote_volume']:,.0f})"
    print(f"\n{SYMBOL} [{MARKET_TYPE}]  —  current price: "
          f"{ticker['price']:,.4f}   24h change: "
          f"{ticker['change_pct']:+.2f}%{vol_txt}\n")

    rows = []
    for tf, s in signals.items():
        vol = volumes[tf]
        vol_txt = vol["trend"]
        if pd.notna(vol.get("vs_avg20", np.nan)):
            vol_txt += f" ({vol['vs_avg20']:.1f}x avg20)"
        rows.append([
            tf,
            s["signal"],
            f"{s['rsi']:.1f} ({s['rsi_state']})" if pd.notna(s["rsi"]) else "n/a",
            f"{s['stoch_k']:.0f}" if pd.notna(s["stoch_k"]) else "n/a",
            s["macd_status"] + (f", cross {s['recent_cross']}" if s.get("recent_cross") else ""),
            s["trend_class"],
            vol_txt,
            s["reason"],
        ])
    print(tabulate(
        rows,
        headers=["TF", "Signal", "RSI(14)", "StochRSI", "MACD", "Trend",
                 "Volume", "Why"],
        tablefmt="rounded_grid",
    ))
    print(f"\nOverall Market Bias: {bias['label']}  "
          f"(score {bias['score']:+.2f}, confidence {bias['confidence']}%)")


def beginner_summary(ticker, signals, bias, supports, resistances) -> str:
    price = ticker["price"]
    parts = [
        f"Right now {SYMBOL} trades around ${price:,.0f}, "
        f"{'up' if ticker['change_pct'] >= 0 else 'down'} "
        f"{abs(ticker['change_pct']):.1f}% over the last 24 hours."
    ]

    tf_names = {"1h": "hourly", "4h": "4-hour", "1d": "daily", "1w": "weekly"}
    for tf, s in signals.items():
        name = tf_names.get(tf, tf)
        if s["signal"] == "BUY":
            parts.append(f"On the {name} chart the short-term average is above the "
                         f"long-term one and momentum (MACD) points up — a bullish setup.")
        elif s["signal"] == "SELL":
            parts.append(f"On the {name} chart the short-term average has slipped below "
                         f"the long-term one and momentum points down — a bearish setup.")
        else:
            parts.append(f"The {name} chart is undecided ({s['reason']}), "
                         f"which is why it says WAIT.")

    if supports:
        parts.append(f"The nearest 'floor' (support) sits near ${supports[0]:,.0f}; "
                     f"buyers have stepped in around there before.")
    if resistances:
        parts.append(f"The nearest 'ceiling' (resistance) is near ${resistances[0]:,.0f}; "
                     f"sellers have pushed the price back from that area.")

    label = bias["label"].lower()
    parts.append(
        f"Putting the timeframes together the overall picture is {label} "
        f"with {bias['confidence']}% of the indicators agreeing. "
        "In plain terms: "
        + ("the trend currently favors buyers, but nothing here guarantees it continues."
           if "bullish" in label else
           "the trend currently favors sellers, so caution is warranted."
           if "bearish" in label else
           "the market has no clear direction right now — experienced traders "
           "often simply wait for a clearer trend in situations like this.")
    )
    return " ".join(parts)


# ============================================================================
# Main
# ============================================================================
def main():
    print(DISCLAIMER)

    # Piyasa tipine gore veri kaynagi sec: kripto → Binance, digerleri → Yahoo
    if MARKET_TYPE == "crypto":
        print(f"\nFetching {SYMBOL} data from Binance…")
        ticker = fetch_ticker_24h(SYMBOL)
        timeframes, fetch = TIMEFRAMES, fetch_klines
    else:
        print(f"\nFetching {SYMBOL} data from Yahoo Finance… "
              f"[{MARKET_TYPE}]")
        ticker = fetch_yf_ticker(SYMBOL)
        timeframes, fetch = YF_TIMEFRAMES, fetch_yf_klines

    frames, signals, volumes = {}, {}, {}
    for tf, limit in timeframes.items():
        df = add_indicators(fetch(SYMBOL, tf, limit))
        frames[tf] = df
        signals[tf] = generate_signal(df)
        # Forex hacmi (Yahoo) guvenilmez → hacim analizi tamamen atlanir
        volumes[tf] = ({"trend": "n/a", "vs_avg20": np.nan}
                       if MARKET_TYPE == "forex" else volume_analysis(df))

    # Haber + Fear&Greed + turev + on-chain kripto piyasasina ozgudur;
    # diger piyasalarda bu bilesenler notr (50) sayilir ("veri yok").
    if MARKET_TYPE == "crypto":
        fng_df = fetch_fear_greed()
        news_df, news_score = analyze_news(fetch_news())
        deriv = fetch_derivatives(SYMBOL)
        deriv_score, deriv_lines = analyze_derivatives(deriv)
        onchain = fetch_onchain() if SYMBOL.upper().startswith("BTC") else None
        onchain_score, onchain_lines = analyze_onchain(
            onchain, frames["1d"]["Close"]) if onchain else (None, None)
    else:
        fng_df, news_df, news_score = None, None, None
        deriv, deriv_score, deriv_lines = None, None, None
        onchain, onchain_score, onchain_lines = None, None, None

    # Makro katman her piyasa tipi icin baglam saglar (skora dahil degil)
    macro = fetch_macro()
    macro_regime, macro_lines = analyze_macro(macro)

    supports, resistances = find_support_resistance(frames[SR_TIMEFRAME])
    bias = market_bias(signals)
    ms = compute_market_score(signals, news_score, fng_df,
                              deriv_score, onchain_score)

    # Ekonomik takvim uyarilari en basta gorunsun
    cal_warnings = check_calendar()
    for w in cal_warnings:
        print(f"\n{RED}{w}{RESET}")

    print_summary(ticker, signals, volumes, bias)
    if supports:
        print("Support levels    :", ", ".join(f"${l:,.0f}" for l in supports))
    if resistances:
        print("Resistance levels :", ", ".join(f"${l:,.0f}" for l in resistances))

    if news_df is not None:
        print_news_table(news_df, news_score)

    if deriv is not None:
        print_derivatives(deriv, deriv_lines)
    if onchain_lines:
        print_onchain(onchain_lines)
    if macro_lines:
        print_macro(macro_regime, macro_lines)

    rep = build_change_report(frames["1d"])
    print_change_report(rep)

    # Gelismis teknik sinyaller: divergence, mum formasyonlari, likidite
    adv_tf = SETUP_TIMEFRAME if SETUP_TIMEFRAME in frames else "1d"
    print_advanced_signals(frames, adv_tf)

    # Piyasa tipine ozel bolum
    try:
        if MARKET_TYPE == "index":
            print_index_report(frames["1d"], SYMBOL)
        elif MARKET_TYPE == "etf":
            print_etf_report(SYMBOL, frames["1d"])
        elif MARKET_TYPE == "forex":
            print_forex_report(frames, SYMBOL, ticker)
    except Exception as err:
        print(f"[uyari] piyasa tipi raporu olusturulamadi: {err}")

    print("\n--- Birlesik Piyasa Gorunumu " + "-" * 49)
    print(explain_market_score(signals, ms, news_score, fng_df,
                               deriv_score, onchain_score, macro_regime))
    if cal_warnings:
        print("Takvim notu: yaklasan yuksek etkili etkinlik var — "
              "sinyallere normalden daha az guven.")

    # Trade Setup Engine (egitim amacli simulasyon — gercek emir yok)
    run_trade_engine(frames, signals, ms, supports, resistances, fng_df)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    saved = []

    def save(fn, *args):
        path = args[-1]
        try:
            result = fn(*args)
            if result is not False:
                saved.append(path)
        except Exception as err:  # tek grafik hatasi tum botu durdurmasin
            print(f"[uyari] grafik cizilemedi ({path.name}): {err}")

    save(plot_indicator_chart, frames[CHART_TIMEFRAME], CHART_TIMEFRAME,
         OUTPUT_DIR / f"{SYMBOL}_{CHART_TIMEFRAME}_indicators.png")
    save(plot_sr_chart, frames[SR_TIMEFRAME], supports, resistances,
         SR_TIMEFRAME, OUTPUT_DIR / f"{SYMBOL}_{SR_TIMEFRAME}_support_resistance.png")
    save(plot_period_changes, rep, OUTPUT_DIR / f"{SYMBOL}_period_changes.png")
    if fng_df is not None:
        save(plot_fear_greed, fng_df, OUTPUT_DIR / "fear_greed_30d.png")
    if news_df is not None:
        save(plot_sentiment_pie, news_df, OUTPUT_DIR / "news_sentiment.png")
    dash_path = OUTPUT_DIR / f"{SYMBOL}_dashboard.png"
    try:
        plot_dashboard(ticker, signals, ms, rep, fng_df, dash_path,
                       deriv=deriv, onchain=onchain, macro=macro,
                       macro_regime=macro_regime, ledger=load_ledger())
        saved.append(dash_path)
    except Exception as err:
        print(f"[uyari] grafik cizilemedi ({dash_path.name}): {err}")
    # TRY ciftlerinde 5 yillik trend grafigi (alim gucu perspektifi)
    if MARKET_TYPE == "forex" and "TRY" in SYMBOL.upper():
        save(plot_try_5y, SYMBOL,
             OUTPUT_DIR / f"{SYMBOL.replace('=X', '')}_5y_trend.png")
    print("\nCharts saved:")
    for p in saved:
        print(f"  {p}")

    # Coklu varlik karsilastirma modu (bagimsiz calisir; hata botu durdurmaz)
    if COMPARE_MODE:
        try:
            run_compare_mode()
        except Exception as err:
            print(f"[uyari] karsilastirma modu calistirilamadi: {err}")

    print("\n--- What this means (in plain language) " + "-" * 38)
    print(beginner_summary(ticker, signals, bias, supports, resistances))
    print()
    print(DISCLAIMER)
    return frames, signals, ms, rep, fng_df, news_df, supports, resistances


if __name__ == "__main__":
    main()
