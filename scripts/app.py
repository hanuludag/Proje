"""Streamlit web arayuzu — btc_technical_analysis.py'nin uzerine ince bir
gorsel katman. Tum veri cekme / analiz / sinyal mantigi o dosyadan aynen
kullanilir; burada tekrar yazilmaz.

Calistirmak icin:
    pip install -r requirements.txt
    streamlit run app.py

Tarayicida http://localhost:8501 acilir. Egitim amaclidir, finansal tavsiye
degildir; gercek emir gonderilmez.
"""

import contextlib
import io
import re

import pandas as pd
import streamlit as st

import btc_technical_analysis as bta

st.set_page_config(page_title="Coklu Piyasa Teknik Analiz Botu",
                   page_icon="📊", layout="wide")

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


MARKET_LABELS = {"Kripto": "crypto", "Endeks": "index", "ETF": "etf",
                 "Doviz": "forex", "Hisse Senedi": "stock"}

PRESET_GROUPS = {
    "index": {"S&P 500": "^GSPC", "Nasdaq": "^IXIC", "BIST 100": "XU100.IS",
              "DAX": "^GDAXI", "Nikkei 225": "^N225", "VIX (korku endeksi)": "^VIX"},
    "etf": {"SPY": "SPY", "QQQ": "QQQ", "Altin ETF (GLD)": "GLD",
            "Bitcoin ETF (IBIT)": "IBIT"},
    "forex": {"EUR/USD": "EURUSD=X", "USD/TRY": "USDTRY=X",
              "EUR/TRY": "EURTRY=X", "GBP/USD": "GBPUSD=X"},
}

# Ana rapor metnini bolumlere ayirmak icin sabit, benzersiz basliklar.
# main() icindeki print() sirasi buradaki sirayla eslesir.
SECTION_ANCHORS = [
    ("news", "--- Kripto Haber Basliklari & Duygu Analizi"),
    ("derivatives", "--- Turev Piyasa Verileri"),
    ("onchain", "--- On-Chain Aktivite"),
    ("macro", "--- Makro Ortam"),
    ("change_report", "--- Periyodik Degisim Raporu"),
    ("advanced", "--- Gelismis Teknik Sinyaller"),
    ("market_specific", "--- Endeks Raporu"),
    ("market_specific", "--- ETF Raporu"),
    ("market_specific", "--- Doviz Raporu"),
    ("combined_view", "--- Birlesik Piyasa Gorunumu"),
    ("trade_engine", "TRADE SETUP ENGINE"),
    ("ledger", "--- Sanal Portfoy Istatistikleri"),
    ("backtest", "--- Backtest (son"),
    ("charts_saved", "\nCharts saved:"),
    ("compare", "COKLU VARLIK KARSILASTIRMASI"),
]


def slice_sections(text: str) -> dict:
    """Rapor metnini sabit basliklara gore parcalara ayirir."""
    positions = []
    for key, needle in SECTION_ANCHORS:
        idx = text.find(needle)
        if idx != -1:
            positions.append((idx, key))
    positions.sort()
    out = {}
    for i, (idx, key) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        out[key] = text[idx:end].strip()
    return out


def section(sections: dict, key: str, empty_msg: str = "Bu bolum icin veri yok."):
    body = sections.get(key)
    if body:
        st.code(body, language=None)
    else:
        st.info(empty_msg)


st.title("📊 Coklu Piyasa Teknik Analiz Botu")
st.warning("⚠️ **Egitim amaclidir, finansal tavsiye degildir.** Gercek emir "
          "gonderilmez; tum kurulumlar sanal (simule) hesap uzerindendir.")

