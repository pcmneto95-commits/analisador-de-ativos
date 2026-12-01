"""
leitura.py - Leitura dos osciladores e do regime (lateral x tendência).
"""

import numpy as np
import pandas as pd

from config import ADX_LATERAL


def classificar_osciladores(u):
    """Lista (nome, valor, zona, +1 sobrecomprado / -1 sobrevendido / 0 neutro)."""
    limites = [
        ("RSI (14)", u["rsi"], 70, 30),
        ("Estocástico %K", u["stoch_k"], 80, 20),
        ("CCI (20)", u["cci"], 100, -100),
        ("Williams %R", u["williams"], -20, -80),
        ("MFI (14)", u["mfi"], 80, 20),
    ]
    itens = []
    for nome, valor, alto, baixo in limites:
        if pd.isna(valor):
            continue
        if valor >= alto:
            itens.append((nome, valor, "sobrecomprado", 1))
        elif valor <= baixo:
            itens.append((nome, valor, "sobrevendido", -1))
        else:
            itens.append((nome, valor, "zona neutra", 0))
    return itens


def analisar_oscilacao(d):
    """Diz se o mercado está lateral (oscilando) ou em tendência."""
    u = d.iloc[-1]
    adx, ef = u["adx"], u["eficiencia"]

    # quantas vezes o preço cruzou a média de 20 nas últimas 30 barras
    lado = np.sign(d["Close"] - d["sma20"]).tail(30)
    lado = lado[lado != 0]
    cruzamentos = int((lado.diff().abs() > 0).sum())

    # largura das bandas de Bollinger comparada às últimas 252 barras
    larguras = d["bb_largura"].dropna().tail(252)
    rank_largura = (
        float((larguras < u["bb_largura"]).mean()) if len(larguras) > 20 else np.nan
    )

    pontos_lateral = 0
    if pd.notna(adx) and adx < ADX_LATERAL:
        pontos_lateral += 2
    elif pd.notna(adx) and adx < 25:
        pontos_lateral += 1
    if pd.notna(ef) and ef < 0.25:
        pontos_lateral += 1
    if cruzamentos >= 6:
        pontos_lateral += 1

    if pontos_lateral >= 3:
        regime = "LATERAL: mercado oscilando sem direção definida"
    elif pontos_lateral == 2:
        regime = "TRANSIÇÃO: tendência fraca ou ainda em formação"
    else:
        regime = "TENDENCIAL: mercado com direção definida"
    return {"regime": regime, "cruzamentos": cruzamentos, "rank_largura": rank_largura}


def marca(valor):
    """[+] alta, [-] baixa, [=] neutro, [ ] sem dado."""
    if pd.isna(valor):
        return "[ ]"
    return "[+]" if valor > 0 else ("[-]" if valor < 0 else "[=]")
