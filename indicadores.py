"""
indicadores.py - Cálculo dos indicadores técnicos (só matemática, sem internet).
"""

import numpy as np
import pandas as pd


def wilder(serie, n=14):
    """Média suavizada de Wilder (usada em RSI, ATR e ADX)."""
    return serie.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def calcular_vwap(d, intervalo):
    """VWAP: preço médio ponderado pelo volume. Intradiário reinicia a cada dia;
    no diário usa janela móvel de 20 barras."""
    tp = (d["High"] + d["Low"] + d["Close"]) / 3
    pv = tp * d["Volume"]
    if intervalo == "1d":
        return pv.rolling(20).sum() / d["Volume"].rolling(20).sum().replace(0, np.nan)
    dia = pd.Series(d.index.date, index=d.index)
    return pv.groupby(dia).cumsum() / d["Volume"].groupby(dia).cumsum().replace(
        0, np.nan
    )


def _supertrend(h, l, c, atr, mult=3.0):
    """Supertrend: linha que acompanha o preço e vira quando o preço a atravessa. dir = +1 alta, -1 baixa."""
    n = len(c)
    hl2 = ((h + l) / 2).to_numpy()
    a = atr.to_numpy()
    cc = c.to_numpy()
    sup = hl2 + mult * a
    inf = hl2 - mult * a
    final_sup, final_inf = sup.copy(), inf.copy()
    direcao = np.full(n, np.nan)
    nivel = np.full(n, np.nan)
    atual = 1.0
    for i in range(n):
        if np.isnan(a[i]):
            continue
        if i > 0 and not np.isnan(final_sup[i - 1]):
            final_sup[i] = (
                sup[i]
                if (sup[i] < final_sup[i - 1] or cc[i - 1] > final_sup[i - 1])
                else final_sup[i - 1]
            )
            final_inf[i] = (
                inf[i]
                if (inf[i] > final_inf[i - 1] or cc[i - 1] < final_inf[i - 1])
                else final_inf[i - 1]
            )
            if atual == -1 and cc[i] > final_sup[i - 1]:
                atual = 1.0
            elif atual == 1 and cc[i] < final_inf[i - 1]:
                atual = -1.0
        direcao[i] = atual
        nivel[i] = final_inf[i] if atual == 1 else final_sup[i]
    return (pd.Series(direcao, index=c.index), pd.Series(nivel, index=c.index))


def _sar_parabolico(h, l, passo=0.02, maximo=0.2):
    """Parabolic SAR (Wilder). dir = +1 (pontos abaixo do preço, alta) ou -1 (acima, baixa)."""
    hh, ll = h.to_numpy(), l.to_numpy()
    n = len(hh)
    sar = np.full(n, np.nan)
    direcao = np.full(n, np.nan)
    if n < 3:
        return pd.Series(sar, index=h.index), pd.Series(direcao, index=h.index)
    alta = hh[1] >= hh[0]
    ep = hh[1] if alta else ll[1]
    af = passo
    sar[1] = ll[0] if alta else hh[0]
    direcao[1] = 1.0 if alta else -1.0
    for i in range(2, n):
        s = sar[i - 1] + af * (ep - sar[i - 1])
        if alta:
            s = min(s, ll[i - 1], ll[i - 2])
            if ll[i] < s:  # virou para baixa
                alta, s, ep, af = False, ep, ll[i], passo
            elif hh[i] > ep:
                ep, af = hh[i], min(af + passo, maximo)
        else:
            s = max(s, hh[i - 1], hh[i - 2])
            if hh[i] > s:  # virou para alta
                alta, s, ep, af = True, ep, hh[i], passo
            elif ll[i] < ep:
                ep, af = ll[i], min(af + passo, maximo)
        sar[i] = s
        direcao[i] = 1.0 if alta else -1.0
    return pd.Series(sar, index=h.index), pd.Series(direcao, index=h.index)


