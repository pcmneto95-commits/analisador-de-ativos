"""
analises.py - Análises técnicas extras sobre o gráfico (sem internet).

Cada função devolve (linhas_de_texto, voto) onde voto é +1 (alta), -1 (baixa) ou 0.
Os votos alimentam o "checklist de confluência"; NÃO alteram o placar principal.
"""

import numpy as np
import pandas as pd


# ----------------------------------------------------------------------
# Topos e fundos (swings)
# ----------------------------------------------------------------------
def achar_swings(d, n=5, limite=400):
    """
    Topos e fundos confirmados: a máxima (ou mínima) é a maior (ou menor) das n barras
    antes e das n barras depois. Retorna ([(posição, preço)], [(posição, preço)]).
    """
    t = d.tail(limite)
    h = t["High"].to_numpy()
    l = t["Low"].to_numpy()
    offset = len(d) - len(t)
    altos, baixos = [], []
    for i in range(n, len(t) - n):
        if h[i] >= h[i - n : i + n + 1].max():
            altos.append((offset + i, float(h[i])))
        if l[i] <= l[i - n : i + n + 1].min():
            baixos.append((offset + i, float(l[i])))
    return altos, baixos


def fmt(x):
    if abs(x) >= 1000:
        return f"{x:,.2f}"
    if abs(x) >= 1:
        return f"{x:,.4f}".rstrip("0").rstrip(".")
    return f"{x:.6f}"


# ----------------------------------------------------------------------
# VWAP e pivôs
# ----------------------------------------------------------------------
def vwap_e_pivos(d, intervalo):
    u = d.iloc[-1]
    linhas, voto = [], 0

    if pd.notna(u.get("vwap")) and u["Volume"] > 0:
        dist = (u["Close"] / u["vwap"] - 1) * 100
        lado = "ACIMA" if dist > 0 else "ABAIXO"
        base = "média do dia" if intervalo != "1d" else "janela de 20 barras"
        linhas.append(f"VWAP ({base}): {fmt(u['vwap'])} -> preço {lado} ({dist:+.2f}%)")
        linhas.append(
            "  Preço acima da VWAP = compradores no controle; abaixo = vendedores."
        )
        voto = 1 if dist > 0 else -1
    else:
        linhas.append("VWAP indisponível (ativo sem volume confiável).")

    # pivôs clássicos a partir da sessão anterior
    try:
        if intervalo == "1d":
            ref = d.iloc[-1]
            alto, baixo, fecha = ref["High"], ref["Low"], ref["Close"]
            origem = "última barra diária"
        else:
            por_dia = d.groupby(d.index.date).agg(
                High=("High", "max"), Low=("Low", "min"), Close=("Close", "last")
            )
            if len(por_dia) < 2:
                raise ValueError
            ref = por_dia.iloc[-2]
            alto, baixo, fecha = ref["High"], ref["Low"], ref["Close"]
            origem = f"dia anterior ({por_dia.index[-2]:%d/%m})"
        p = (alto + baixo + fecha) / 3
        niveis = {
            "R2": p + (alto - baixo),
            "R1": 2 * p - baixo,
            "Pivô": p,
            "S1": 2 * p - alto,
            "S2": p - (alto - baixo),
        }
        linhas.append(
            f"Pivôs ({origem}): "
            + " | ".join(f"{k} {fmt(v)}" for k, v in niveis.items())
        )
        mais_perto = min(niveis.items(), key=lambda kv: abs(kv[1] - u["Close"]))
        linhas.append(
            f"  Nível de pivô mais próximo: {mais_perto[0]} ({fmt(mais_perto[1])}), "
            f"a {abs(mais_perto[1] / u['Close'] - 1) * 100:.2f}% do preço."
        )
    except Exception:
        linhas.append("Pivôs indisponíveis (histórico curto).")
    return linhas, voto


