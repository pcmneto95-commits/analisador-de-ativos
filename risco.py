"""
risco.py - Gestão de risco (stop, alvo, tamanho de posição) e cenários "e se...".
Material educativo: não é recomendação de operação.
"""

import math

import pandas as pd

import config as cfg
import indicadores as ind
import placar as pl
from analises import achar_swings, fmt


# ----------------------------------------------------------------------
# Plano de risco
# ----------------------------------------------------------------------
def plano_risco(d, p, ticker, capital, risco_pct):
    """Retorna (linhas, dados). dados traz stop, alvo e quantidade para o relatório."""
    u = d.iloc[-1]
    atr, preco = u["atr"], u["Close"]
    if pd.isna(atr) or atr <= 0:
        return ["ATR indisponível: não dá para calcular stop e tamanho de posição."], {}

    direcao = pl.direcao(p)
    saldo = p["alta"] - p["baixa"]
    if direcao == 0:
        lado = 1 if saldo >= 0 else -1
        titulo = (
            "SEM direção clara no placar. Abaixo, apenas uma referência numérica "
            f"para o lado mais próximo ({'compra' if lado == 1 else 'venda'}); o placar não sugere operar."
        )
    else:
        lado = direcao
        titulo = (
            f"Referência para {'COMPRA' if lado == 1 else 'VENDA'} (a favor do placar)."
        )

    mult = cfg.MULTIPLICADORES.get(ticker, 1.0)
    cripto = ticker.endswith("-USD")
    unidade = (
        "contrato(s)"
        if ticker in cfg.MULTIPLICADORES
        else ("moeda(s)" if cripto else "unidade(s)")
    )

    dist_stop = cfg.ATR_STOP * atr
    dist_alvo = cfg.ATR_ALVO * atr
    stop = preco - lado * dist_stop
    alvo = preco + lado * dist_alvo
    rr = cfg.ATR_ALVO / cfg.ATR_STOP

    risco_max = capital * risco_pct / 100
    risco_unid = dist_stop * mult
    bruto = risco_max / risco_unid if risco_unid > 0 else 0
    qtd = round(bruto, 6) if cripto else math.floor(bruto)

    linhas = [
        titulo,
        f"  Entrada de referência: {fmt(preco)}",
        f"  Stop: {fmt(stop)} ({cfg.ATR_STOP:g} ATR = {dist_stop / preco * 100:.2f}% do preço)",
        f"  Alvo: {fmt(alvo)} ({cfg.ATR_ALVO:g} ATR) -> relação risco:retorno de 1:{rr:g}",
    ]

    # stop pela estrutura
    altos, baixos = achar_swings(d, n=5)
    if lado == 1 and baixos:
        nivel = baixos[-1][1]
        if nivel < preco:
            linhas.append(
                f"  Stop alternativo pela estrutura: abaixo do último fundo ({fmt(nivel)}), "
                f"a {(preco - nivel) / atr:.1f} ATR de distância."
            )
    elif lado == -1 and altos:
        nivel = altos[-1][1]
        if nivel > preco:
            linhas.append(
                f"  Stop alternativo pela estrutura: acima do último topo ({fmt(nivel)}), "
                f"a {(nivel - preco) / atr:.1f} ATR de distância."
            )

    linhas.append(
        f"  Capital informado: {capital:,.2f} | risco por operação: {risco_pct:g}% = {risco_max:,.2f}"
    )
    if qtd <= 0:
        linhas.append(
            f"  Tamanho: com esse stop, nem 1 {unidade.rstrip('(s)')} cabe no risco de {risco_max:,.2f} "
            f"(1 unidade arriscaria {risco_unid:,.2f}). Reduza o stop, aumente o risco ou use um ativo menor "
            "(ex.: micro contratos)."
        )
        return linhas, {"stop": stop, "alvo": alvo, "qtd": 0, "lado": lado}

    valor_pos = qtd * preco * mult
    linhas.append(f"  Tamanho da posição: {qtd:g} {unidade}")
    linhas.append(
        f"    Perda no stop: {qtd * risco_unid:,.2f} | ganho no alvo: {qtd * dist_alvo * mult:,.2f}"
    )
    linhas.append(
        f"    Valor da posição: {valor_pos:,.2f} ({valor_pos / capital * 100:.0f}% do capital)"
    )
    if valor_pos > capital * 3:
        linhas.append(
            "    Atenção: posição com alavancagem alta (mais de 3x o capital). Confirme a margem exigida."
        )
    linhas.append(
        "  Stop não garante a saída no preço: em saltos (notícias, abertura) a perda pode ser maior."
    )
    linhas.append(
        "  Para futuros, confirme a margem exigida pela corretora: não é calculada aqui."
    )
    return linhas, {"stop": stop, "alvo": alvo, "qtd": qtd, "lado": lado}