def calcular_indicadores(df, intervalo="1d"):
    d = df.copy()
    c, h, l, v = d["Close"], d["High"], d["Low"], d["Volume"]

    # --- Médias móveis
    d["sma20"] = c.rolling(20).mean()
    d["sma50"] = c.rolling(50).mean()
    d["sma200"] = c.rolling(200).mean()
    d["ema9"] = c.ewm(span=9, adjust=False).mean()
    d["ema21"] = c.ewm(span=21, adjust=False).mean()

    # --- RSI (14)
    delta = c.diff()
    media_ganho = wilder(delta.clip(lower=0))
    media_perda = wilder(-delta.clip(upper=0))
    rs = media_ganho / media_perda.replace(0, np.nan)
    d["rsi"] = (100 - 100 / (1 + rs)).where(media_perda != 0, 100.0)
    d.loc[media_ganho.isna(), "rsi"] = np.nan

    # --- MACD (12, 26, 9)
    d["macd"] = (
        c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    )
    d["macd_sinal"] = d["macd"].ewm(span=9, adjust=False).mean()
    d["macd_hist"] = d["macd"] - d["macd_sinal"]

    # --- Bollinger (20, 2) e largura das bandas
    desvio = c.rolling(20).std()
    d["bb_sup"] = d["sma20"] + 2 * desvio
    d["bb_inf"] = d["sma20"] - 2 * desvio
    largura = (d["bb_sup"] - d["bb_inf"]).replace(0, np.nan)
    d["bb_pos"] = (c - d["bb_inf"]) / largura
    d["bb_largura"] = largura / d["sma20"]

    # --- ATR (14)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(
        axis=1
    )
    d["atr"] = wilder(tr)

    # --- ADX (14) com DI+ e DI-: mede a FORÇA da tendência
    subiu = h.diff()
    desceu = -l.diff()
    mais_dm = pd.Series(
        np.where((subiu > desceu) & (subiu > 0), subiu, 0.0), index=d.index
    )
    menos_dm = pd.Series(
        np.where((desceu > subiu) & (desceu > 0), desceu, 0.0), index=d.index
    )
    d["di_mais"] = 100 * wilder(mais_dm) / d["atr"]
    d["di_menos"] = 100 * wilder(menos_dm) / d["atr"]
    soma_di = (d["di_mais"] + d["di_menos"]).replace(0, np.nan)
    dx = 100 * (d["di_mais"] - d["di_menos"]).abs() / soma_di
    d["adx"] = wilder(dx)

    # --- Estocástico (14, 3, 3) e Williams %R (14)
    menor = l.rolling(14).min()
    maior = h.rolling(14).max()
    faixa = (maior - menor).replace(0, np.nan)
    d["stoch_k"] = (100 * (c - menor) / faixa).rolling(3).mean()
    d["stoch_d"] = d["stoch_k"].rolling(3).mean()
    d["williams"] = -100 * (maior - c) / faixa

    # --- CCI (20)
    tp = (h + l + c) / 3
    media_tp = tp.rolling(20).mean()
    desvio_medio = tp.rolling(20).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
    d["cci"] = (tp - media_tp) / (0.015 * desvio_medio.replace(0, np.nan))

    # --- ROC (12)
    d["roc"] = c.pct_change(12) * 100

    # --- Volume: MFI (14), OBV e volume relativo
    fluxo = tp * v
    positivo = fluxo.where(tp > tp.shift(), 0.0).rolling(14).sum()
    negativo = fluxo.where(tp < tp.shift(), 0.0).rolling(14).sum()
    mfi = 100 - 100 / (1 + positivo / negativo.replace(0, np.nan))
    mfi = mfi.where(negativo != 0, 100.0)
    d["mfi"] = mfi.where(v.rolling(14).sum() > 0)
    d["obv"] = (np.sign(c.diff()).fillna(0) * v).cumsum()
    d["obv_media"] = d["obv"].rolling(20).mean()
    d["vol_rel"] = v / v.rolling(20).mean().replace(0, np.nan)

    # --- Faixa de 20 barras (Donchian): suporte, resistência e meio
    d["res20"] = h.rolling(20).max()
    d["sup20"] = l.rolling(20).min()
    d["meio20"] = (d["res20"] + d["sup20"]) / 2
    d["res50"] = h.rolling(50).max()
    d["sup50"] = l.rolling(50).min()

    # --- Oscilação: razão de eficiência de Kaufman (0 = vai e volta, 1 = reta)
    caminho = c.diff().abs().rolling(20).sum().replace(0, np.nan)
    d["eficiencia"] = (c - c.shift(20)).abs() / caminho

    # --- Volatilidade recente
    d["vol20"] = c.pct_change().rolling(20).std() * 100
    d["vwap"] = calcular_vwap(d, intervalo)

    # --- Ferramentas extras de TENDÊNCIA (só informativas: não entram no placar nem no backtest)
    d["st_dir"], d["st_nivel"] = _supertrend(h, l, c, wilder(tr, 10), 3.0)
    d["sar"], d["sar_dir"] = _sar_parabolico(h, l)
    d["tenkan"] = (h.rolling(9).max() + l.rolling(9).min()) / 2
    d["kijun"] = (h.rolling(26).max() + l.rolling(26).min()) / 2
    d["nuvem_a"] = ((d["tenkan"] + d["kijun"]) / 2).shift(
        26
    )  # a nuvem de HOJE foi calculada há 26 barras
    d["nuvem_b"] = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    d["aroon_alta"] = h.rolling(26).apply(lambda x: 100 * np.argmax(x) / 25, raw=True)
    d["aroon_baixa"] = l.rolling(26).apply(lambda x: 100 * np.argmin(x) / 25, raw=True)
    tempo = pd.Series(np.arange(len(c), dtype=float), index=c.index)
    corr = c.rolling(50).corr(tempo)
    dp_tempo = float(np.std(np.arange(50), ddof=1))
    d["reg_inclin"] = (
        corr * c.rolling(50).std() / dp_tempo / c * 100
    )  # % do preço por barra
    d["reg_r2"] = corr**2
    return d
