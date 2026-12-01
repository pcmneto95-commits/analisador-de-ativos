"""
tendencia.py - Quadro das FERRAMENTAS DE MEDIÇÃO DE TENDÊNCIA e o índice de tendência (-100 a +100).

Cada ferramenta dá um voto: +1 (alta), -1 (baixa) ou 0 (neutro / sem força). O índice é a média dos
votos. É um painel informativo: NÃO entra no placar nem nos backtests (que continuam valendo como estão).
Usa só dados até a barra analisada (sem olhar o futuro).
"""

import numpy as np
import pandas as pd

import config as cfg
from analises import fmt


def _sinal(x):
    return 0 if pd.isna(x) or x == 0 else (1 if x > 0 else -1)


def quadro(d, voto_estrutura=None, mtf_saldo=None, mtf_ok=False):
    """
    Retorna lista de dicts {grupo, nome, leitura, voto} para a ÚLTIMA barra de d.
    voto = +1 / -1 / 0, ou None quando a ferramenta não tem dado.
    """
    u = d.iloc[-1]
    c = u["Close"]
    itens = []

    def add(grupo, nome, leitura, voto):
        itens.append(
            {
                "grupo": grupo,
                "nome": nome,
                "leitura": leitura,
                "voto": None if voto is None else int(voto),
            }
        )

    # --- Médias móveis
    for col, rot in (
        ("sma20", "Preço vs média 20"),
        ("sma50", "Preço vs média 50"),
        ("sma200", "Preço vs média 200"),
    ):
        if pd.notna(u[col]):
            lado = "acima" if c > u[col] else "abaixo"
            add(
                "Médias",
                rot,
                f"preço {lado} da média ({fmt(u[col])})",
                _sinal(c - u[col]),
            )
        else:
            add("Médias", rot, "histórico curto demais", None)
    add(
        "Médias",
        "EMA 9 vs EMA 21",
        f"EMA9 {'acima' if u['ema9'] > u['ema21'] else 'abaixo'} da EMA21",
        _sinal(u["ema9"] - u["ema21"]),
    )
    if pd.notna(u["sma200"]):
        cruz = (
            "cruz dourada (50 acima da 200)"
            if u["sma50"] > u["sma200"]
            else "cruz da morte (50 abaixo da 200)"
        )
        add("Médias", "Média 50 vs média 200", cruz, _sinal(u["sma50"] - u["sma200"]))

    # --- Momento da tendência
    if pd.notna(u["macd"]):
        zero = "acima" if u["macd"] > 0 else "abaixo"
        add(
            "Momento",
            "MACD (12,26,9)",
            f"linha {'acima' if u['macd_hist'] > 0 else 'abaixo'} do sinal, {zero} de zero",
            _sinal(u["macd_hist"]),
        )

    # --- Força e direção
    if pd.notna(u["adx"]):
        if u["adx"] < cfg.ADX_LATERAL:
            add(
                "Força",
                "ADX (14) com DI+ / DI-",
                f"ADX {u['adx']:.0f}: mercado lateral, sem tendência",
                0,
            )
        else:
            lado = (
                "DI+ domina (compradores)"
                if u["di_mais"] > u["di_menos"]
                else "DI- domina (vendedores)"
            )
            add(
                "Força",
                "ADX (14) com DI+ / DI-",
                f"ADX {u['adx']:.0f}: {lado}",
                _sinal(u["di_mais"] - u["di_menos"]),
            )
    if pd.notna(u["aroon_alta"]):
        if u["aroon_alta"] > 70 and u["aroon_baixa"] < 30:
            v, t = 1, "topos recentes e fundos antigos: tendência de alta"
        elif u["aroon_baixa"] > 70 and u["aroon_alta"] < 30:
            v, t = -1, "fundos recentes e topos antigos: tendência de baixa"
        else:
            v, t = 0, "sem domínio claro"
        add(
            "Força",
            "Aroon (25)",
            f"alta {u['aroon_alta']:.0f} / baixa {u['aroon_baixa']:.0f}: {t}",
            v,
        )
    if pd.notna(u["reg_r2"]):
        if u["reg_r2"] >= 0.5:
            add(
                "Força",
                "Regressão linear (50 barras)",
                f"inclinação {u['reg_inclin']:+.3f}% por barra, R² {u['reg_r2']:.2f} (tendência bem definida)",
                _sinal(u["reg_inclin"]),
            )
        else:
            add(
                "Força",
                "Regressão linear (50 barras)",
                f"R² {u['reg_r2']:.2f}: preço pouco linear, tendência fraca",
                0,
            )

    # --- Seguidores de tendência
    if pd.notna(u["st_dir"]):
        add(
            "Seguidores",
            "Supertrend (10, 3)",
            f"{'alta' if u['st_dir'] > 0 else 'baixa'}; linha em {fmt(u['st_nivel'])}",
            _sinal(u["st_dir"]),
        )
    if pd.notna(u["sar_dir"]):
        add(
            "Seguidores",
            "SAR parabólico",
            f"pontos {'abaixo' if u['sar_dir'] > 0 else 'acima'} do preço ({fmt(u['sar'])})",
            _sinal(u["sar_dir"]),
        )
    if pd.notna(u["nuvem_a"]) and pd.notna(u["nuvem_b"]):
        topo, base = max(u["nuvem_a"], u["nuvem_b"]), min(u["nuvem_a"], u["nuvem_b"])
        if c > topo:
            add(
                "Seguidores",
                "Ichimoku: preço vs nuvem",
                f"preço ACIMA da nuvem ({fmt(base)} a {fmt(topo)})",
                1,
            )
        elif c < base:
            add(
                "Seguidores",
                "Ichimoku: preço vs nuvem",
                f"preço ABAIXO da nuvem ({fmt(base)} a {fmt(topo)})",
                -1,
            )
        else:
            add(
                "Seguidores",
                "Ichimoku: preço vs nuvem",
                f"preço DENTRO da nuvem ({fmt(base)} a {fmt(topo)}): indefinido",
                0,
            )
        add(
            "Seguidores",
            "Ichimoku: Tenkan vs Kijun",
            f"Tenkan {'acima' if u['tenkan'] > u['kijun'] else 'abaixo'} da Kijun",
            _sinal(u["tenkan"] - u["kijun"]),
        )
    if pd.notna(u["vwap"]):
        add(
            "Seguidores",
            "Preço vs VWAP",
            f"preço {'acima' if c > u['vwap'] else 'abaixo'} da VWAP ({fmt(u['vwap'])})",
            _sinal(c - u["vwap"]),
        )

    # --- Estrutura e intervalos (vindos de outras análises)
    if voto_estrutura is not None:
        add(
            "Estrutura",
            "Topos e fundos",
            {
                1: "topos e fundos ascendentes",
                -1: "topos e fundos descendentes",
                0: "mista / sem confirmação",
            }[int(np.sign(voto_estrutura))],
            voto_estrutura,
        )
    if mtf_ok and mtf_saldo is not None:
        v = _sinal(mtf_saldo) if abs(mtf_saldo) > 0.15 else 0
        add(
            "Estrutura",
            "Alinhamento de intervalos",
            f"saldo ponderado {mtf_saldo * 100:+.0f} pts",
            v,
        )
    return itens