# ----------------------------------------------------------------------
# Cenários
# ----------------------------------------------------------------------
def _placar_com_barra_hipotetica(base, preco):
    """Recalcula o placar como se a próxima barra fechasse em 'preco'."""
    ult = base.iloc[-1]
    abre = ult["Close"]
    passo = base.index[-1] - base.index[-2]
    nova = pd.DataFrame(
        {
            "Open": [abre],
            "High": [max(abre, preco)],
            "Low": [min(abre, preco)],
            "Close": [preco],
            "Volume": [base["Volume"].tail(20).mean()],
        },
        index=[base.index[-1] + passo],
    )
    ext = pd.concat([base, nova])
    d2 = ind.calcular_indicadores(ext)
    return pl.calcular_placar(d2, pl.calcular_votos(d2)).iloc[-1]


def cenarios(d):
    """Retorna linhas com o placar em cenários de preço e os níveis de invalidação."""
    base = d[["Open", "High", "Low", "Close", "Volume"]].tail(700)
    if len(base) < 300:
        return ["Histórico curto demais para simular cenários."]
    u = d.iloc[-1]
    atr, preco = u["atr"], u["Close"]
    if pd.isna(atr) or atr <= 0:
        return ["ATR indisponível: cenários não calculados."]

    p0 = _placar_com_barra_hipotetica(base, preco)  # "nada muda"
    rot0 = pl.rotulo_tendencia(p0)
    saldo0 = p0["alta"] - p0["baixa"]

    linhas = [
        (
            f"Ponto de partida: {rot0} (alta {p0['alta'] * 100:.0f}% | baixa {p0['baixa'] * 100:.0f}% | "
            f"neutra {p0['neutra'] * 100:.0f}%)"
        ),
        "Se a PRÓXIMA barra fechar em:",
    ]
    alvos = [
        (
            f"Rompe a resistência de 20 barras ({fmt(u['res20'])})",
            max(u["res20"], preco) + 0.1 * atr,
        ),
        (
            f"Perde o suporte de 20 barras ({fmt(u['sup20'])})",
            min(u["sup20"], preco) - 0.1 * atr,
        ),
        ("+1 ATR", preco + atr),
        ("-1 ATR", preco - atr),
        ("+2 ATR", preco + 2 * atr),
        ("-2 ATR", preco - 2 * atr),
    ]
    for nome, alvo_preco in alvos:
        p = _placar_com_barra_hipotetica(base, alvo_preco)
        dif = ((p["alta"] - p["baixa"]) - saldo0) * 100
        linhas.append(
            f"  {nome:<46} preço {fmt(alvo_preco):>11} -> {pl.rotulo_tendencia(p)} "
            f"(alta {p['alta'] * 100:.0f}%, baixa {p['baixa'] * 100:.0f}%; {dif:+.0f} pts)"
        )

    # onde a leitura muda de rótulo
    passos = [x * 0.25 for x in range(1, 13)]  # 0,25 a 3 ATR
    acima = abaixo = None
    for k in passos:
        if (
            acima is None
            and pl.rotulo_tendencia(_placar_com_barra_hipotetica(base, preco + k * atr))
            != rot0
        ):
            acima = (preco + k * atr, k)
        if (
            abaixo is None
            and pl.rotulo_tendencia(_placar_com_barra_hipotetica(base, preco - k * atr))
            != rot0
        ):
            abaixo = (preco - k * atr, k)
        if acima and abaixo:
            break
    linhas.append(
        "Invalidação da leitura atual (primeiro preço de fechamento que muda o rótulo):"
    )
    linhas.append(
        f"  Para cima: {fmt(acima[0]) + f' (+{acima[1]:.2f} ATR)' if acima else 'não muda até +3 ATR'}"
    )
    linhas.append(
        f"  Para baixo: {fmt(abaixo[0]) + f' (-{abaixo[1]:.2f} ATR)' if abaixo else 'não muda até -3 ATR'}"
    )
    linhas.append(
        "  Simulação aproximada (usa as últimas 700 barras e uma única barra futura hipotética)."
    )
    return linhas