# ----------------------------------------------------------------------
# Estrutura de mercado
# ----------------------------------------------------------------------
def estrutura_mercado(d):
    altos, baixos = achar_swings(d, n=5)
    linhas, voto = [], 0
    if len(altos) < 2 or len(baixos) < 2:
        return ["Poucos topos e fundos confirmados para avaliar a estrutura."], 0

    (_, a1), (_, a2) = altos[-2], altos[-1]
    (_, b1), (_, b2) = baixos[-2], baixos[-1]
    topo_sobe, fundo_sobe = a2 > a1, b2 > b1

    if topo_sobe and fundo_sobe:
        nome, voto = "ALTA (topos e fundos ascendentes)", 1
    elif (not topo_sobe) and (not fundo_sobe):
        nome, voto = "BAIXA (topos e fundos descendentes)", -1
    else:
        nome = "MISTA / TRANSIÇÃO (topos e fundos não confirmam a mesma direção)"

    preco = d["Close"].iloc[-1]
    linhas.append(f"Estrutura: {nome}")
    linhas.append(
        f"  Últimos topos: {fmt(a1)} -> {fmt(a2)} | últimos fundos: {fmt(b1)} -> {fmt(b2)}"
    )
    if preco > a2:
        linhas.append(
            f"  Preço ACIMA do último topo ({fmt(a2)}): rompimento de alta ativo."
        )
        if voto == -1:
            voto = 0
    elif preco < b2:
        linhas.append(
            f"  Preço ABAIXO do último fundo ({fmt(b2)}): rompimento de baixa ativo."
        )
        if voto == 1:
            voto = 0
            linhas.append("  A estrutura de alta está comprometida.")
    else:
        linhas.append(
            f"  Preço dentro da faixa entre o último fundo ({fmt(b2)}) "
            f"e o último topo ({fmt(a2)})."
        )
    return linhas, voto


# ----------------------------------------------------------------------
# Padrões de candle
# ----------------------------------------------------------------------
def _padroes_na_barra(o, h, l, c, i):
    """Padrões que terminam na barra i (índice dentro dos arrays). Retorna [(nome, viés)]."""
    achados = []
    corpo = abs(c[i] - o[i])
    faixa = h[i] - l[i]
    if faixa <= 0 or i < 6:
        return achados
    sup = h[i] - max(o[i], c[i])
    inf = min(o[i], c[i]) - l[i]
    veio_de_queda = c[i - 5] > c[i - 1]
    veio_de_alta = c[i - 5] < c[i - 1]

    if corpo <= 0.1 * faixa:
        achados.append(("Doji (indecisão)", 0))
    if corpo > 0 and inf >= 2 * corpo and sup <= 0.5 * corpo:
        if veio_de_queda:
            achados.append(("Martelo (possível reversão de alta)", 1))
        elif veio_de_alta:
            achados.append(("Enforcado (possível reversão de baixa)", -1))
    if corpo > 0 and sup >= 2 * corpo and inf <= 0.5 * corpo:
        if veio_de_alta:
            achados.append(("Estrela cadente (possível reversão de baixa)", -1))
        elif veio_de_queda:
            achados.append(("Martelo invertido (possível reversão de alta)", 1))

    # engolfo
    corpo_ant = abs(c[i - 1] - o[i - 1])
    if corpo > corpo_ant > 0:
        if (
            c[i - 1] < o[i - 1]
            and c[i] > o[i]
            and o[i] <= c[i - 1]
            and c[i] >= o[i - 1]
        ):
            achados.append(("Engolfo de alta", 1))
        if (
            c[i - 1] > o[i - 1]
            and c[i] < o[i]
            and o[i] >= c[i - 1]
            and c[i] <= o[i - 1]
        ):
            achados.append(("Engolfo de baixa", -1))

    # estrela da manhã / da noite
    f2 = h[i - 2] - l[i - 2]
    if f2 > 0:
        c2, o2 = abs(c[i - 2] - o[i - 2]), (o[i - 2] + c[i - 2]) / 2
        pequeno = abs(c[i - 1] - o[i - 1]) <= 0.3 * (h[i - 1] - l[i - 1] + 1e-12)
        if c2 >= 0.5 * f2 and pequeno:
            if c[i - 2] < o[i - 2] and c[i] > o[i] and c[i] > o2:
                achados.append(("Estrela da manhã (reversão de alta)", 1))
            if c[i - 2] > o[i - 2] and c[i] < o[i] and c[i] < o2:
                achados.append(("Estrela da noite (reversão de baixa)", -1))
    return achados