with st.sidebar:
    st.header("Ayarlar")
    market_label = st.selectbox("Piyasa turu", list(MARKET_LABELS.keys()))
    market_type = MARKET_LABELS[market_label]

    if market_type == "crypto":
        symbol = st.text_input("Sembol (Binance)", value="BTCUSDT").strip().upper()
    elif market_type == "stock":
        symbol = st.text_input("Hisse sembolu (Yahoo Finance)",
                               value="AAPL").strip().upper()
    else:
        group = PRESET_GROUPS[market_type]
        choice = st.selectbox("Hazir sembol", list(group.keys()) + ["Manuel gir"])
        if choice == "Manuel gir":
            symbol = st.text_input("Yahoo Finance sembolu",
                                   value=list(group.values())[0]).strip()
        else:
            symbol = group[choice]

    st.divider()
    compare_mode = st.checkbox(
        "Coklu Varlik Karsilastirma Modu", value=False,
        help="Secilen varliklari 100'e normalize edip tek grafikte kiyaslar; "
             "korelasyon matrisi ve performans siralamasi da basar.")
    compare_assets = None
    if compare_mode:
        default_assets = ", ".join(bta.COMPARE_ASSETS)
        assets_text = st.text_area("Karsilastirilacak semboller (virgulle ayir)",
                                   value=default_assets, height=70)
        compare_assets = [s.strip() for s in assets_text.split(",") if s.strip()]

    st.divider()
    run = st.button("▶ Analizi Calistir", type="primary", width="stretch")
    st.caption("Her calistirma canli veri ceker; sonuclar o anin fotografidir, "
              "kendiliginden yenilenmez.")

if "result" not in st.session_state:
    st.session_state.result = None

if run:
    bta.MARKET_TYPE = market_type
    bta.SYMBOL = symbol
    bta.COMPARE_MODE = compare_mode
    if compare_assets:
        bta.COMPARE_ASSETS = compare_assets

    buf = io.StringIO()
    with st.spinner(f"{symbol} icin veri cekiliyor ve analiz yapiliyor "
                    "(turev/on-chain/makro dahil olabilir, biraz surer)..."):
        try:
            with contextlib.redirect_stdout(buf):
                returned = bta.main()
            st.session_state.result = {
                "ok": True, "text": strip_ansi(buf.getvalue()),
                "symbol": symbol, "market_type": market_type,
                "compare_mode": compare_mode, "data": returned,
            }
        except SystemExit as err:
            st.session_state.result = {"ok": False, "text": strip_ansi(buf.getvalue()),
                                       "error": str(err)}
        except Exception as err:  # tek hata tum uygulamayi cokertmesin
            st.session_state.result = {"ok": False, "text": strip_ansi(buf.getvalue()),
                                       "error": f"{type(err).__name__}: {err}"}

res = st.session_state.result
if res is None:
    st.info("👈 Soldaki ayarlari yap ve **Analizi Calistir**'a bas.")
    st.stop()

if not res["ok"]:
    st.error(f"Analiz basarisiz oldu: {res['error']}")
    with st.expander("Ham cikti / hata detayi"):
        st.code(res["text"] or "(cikti yok)")
    st.stop()

full_text = res["text"]
symbol = res["symbol"]
frames, signals, ms, rep, fng_df, news_df, supports, resistances = res["data"]
sections = slice_sections(full_text)

# --- Ekonomik takvim uyarilari (varsa en ustte) -----------------------------
for w in re.findall(r"⚠️ YUKSEK ETKILI ETKINLIK.*", full_text):
    st.error(w)

# --- Ust ozet metrikleri -----------------------------------------------------
price_m = re.search(r"current price:\s*([\d,\.]+)", full_text)
chg_m = re.search(r"24h change:\s*([+\-\d\.]+)%", full_text)
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric(f"{symbol} fiyat", price_m.group(1) if price_m else "—",
         f"{chg_m.group(1)}%" if chg_m else None)
score_color = "🟢" if ms["score"] >= 57.5 else "🔴" if ms["score"] <= 42.5 else "🟡"
c2.metric("Market Score", f"{ms['score']:.0f}/100", ms["verdict"])
c3.metric("Guven", f"%{ms['confidence']}")
c4.metric("1d sinyal", signals.get("1d", {}).get("signal", "—"))
c4_tf = "4h" if "4h" in signals else "1h"
c5.metric(f"{c4_tf} sinyal", signals.get(c4_tf, {}).get("signal", "—"))

