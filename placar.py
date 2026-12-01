"""
placar.py - Placar de tendência (ALTA / BAIXA / NEUTRA) e probabilidade histórica.
"""

import math

import numpy as np
import pandas as pd

from config import ADX_LATERAL, VOTOS


def zona(serie, acima, abaixo):
    """+1 se acima do limite alto, -1 se abaixo do baixo, 0 no meio, NaN se faltar dado."""
    out = pd.Series(0.0, index=serie.index)
    out[serie > acima] = 1.0
    out[serie < abaixo] = -1.0
    out[serie.isna()] = np.nan
    return out


def calcular_votos(d):
    c = d["Close"]
    votos = pd.DataFrame(index=d.index)
    votos["Preço vs média 20"] = np.sign(c - d["sma20"])
    votos["Preço vs média 50"] = np.sign(c - d["sma50"])
    votos["Preço vs média 200"] = np.sign(c - d["sma200"])
    votos["EMA 9 vs EMA 21"] = np.sign(d["ema9"] - d["ema21"])
    votos["Média 50 vs média 200"] = np.sign(d["sma50"] - d["sma200"])
    votos["MACD (histograma)"] = np.sign(d["macd_hist"])
    votos["DI+ vs DI- (ADX)"] = np.sign(d["di_mais"] - d["di_menos"])
    votos["RSI (14)"] = zona(d["rsi"], 55, 45)
    votos["Estocástico (%K vs %D)"] = np.sign(d["stoch_k"] - d["stoch_d"])
    votos["CCI (20)"] = zona(d["cci"], 50, -50)
    votos["ROC (12)"] = np.sign(d["roc"])
    votos["MFI (14)"] = zona(d["mfi"], 55, 45)
    votos["OBV vs sua média"] = np.sign(d["obv"] - d["obv_media"])
    votos["Preço vs meio da faixa 20"] = np.sign(c - d["meio20"])
    return votos[list(VOTOS.keys())]


def calcular_placar(d, votos, pesos_custom=None):
    """
    Para cada barra, soma o peso dos indicadores que votam ALTA, BAIXA ou NEUTRO.
    Se o mercado está lateral (ADX baixo), os indicadores de tendência valem
    metade e a outra metade vai para NEUTRA (média móvel erra muito em lateral).
    Retorna DataFrame com colunas alta, baixa, neutra (somam 1).
    """
    base = {k: v[0] for k, v in VOTOS.items()}
    if pesos_custom:
        base.update(pesos_custom)  # pesos calibrados pelo backtest.py
    pesos = pd.Series(base).reindex(votos.columns)
    de_tendencia = [k for k, v in VOTOS.items() if v[1] == "tendência"]

    ativo = votos.notna().astype(float)
    peso_ef = ativo.mul(pesos, axis=1)

    fator = pd.DataFrame(1.0, index=votos.index, columns=votos.columns)
    lateral = (d["adx"] < ADX_LATERAL).fillna(False)
    fator.loc[lateral, de_tendencia] = 0.5

    peso_dir = peso_ef * fator
    extra_neutro = (peso_ef - peso_dir).sum(axis=1)

    alta = (peso_dir * (votos > 0)).sum(axis=1)
    baixa = (peso_dir * (votos < 0)).sum(axis=1)
    neutra = (peso_dir * (votos == 0)).sum(axis=1) + extra_neutro
    total = (alta + baixa + neutra).replace(0, np.nan)
    return pd.DataFrame(
        {"alta": alta / total, "baixa": baixa / total, "neutra": neutra / total}
    )


def rotulo_tendencia(p):
    """Resume o placar numa frase."""
    alta, baixa, neutra = p["alta"], p["baixa"], p["neutra"]
    lider = max(alta, baixa)
    vice = min(alta, baixa)
    if lider >= 0.40 and (lider - vice) >= 0.15 and lider > neutra:
        direcao = "ALTA" if alta > baixa else "BAIXA"
        intensidade = "FORTE" if lider >= 0.65 else "MODERADA"
        return f"TENDÊNCIA DE {direcao} {intensidade}"
    return "SEM TENDÊNCIA CLARA (NEUTRO / LATERAL)"


def barra_ascii(pct, tamanho=30):
    cheio = round(pct * tamanho)
    return "█" * cheio + "░" * (tamanho - cheio)


def intervalo_wilson(acertos, n, z=1.96):
    if n == 0:
        return 0.0, 1.0
    p = acertos / n
    denom = 1 + z**2 / n
    centro = (p + z**2 / (2 * n)) / denom
    margem = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return max(0.0, centro - margem), min(1.0, centro + margem)


def faixa_placar(placar):
    """Divide o placar (alta - baixa) em 5 grupos, de muito baixista a muito altista."""
    saldo = placar["alta"] - placar["baixa"]
    return pd.cut(
        saldo, bins=[-1.01, -0.5, -0.15, 0.15, 0.5, 1.01], labels=False
    ).astype(float)


def assinatura_classica(d):
    """Estado clássico: preço vs média 50 + faixa do RSI + sinal do MACD."""
    tendencia = (d["Close"] > d["sma50"]).astype(float).where(d["sma50"].notna())
    rsi_faixa = pd.cut(d["rsi"], bins=[-1, 30, 45, 55, 70, 101], labels=False).astype(
        float
    )
    macd_pos = (d["macd_hist"] > 0).astype(float).where(d["macd_hist"].notna())
    return tendencia * 100 + rsi_faixa * 10 + macd_pos


def prob_historica(d, horizonte, sig):
    """Nos momentos do passado com a mesma assinatura 'sig' de agora, quantas vezes subiu?"""
    c = d["Close"]
    futuro = c.shift(-horizonte) / c - 1
    atual = sig.iloc[-1]
    if pd.isna(atual):
        return None
    validos = sig.notna() & futuro.notna()
    amostra = futuro[validos & (sig == atual)]
    base = futuro[validos]
    n = len(amostra)
    if n == 0:
        return None
    acertos = int((amostra > 0).sum())
    return {
        "n": n,
        "p": acertos / n,
        "ic": intervalo_wilson(acertos, n),
        "p_base": float((base > 0).mean()),
        "media": float(amostra.mean() * 100),
        "mediana": float(amostra.median() * 100),
        "pior": float(amostra.min() * 100),
        "melhor": float(amostra.max() * 100),
    }


def direcao(p):
    """+1 = tendência de ALTA, -1 = BAIXA, 0 = sem tendência clara (mesma regra do rótulo)."""
    alta, baixa, neutra = p["alta"], p["baixa"], p["neutra"]
    lider, vice = max(alta, baixa), min(alta, baixa)
    if lider >= 0.40 and (lider - vice) >= 0.15 and lider > neutra:
        return 1 if alta > baixa else -1
    return 0