def padroes_candle(d):
    o, h, l, c = (d[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
    n = len(d)
    encontrados = []
    for atras in (0, 1, 2):
        for nome, vies in _padroes_na_barra(o, h, l, c, n - 1 - atras):
            encontrados.append((nome, vies, atras))

    if not encontrados:
        return ["Nenhum padrão de candle relevante nas últimas 3 barras."], 0
    linhas = []
    for nome, vies, atras in encontrados:
        quando = "barra atual" if atras == 0 else f"há {atras} barra(s)"
        linhas.append(
            f"  {'[+]' if vies > 0 else '[-]' if vies < 0 else '[=]'} {nome} ({quando})"
        )
    linhas.append(
        "  Padrões de candle sozinhos têm pouco poder de previsão; use só como alerta."
    )
    recentes = [v for _, v, a in encontrados if a <= 1]
    voto = (
        1
        if recentes and all(v >= 0 for v in recentes) and any(v > 0 for v in recentes)
        else -1
        if recentes and all(v <= 0 for v in recentes) and any(v < 0 for v in recentes)
        else 0
    )
    return linhas, voto


# ----------------------------------------------------------------------
# Divergências
# ----------------------------------------------------------------------
def divergencias(d):
    altos, baixos = achar_swings(d, n=5, limite=300)
    n = len(d)
    linhas, voto = [], 0
    for nome_ind, col in (("RSI", "rsi"), ("MACD (histograma)", "macd_hist")):
        if len(altos) >= 2:
            (i1, p1), (i2, p2) = altos[-2], altos[-1]
            v1, v2 = d[col].iloc[i1], d[col].iloc[i2]
            if n - i2 <= 40 and p2 > p1 and pd.notna(v1) and pd.notna(v2) and v2 < v1:
                linhas.append(
                    f"  [-] Divergência de BAIXA no {nome_ind}: preço fez topo mais alto, "
                    "o indicador não acompanhou (força comprando diminuindo)."
                )
                voto -= 1
        if len(baixos) >= 2:
            (i1, p1), (i2, p2) = baixos[-2], baixos[-1]
            v1, v2 = d[col].iloc[i1], d[col].iloc[i2]
            if n - i2 <= 40 and p2 < p1 and pd.notna(v1) and pd.notna(v2) and v2 > v1:
                linhas.append(
                    f"  [+] Divergência de ALTA no {nome_ind}: preço fez fundo mais baixo, "
                    "o indicador não acompanhou (pressão vendedora diminuindo)."
                )
                voto += 1
    if not linhas:
        return ["Nenhuma divergência recente entre preço, RSI e MACD."], 0
    linhas.append(
        "  Divergência é aviso de enfraquecimento, não sinal de reversão garantida."
    )
    return linhas, int(np.sign(voto))


# ----------------------------------------------------------------------
# Fibonacci
# ----------------------------------------------------------------------
def fibonacci(d):
    altos, baixos = achar_swings(d, n=8, limite=400)
    if not altos or not baixos:
        return ["Sem movimento recente grande o bastante para traçar Fibonacci."], 0
    (ih, ph), (il, pl) = altos[-1], baixos[-1]
    if ph <= pl:
        return ["Fibonacci indisponível (topo e fundo inconsistentes)."], 0

    amplitude = ph - pl
    preco = d["Close"].iloc[-1]
    subida = il < ih  # o fundo veio antes do topo: última perna foi de alta
    barras = abs(ih - il)
    linhas = [
        (
            f"Última perna de {'ALTA' if subida else 'BAIXA'}: de "
            f"{fmt(pl if subida else ph)} até {fmt(ph if subida else pl)} "
            f"({amplitude / (pl if subida else ph) * 100:.1f}% em {barras} barras)"
        )
    ]
    razoes = (0.236, 0.382, 0.5, 0.618, 0.786)
    if subida:
        niveis = {f"{r * 100:.1f}%": ph - r * amplitude for r in razoes}
        exts = {"127,2%": pl + 1.272 * amplitude, "161,8%": pl + 1.618 * amplitude}
        linhas.append(
            "  Retrações (onde a correção pode parar): "
            + " | ".join(f"{k} {fmt(v)}" for k, v in niveis.items())
        )
    else:
        niveis = {f"{r * 100:.1f}%": pl + r * amplitude for r in razoes}
        exts = {"127,2%": ph - 1.272 * amplitude, "161,8%": ph - 1.618 * amplitude}
        linhas.append(
            "  Retrações (onde o repique pode parar): "
            + " | ".join(f"{k} {fmt(v)}" for k, v in niveis.items())
        )
    linhas.append(
        "  Extensões (alvos se o movimento continuar): "
        + " | ".join(f"{k} {fmt(v)}" for k, v in exts.items())
    )
    perto = min(niveis.items(), key=lambda kv: abs(kv[1] - preco))
    linhas.append(
        f"  Nível de retração mais próximo do preço: {perto[0]} ({fmt(perto[1])}), "
        f"a {abs(perto[1] / preco - 1) * 100:.2f}%."
    )
    return linhas, 0


# ----------------------------------------------------------------------
# Sessões e horários
# ----------------------------------------------------------------------
def _para_utc(ts):
    if ts.tzinfo is None:
        return ts.tz_localize("America/Sao_Paulo").tz_convert("UTC")
    return ts.tz_convert("UTC")


def sessoes_e_horario(d, intervalo, ticker):
    if intervalo == "1d":
        return [
            (
                "Barras diárias: sessões e horários não se aplicam. "
                "Use 1h, 15m ou 5m para ver abertura de NY, almoço e fechamento."
            )
        ], 0
    ts = _para_utc(d.index[-1])
    br = ts.tz_convert("America/Sao_Paulo")
    ny = ts.tz_convert("America/New_York")
    ld = ts.tz_convert("Europe/London")
    tk = ts.tz_convert("Asia/Tokyo")

    def entre(t, ini, fim):
        m = t.hour * 60 + t.minute
        return ini <= m < fim and t.weekday() < 5

    linhas = [
        f"Horário da barra analisada: {br:%d/%m %H:%M} Brasília = {ny:%H:%M} Nova York"
    ]
    abertas = []
    if entre(ny, 9 * 60 + 30, 16 * 60):
        abertas.append("Nova York (bolsa aberta)")
    elif entre(ny, 4 * 60, 9 * 60 + 30):
        abertas.append("Nova York (pré-mercado)")
    if entre(ld, 8 * 60, 16 * 60 + 30):
        abertas.append("Londres")
    if entre(tk, 9 * 60, 15 * 60 + 30):
        abertas.append("Tóquio")
    if entre(br, 10 * 60, 17 * 60 + 55):
        abertas.append("B3 (Brasil)")

    if ticker.endswith("-USD"):
        linhas.append(
            "Cripto negocia 24h; o volume costuma subir com a abertura dos EUA e da Europa."
        )
    linhas.append(
        "Sessões abertas nesse horário: "
        + (", ".join(abertas) if abertas else "nenhuma das principais")
    )

    if entre(ny, 9 * 60 + 30, 16 * 60):
        m = ny.hour * 60 + ny.minute
        if m < 10 * 60:
            fase = "ABERTURA de NY: movimento brusco, spreads maiores, cuidado com falsos rompimentos."
        elif m < 11 * 60 + 30:
            fase = "Manhã de NY: período de maior liquidez e movimentos mais limpos."
        elif m < 14 * 60:
            fase = "Hora do almoço em NY: volume menor, mercado tende a andar de lado e dar ruído."
        elif m < 15 * 60:
            fase = "Início da tarde em NY: volume voltando aos poucos."
        else:
            fase = "Última hora de NY: volume sobe de novo, movimentos de fechamento."
        linhas.append("Fase: " + fase)
        abre = ny.normalize().replace(hour=9, minute=30).tz_convert("America/Sao_Paulo")
        linhas.append(
            f"  (A abertura de NY é às {abre:%H:%M} no horário de Brasília neste dia.)"
        )

    # perfil por hora, calculado a partir dos próprios dados
    if intervalo != "1d" and len(d) > 500:
        t = d.copy()
        t["ret_abs"] = t["Close"].pct_change().abs()
        t["hora"] = t.index.hour
        por_hora = t.groupby("hora").agg(
            vol=("Volume", "mean"), mov=("ret_abs", "mean")
        )
        if (por_hora["vol"] > 0).any():
            top = por_hora["vol"].sort_values(ascending=False).head(3).index
            linhas.append(
                "Horas (Brasília) de maior volume neste ativo: "
                + ", ".join(f"{h:02d}h" for h in sorted(top))
            )
        top_mov = por_hora["mov"].sort_values(ascending=False).head(3).index
        linhas.append(
            "Horas (Brasília) de maior movimento de preço: "
            + ", ".join(f"{h:02d}h" for h in sorted(top_mov))
        )
        h_atual = d.index[-1].hour
        pos = (
            int(por_hora["mov"].rank(ascending=False)[h_atual])
            if h_atual in por_hora.index
            else None
        )
        if pos:
            linhas.append(
                f"  A hora da barra ({h_atual:02d}h) está em {pos}º lugar de {len(por_hora)} "
                "em movimento médio."
            )
    return linhas, 0
