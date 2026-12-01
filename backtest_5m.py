"""
backtest_5m.py - Operações de 5 minutos, SÓ a favor da tendência do dia.

Ideia: em vez de pedir ao placar "para onde vai o preço?", só se opera quando a tendência
do dia está clara, e sempre NO SENTIDO dela. Cada operação dura 1 barra de 5 min:
entra na abertura da próxima barra e sai no fechamento dela.

TENDÊNCIA DO DIA (decidida só com o que já aconteceu até o fechamento da barra atual):
  ALTA  = regime diário de alta (fechamento de ONTEM acima da média 20 dias, e a média 20
          acima da 50) + preço acima do VWAP de hoje + preço acima da abertura de hoje
  BAIXA = o contrário
  senão = não opera

Variantes testadas (todas fixas ANTES de olhar os dados, nada é ajustado):
  A0  só intradiário (VWAP + abertura, sem olhar o regime diário)
  A   tendência do dia completa
  B   A + retomada: o preço volta a passar a média de 9 barras no sentido da tendência
  C   A + ADX(5m) >= 25 (tendência forte)
  D   B + C

O programa mostra o acerto com intervalo de confiança, o acerto esperado ao acaso, o
retorno bruto e o líquido em três níveis de custo (veja CUSTOS_PCT), e separa os dados em
duas metades para ver se o resultado se repete.

Uso:  python backtest_5m.py      (exemplos: BTC | ETH | SOL)
"""

import numpy as np
import pandas as pd

import ativos
import config as cfg
import dados
import indicadores
import placar as pl

# ----------------------------------------------------------------------
# CONFIGURAÇÕES
# ----------------------------------------------------------------------
# custo de ida e volta por operação, em %:
#   0.02 = otimista (maker/spread mínimo) | 0.08 = futuros cripto (taxa taker) | 0.20 = spot (taxa taker)
CUSTOS_PCT = (0.02, 0.08, 0.20)
AQUECIMENTO = 300  # barras iniciais ignoradas
MIN_BARRAS_DIA = 12  # só opera depois de 1 h de dia (VWAP e abertura precisam de base)
ADX_FORTE = 25
BARRAS_5M_BACKTEST = 25000  # ~87 dias em cripto
MIN_OPS = 100  # abaixo disso o resultado é fraco demais para concluir


# ----------------------------------------------------------------------
# 1) TENDÊNCIA DO DIA (sem olhar o futuro)
# ----------------------------------------------------------------------
def chave_do_dia(idx, ticker):
    """Dia a que cada barra pertence: UTC para cripto, horário de Nova York para o resto
    (futuros: o dia começa às 18h de NY)."""
    if idx.tz is None:
        return pd.Series(idx.normalize(), index=idx)
    if ticker.endswith("-USD"):
        local = idx.tz_convert("UTC")
    elif ticker.endswith("=F"):
        local = idx.tz_convert("America/New_York") + pd.Timedelta(hours=6)
    else:
        local = idx.tz_convert("America/New_York")
    return pd.Series(local.tz_localize(None).normalize(), index=idx)


def _datas_diarias(idx):
    if idx.tz is not None:
        idx = idx.tz_convert("UTC").tz_localize(None)
    return idx.normalize()


