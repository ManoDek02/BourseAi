import pandas as pd
import numpy as np
from ..models import DonneeHistorique, IndicateurCache


def calculer_rsi(series, periode=14):
    delta = series.diff()
    gain  = delta.clip(lower=0).rolling(periode).mean()
    perte = (-delta.clip(upper=0)).rolling(periode).mean()
    rs    = gain / perte
    return 100 - (100 / (1 + rs))


def calculer_macd(series, rapide=12, lent=26, signal_period=9):
    ema_r  = series.ewm(span=rapide, adjust=False).mean()
    ema_l  = series.ewm(span=lent,   adjust=False).mean()
    macd   = ema_r - ema_l
    signal = macd.ewm(span=signal_period, adjust=False).mean()
    hist   = macd - signal
    return macd, signal, hist


def calculer_bollinger(series, periode=20, nb_std=2):
    sma  = series.rolling(periode).mean()
    std  = series.rolling(periode).std()
    haut = sma + nb_std * std
    bas  = sma - nb_std * std
    return haut, bas, sma


def calculer_atr(df, periode=14):
    high  = df['plus_haut'].astype(float)
    low   = df['plus_bas'].astype(float)
    close = df['cloture'].astype(float)
    tr    = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low  - close.shift()).abs()
    ], axis=1).max(axis=1)
    return tr.rolling(periode).mean()


def calculer_et_sauvegarder(action):
    """Calcule tous les indicateurs pour une action et les persiste."""
    qs = DonneeHistorique.objects.filter(action=action).order_by('date')
    if qs.count() < 60:
        return 0

    df = pd.DataFrame(list(qs.values('date', 'ouverture', 'plus_haut', 'plus_bas', 'cloture', 'volume')))
    df.set_index('date', inplace=True)
    closes = df['cloture'].astype(float)

    rsi                   = calculer_rsi(closes)
    macd, macd_sig, hist  = calculer_macd(closes)
    boll_h, boll_b, sma20 = calculer_bollinger(closes)
    sma50 = closes.rolling(50).mean()
    ema50 = closes.ewm(span=50, adjust=False).mean()
    atr   = calculer_atr(df)

    saved = 0
    for date in df.index[-60:]:
        def safe(series):
            v = series.get(date)
            return round(float(v), 6) if v is not None and not pd.isna(v) else None

        IndicateurCache.objects.update_or_create(
            action=action, date=date,
            defaults={
                'rsi_14':         safe(rsi),
                'macd':           safe(macd),
                'macd_signal':    safe(macd_sig),
                'macd_hist':      safe(hist),
                'bollinger_haut': safe(boll_h),
                'bollinger_bas':  safe(boll_b),
                'bollinger_mid':  safe(sma20),
                'sma_20':         safe(sma20),
                'sma_50':         safe(sma50),
                'ema_50':         safe(ema50),
                'atr':            safe(atr),
            }
        )
        saved += 1

    return saved


def get_signal_global(indicateur):
    """Calcule un signal global (achat/vente/neutre) à partir des indicateurs."""
    if not indicateur:
        return 'inconnu'

    signaux = []

    if indicateur.rsi_14:
        rsi = float(indicateur.rsi_14)
        if rsi > 70: signaux.append(-1)
        elif rsi < 30: signaux.append(1)
        else: signaux.append(0)

    if indicateur.macd and indicateur.macd_signal:
        signaux.append(1 if float(indicateur.macd) > float(indicateur.macd_signal) else -1)

    if indicateur.bollinger_mid and indicateur.bollinger_haut:
        signaux.append(0)

    if not signaux:
        return 'neutre'

    score = sum(signaux) / len(signaux)
    if score > 0.3:   return 'achat'
    if score < -0.3:  return 'vente'
    return 'neutre'