def indice(itens):
    """Retorna (índice -100..+100, n_alta, n_baixa, n_neutro, rótulo)."""
    votos = [i["voto"] for i in itens if i["voto"] is not None]
    if not votos:
        return 0.0, 0, 0, 0, "sem dados"
    idx = float(np.mean(votos) * 100)
    n_a, n_b = sum(1 for v in votos if v > 0), sum(1 for v in votos if v < 0)
    return idx, n_a, n_b, len(votos) - n_a - n_b, rotulo_indice(idx)


def rotulo_indice(idx):
    if idx >= 50:
        return "ALTA FORTE"
    if idx >= 20:
        return "ALTA MODERADA"
    if idx > -20:
        return "SEM TENDÊNCIA CLARA"
    if idx > -50:
        return "BAIXA MODERADA"
    return "BAIXA FORTE"


def linhas_quadro(itens):
    """Texto para a seção do relatório."""
    out = []
    grupo_atual = None
    for i in itens:
        if i["grupo"] != grupo_atual:
            grupo_atual = i["grupo"]
            out.append(f"  {grupo_atual}:")
        marca = (
            "[ ]"
            if i["voto"] is None
            else ("[+]" if i["voto"] > 0 else "[-]" if i["voto"] < 0 else "[=]")
        )
        out.append(f"    {marca} {i['nome']:<30} {i['leitura']}")
    idx, a, b, n, rot = indice(itens)
    out += [
        "",
        f"  Ferramentas: {a} apontam ALTA | {b} apontam BAIXA | {n} neutras",
        f"  ÍNDICE DE TENDÊNCIA: {idx:+.0f} (de -100 a +100)  ->  {rot}",
        "  [+] alta | [-] baixa | [=] neutro ou sem força | [ ] sem dado. O índice é a média dos votos.",
        "  Este quadro é informativo: não altera o placar nem os backtests.",
    ]
    return out