def regime_diario(d_dia):
    """+1/-1/0 por dia, calculado com o fechamento DAQUELE dia (ainda não conhecido de manhã)."""
    c = d_dia["Close"]
    ema20 = c.ewm(span=20, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()
    r = pd.Series(0.0, index=_datas_diarias(d_dia.index))
    alta = ((c > ema20) & (ema20 > ema50)).to_numpy()
    baixa = ((c < ema20) & (ema20 < ema50)).to_numpy()
    r[alta] = 1.0
    r[baixa] = -1.0
    r[ema50.isna().to_numpy() | (c.expanding().count() < 60).to_numpy()] = np.nan
    return r[~r.index.duplicated(keep="last")]


def construir_sinais(d5, d_dia, ticker):
    """
    DataFrame com, para cada barra de 5 min: tendência do dia (+1/-1/0) e as variantes.
    Tudo usa só informação até o FECHAMENTO da própria barra.
    """
    d = indicadores.calcular_indicadores(d5, "5m")
    dia = chave_do_dia(d.index, ticker)

    # regime diário: o de ONTEM (o dia anterior já fechou)
    reg = regime_diario(d_dia).shift(1)
    d["regime"] = dia.map(reg)

    # VWAP e abertura do dia, acumulados até a barra atual
    tp = (d["High"] + d["Low"] + d["Close"]) / 3
    pv = (tp * d["Volume"]).groupby(dia).cumsum()
    vol = d["Volume"].groupby(dia).cumsum().replace(0, np.nan)
    d["vwap_dia"] = pv / vol
    d["abre_dia"] = d["Open"].groupby(dia).transform("first")
    d["n_dia"] = d.groupby(dia).cumcount() + 1
    pronto = d["n_dia"] >= MIN_BARRAS_DIA

    acima = (d["Close"] > d["vwap_dia"]) & (d["Close"] > d["abre_dia"]) & pronto
    abaixo = (d["Close"] < d["vwap_dia"]) & (d["Close"] < d["abre_dia"]) & pronto

    intra = pd.Series(0.0, index=d.index)
    intra[acima] = 1.0
    intra[abaixo] = -1.0
    tend = pd.Series(0.0, index=d.index)
    tend[acima & (d["regime"] == 1)] = 1.0
    tend[abaixo & (d["regime"] == -1)] = -1.0
    tend[d["regime"].isna()] = np.nan
    d["tendencia"] = tend

    # retomada: fechamento cruza a EMA9 de volta no sentido da tendência
    c, e9 = d["Close"], d["ema9"]
    retoma_alta = (c.shift(1) < e9.shift(1)) & (c > e9)
    retoma_baixa = (c.shift(1) > e9.shift(1)) & (c < e9)
    forte = d["adx"] >= ADX_FORTE
    forte_alta = forte & (d["di_mais"] > d["di_menos"])
    forte_baixa = forte & (d["di_menos"] > d["di_mais"])

    def filtra(base, ok_alta, ok_baixa):
        s = pd.Series(0.0, index=d.index)
        s[(base == 1) & ok_alta] = 1.0
        s[(base == -1) & ok_baixa] = -1.0
        s[base.isna()] = np.nan
        return s

    d["A0"] = intra.where(d["regime"].notna())
    d["A"] = tend
    d["B"] = filtra(tend, retoma_alta, retoma_baixa)
    d["C"] = filtra(tend, forte_alta, forte_baixa)
    d["D"] = filtra(tend, retoma_alta & forte_alta, retoma_baixa & forte_baixa)
    return d


VARIANTES = {
    "A0": "só intradiário (VWAP + abertura)",
    "A": "tendência do dia completa",
    "B": "A + retomada da média 9",
    "C": "A + tendência forte (ADX>=25)",
    "D": "B + C",
}


# ----------------------------------------------------------------------
# 2) SIMULAÇÃO: 1 barra por operação, sem sobreposição
# ----------------------------------------------------------------------
def retorno_bruto_proxima_barra(d):
    """Entra na abertura da barra seguinte, sai no fechamento dela (1 barra = 5 min)."""
    return d["Close"].shift(-1) / d["Open"].shift(-1) - 1


def avaliar(d, sinal, ret1, mascara):
    """Retorna dict com n, acertos, retornos brutos por operação (já no sentido do sinal)."""
    m = mascara & ret1.notna() & ((sinal == 1) | (sinal == -1))
    lado = sinal[m]
    bruto = (lado * ret1[m]).to_numpy()
    p_alta = float((ret1[mascara & ret1.notna()] > 0).mean())
    comprado = float((lado == 1).mean()) if len(lado) else 0.0
    return {
        "n": len(bruto),
        "bruto": bruto,
        "acertos": int((bruto > 0).sum()),
        "pct_comprado": comprado,
        "acaso": comprado * p_alta + (1 - comprado) * (1 - p_alta),
    }


def liquido(r, custo_pct):
    b = r["bruto"] - custo_pct / 100
    if len(b) == 0:
        return {"media": float("nan"), "fator": float("nan")}
    ganhos, perdas = b[b > 0].sum(), -b[b < 0].sum()
    return {
        "media": float(b.mean() * 100),
        "fator": float(ganhos / perdas) if perdas > 0 else float("inf"),
    }


def pct(x):
    return f"{x * 100:.1f}%"


def linha_variante(nome, r, n_barras_testadas):
    if r["n"] == 0:
        return f"  {nome:3}  sem operações"
    lo, hi = pl.intervalo_wilson(r["acertos"], r["n"])
    bruto_bps = r["bruto"].mean() * 10000
    liqs = [liquido(r, c)["media"] for c in CUSTOS_PCT]
    return (
        f"  {nome:3} {r['n']:6} ops ({r['n'] / n_barras_testadas * 100:4.1f}% do tempo) | "
        f"acerto {pct(r['acertos'] / r['n']):>6} (IC {pct(lo)}-{pct(hi)}) acaso {pct(r['acaso'])} | "
        f"bruto {bruto_bps:+6.1f} bps | líquido "
        + " / ".join(f"{x:+.3f}%" for x in liqs)
    )


def veredito(r_todo, r_h1, r_h2):
    """Só há 'evidência' se o IC inferior passa o acaso E o líquido (custo médio) é positivo nas duas metades."""
    if r_todo["n"] < MIN_OPS:
        return f"poucas operações ({r_todo['n']}), não dá para concluir"
    lo, _ = pl.intervalo_wilson(r_todo["acertos"], r_todo["n"])
    custo_meio = CUSTOS_PCT[1]
    liq_h = [liquido(r, custo_meio)["media"] for r in (r_h1, r_h2) if r["n"] >= 30]
    if lo > r_todo["acaso"] and len(liq_h) == 2 and all(x > 0 for x in liq_h):
        return (
            "POSSÍVEL vantagem (acerto acima do acaso e lucro líquido nas duas metades)"
        )
    if lo > r_todo["acaso"]:
        return "acerta acima do acaso, mas o lucro NÃO sobra depois dos custos / não se repete nas duas metades"
    return "sem evidência de vantagem"


def executar(ticker, d5, d_dia, nome=None):
    sinais = construir_sinais(d5, d_dia, ticker)
    ret1 = retorno_bruto_proxima_barra(sinais)
    n = len(sinais)
    idx = np.arange(n)
    meio = AQUECIMENTO + (n - AQUECIMENTO) // 2
    todo = pd.Series(idx >= AQUECIMENTO, index=sinais.index)
    h1 = pd.Series((idx >= AQUECIMENTO) & (idx < meio), index=sinais.index)
    h2 = pd.Series(idx >= meio, index=sinais.index)
    validas = int((todo & sinais["tendencia"].notna() & ret1.notna()).sum())

    print(f"\nAtivo: {ativos.rotulo(ticker, nome)}")
    print(
        f"Dados: {n} barras de 5 min, de {sinais.index[0]:%d/%m/%Y} a {sinais.index[-1]:%d/%m/%Y} "
        f"({validas} com tendência do dia calculável)"
    )
    print(f"Fonte: {d5.attrs.get('fonte', '?')}")
    print("Custos testados (ida e volta): " + " / ".join(f"{c}%" for c in CUSTOS_PCT))

    dias_alta = float((sinais.loc[todo, "tendencia"] == 1).mean())
    dias_baixa = float((sinais.loc[todo, "tendencia"] == -1).mean())
    print(
        f"Tendência do dia: ALTA em {pct(dias_alta)} das barras, BAIXA em {pct(dias_baixa)}, "
        f"sem tendência clara no resto."
    )

    for titulo_, mascara in (("TUDO", todo), ("1ª METADE", h1), ("2ª METADE", h2)):
        print(
            f"\n{titulo_}  (colunas de líquido = custo "
            + " / ".join(f"{c}%" for c in CUSTOS_PCT)
            + ")"
        )
        print("-" * 100)
        for v in VARIANTES:
            r = avaliar(sinais, sinais[v], ret1, mascara)
            print(linha_variante(v, r, int(mascara.sum())))

    print("\nVEREDITO POR VARIANTE")
    print("-" * 21)
    for v, desc in VARIANTES.items():
        r_t = avaliar(sinais, sinais[v], ret1, todo)
        r_1 = avaliar(sinais, sinais[v], ret1, h1)
        r_2 = avaliar(sinais, sinais[v], ret1, h2)
        print(f"  {v:3} ({desc}): {veredito(r_t, r_1, r_2)}")
    print("\nAVISOS")
    print(
        "  - São 5 variantes: ao testar várias, uma pode parecer boa só por sorte. "
        "Só confie se repetir em outros ativos e outros períodos."
    )
    print(
        "  - Cada operação dura 5 min: o custo (taxa + spread) pesa muito. "
        "Compare sempre o bruto com o líquido."
    )
    print(
        "  - Entrada na abertura da barra seguinte, saída no fechamento dela. "
        "Em mercado real há deslizamento (slippage) que aqui não entra."
    )
    return sinais


def baixar_5m(ticker):
    antigo = cfg.BARRAS_CRIPTO.get("5m")
    cfg.BARRAS_CRIPTO["5m"] = BARRAS_5M_BACKTEST
    try:
        return dados.baixar_dados(ticker, "5m")
    finally:
        cfg.BARRAS_CRIPTO["5m"] = antigo


def main():
    print("BACKTEST DE 5 MINUTOS A FAVOR DA TENDÊNCIA DO DIA")
    print("Exemplos: BTC | ETH | SOL | TESTE | 'sair' encerra")
    while True:
        entrada = input("\nAtivo: ").strip()
        if entrada.lower() in ("sair", "exit", "q"):
            break
        pedido = dados.interpretar_entrada(entrada)
        if pedido is None:
            print("Entrada inválida. Exemplo: BTC")
            continue
        escolha = ativos.resolver(entrada.split()[0])
        if len(escolha) >= 1:
            pedido.ticker, pedido.nome = escolha[0].ticker, escolha[0].nome or None
        ticker = pedido.ticker
        print(f"Baixando {ativos.rotulo(ticker, pedido.nome)} (5 min e diário)...")
        d5 = baixar_5m(ticker)
        d_dia = dados.baixar_dados(ticker, "1d")
        if d5 is None or d_dia is None or len(d5) < AQUECIMENTO + 2000:
            print(
                "Dados insuficientes para o teste (preciso de pelo menos ~2300 barras de 5 min e o diário)."
            )
            continue
        executar(ticker, d5, d_dia, pedido.nome)


if __name__ == "__main__":
    main()