if supports or resistances:
    sr_txt = []
    if supports:
        sr_txt.append("Destek: " + ", ".join(f"${l:,.0f}" for l in supports))
    if resistances:
        sr_txt.append("Direnc: " + ", ".join(f"${l:,.0f}" for l in resistances))
    st.caption(" · ".join(sr_txt))

tab_names = ["📋 Ozet", "📈 Grafikler", "📰 Haber & Duygu",
            "🔗 Turev / On-chain / Makro", "🎯 Trade Card & Backtest",
            "💼 Portfoy Defteri"]
if res["compare_mode"]:
    tab_names.append("⚖️ Karsilastirma")
tab_names.append("🧾 Tam Rapor")
tabs = st.tabs(tab_names)
t_ozet, t_grafik, t_haber, t_makro, t_trade, t_defter = tabs[:6]
idx = 6
t_compare = tabs[idx] if res["compare_mode"] else None
if res["compare_mode"]:
    idx += 1
t_full = tabs[idx]

with t_ozet:
    st.subheader("Zaman dilimi sinyalleri")
    rows = []
    for tf, s in signals.items():
        rows.append({
            "Zaman dilimi": tf, "Sinyal": s["signal"],
            "RSI(14)": f"{s['rsi']:.1f}" if pd.notna(s["rsi"]) else "n/a",
            "MACD": s["macd_status"], "Trend": s.get("trend_class", "—"),
            "Neden": s.get("reason", ""),
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    st.subheader("Birlesik piyasa gorunumu")
    section(sections, "combined_view")

    if sections.get("market_specific"):
        st.subheader("Piyasa tipine ozel rapor")
        section(sections, "market_specific")

    st.subheader("Donemsel degisim")
    section(sections, "change_report")

with t_grafik:
    files = sorted(bta.OUTPUT_DIR.glob(f"{symbol}*.png")) if bta.OUTPUT_DIR.exists() else []
    extra = ["fear_greed_30d.png", "news_sentiment.png", "equity_curve.png",
            "compare_normalized.png"]
    for name in extra:
        p = bta.OUTPUT_DIR / name
        if p.exists() and p not in files:
            files.append(p)
    if not files:
        st.info("Grafik bulunamadi.")
    else:
        cols = st.columns(2)
        for i, p in enumerate(sorted(set(files))):
            with cols[i % 2]:
                st.image(str(p), caption=p.stem, width="stretch")

with t_haber:
    section(sections, "news", "Haber/duygu analizi bu piyasa tipinde calismaz "
                              "(yalnizca kripto).")

with t_makro:
    st.subheader("Turev piyasa verileri (Binance Futures)")
    section(sections, "derivatives", "Turev verisi bu piyasa tipinde yok "
                                     "(yalnizca kripto).")
    st.subheader("On-chain aktivite")
    section(sections, "onchain", "On-chain veri yok (yalnizca BTC icin cekilir).")
    st.subheader("Makro ortam (DXY / US10Y / VIX)")
    section(sections, "macro", "Makro veri alinamadi.")

with t_trade:
    section(sections, "trade_engine", "Trade Setup Engine calismadi.")
    st.subheader("Backtest")
    section(sections, "backtest")

with t_defter:
    section(sections, "ledger")
    if bta.LEDGER_FILE.exists():
        st.subheader("signals_log.csv")
        st.dataframe(pd.read_csv(bta.LEDGER_FILE), width="stretch",
                    hide_index=True)
        eq_path = bta.OUTPUT_DIR / "equity_curve.png"
        if eq_path.exists():
            st.image(str(eq_path), caption="Sanal kasa (equity) egrisi")
    else:
        st.info("Henuz kayit defteri olusmadi — gecerli bir kurulum "
               "uretildiginde otomatik olusur.")

if t_compare is not None:
    with t_compare:
        section(sections, "compare", "Karsilastirma modu calistirilamadi.")
        cmp_path = bta.OUTPUT_DIR / "compare_normalized.png"
        if cmp_path.exists():
            st.image(str(cmp_path), width="stretch")

with t_full:
    st.caption("Botun terminale bastigi tam ham metin (renk kodlari temizlenmis).")
    st.code(full_text, language=None)
