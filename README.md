# Çoklu Piyasa Teknik Analiz Botu

Binance (kripto) ve Yahoo Finance (endeks, ETF, döviz, hisse) üzerinden canlı veri çeken, çoklu zaman dilimli teknik analiz yapan Python botu.

## Özellikler

- **Çoklu zaman dilimli analiz**: 1h, 4h, 1d, 1w (SMA, EMA, RSI, MACD, Bollinger, StochRSI, ATR)
- **Destek/Direnç seviyeleri**: Swing high/low tabanlı kümeleme
- **Gelişmiş sinyaller**: RSI divergence, mum formasyonları (engulfing, doji, pin bar), likidite havuzları
- **Haber & duygu analizi**: CoinDesk, CoinTelegraph RSS + VADER duygu skorlama
- **Türev piyasa verileri**: Funding rate, open interest, long/short oranı (Binance Futures)
- **On-chain metrikler**: Aktif adres, işlem sayısı, işlem hacmi (Bitcoin ağı)
- **Makro ortam**: DXY, ABD 10Y faiz, VIX — Risk-ON / Risk-OFF rejim tespiti
- **Ekonomik takvim**: FOMC, CPI, NFP etkinlik uyarıları
- **Trade Setup Engine**: Giriş/SL/TP, pozisyon büyüklüğü, kaldıraç önerisi (simülasyon)
- **Sanal portfoy**: signals_log.csv ile sinyal kayıt defteri ve equity eğrisi
- **Streamlit web arayüzü**: İnce bir görsel katman

## Kurulum

```bash
cd scripts
pip install -r requirements.txt
```

## Kullanım

### CLI (Terminal)

```bash
python btc_technical_analysis.py
```

### Streamlit Web Arayüzü

```bash
streamlit run app.py
```

Tarayıcıda http://localhost:8501 açılır.

## Uyarı

Bu araç yalnızca **eğitim amaçlıdır**. Finansal tavsiye değildir; gerçek emir göndermez.
