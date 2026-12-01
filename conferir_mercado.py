"""
conferir_mercado.py - O que o programa mostra BATE com o mercado real?

Três conferências:
  1) DADOS: compara os preços de fontes diferentes (Binance x Bybit x Yahoo...) barra a barra.
     Se duas fontes independentes concordam, os preços do programa são confiáveis.
  2) INDICADORES: imprime um "cartão de conferência" com os valores da última barra FECHADA
     (preço, médias, RSI, MACD, ADX, VWAP...). Você abre o gráfico no TradingView, no mesmo
     ativo e intervalo, e compara com o mesmo candle.
  3) PROBABILIDADES: no histórico, quando o placar dizia "altista" ou "baixista", o preço
     realmente subiu ou caiu na proporção que o relatório sugere?

Uso:  python conferir_mercado.py      (ex.: BTC 15m | ETH 1h | BTC 5m)
"""

import numpy as np
import pandas as pd

import ativos
import backtest as bt
import config as cfg
import dados
import fontes
import indicadores
import placar as pl

BARRAS_CONFERENCIA = 500  # quantas barras fechadas comparar entre fontes
LIMITE_MEDIANA_BPS = 3.0  # diferença mediana de fechamento aceitável (1 bps = 0,01%)
LIMITE_P95_BPS = 15.0
BARRAS_CALIBRACAO = 20000
H_CALIBRACAO = (1, 5, 12)
ROTULOS_FAIXA = ["muito baixista", "baixista", "neutro", "altista", "muito altista"]
SEPARACAO_MINIMA = (
    0.03  # 3 pontos percentuais entre a faixa mais altista e a mais baixista
)


# ----------------------------------------------------------------------
# 1) DADOS ENTRE FONTES
# ----------------------------------------------------------------------
def _utc(df):
    d = df.copy()
    d.index = (
        d.index.tz_convert("UTC")
        if d.index.tz is not None
        else d.index.tz_localize("UTC")
    )
    return d


def comparar_fontes(ref, outra, n=BARRAS_CONFERENCIA):
    """Compara duas séries de barras (descarta a última, ainda aberta). Retorna dict de estatísticas."""
    a, b = _utc(ref).iloc[:-1].tail(n * 2), _utc(outra).iloc[:-1]
    comum = a.index.intersection(b.index)[-n:]
    if len(comum) < 30:
        return None
    a, b = a.loc[comum], b.loc[comum]
    bps = lambda x, y: ((y / x - 1) * 10000).abs()
    dc = bps(a["Close"], b["Close"])
    dh = bps(a["High"], b["High"])
    dl = bps(a["Low"], b["Low"])
    vol = (b["Volume"] / a["Volume"].replace(0, np.nan)).replace(
        [np.inf, -np.inf], np.nan
    )
    r = {
        "n": len(comum),
        "mediana": float(dc.median()),
        "p95": float(dc.quantile(0.95)),
        "max": float(dc.max()),
        "high_med": float(dh.median()),
        "low_med": float(dl.median()),
        "vol_razao": float(vol.median()) if vol.notna().any() else float("nan"),
        "de": comum[0],
        "ate": comum[-1],
    }
    r["bate"] = r["mediana"] <= LIMITE_MEDIANA_BPS and r["p95"] <= LIMITE_P95_BPS
    return r


def conferir_dados(ticker, intervalo):
    fontes_ok = fontes.baixar_todas(
        ticker, intervalo, n_barras=BARRAS_CONFERENCIA + 100
    )
    y = dados._baixar_yahoo(ticker, intervalo, silencioso=True)
    if y is not None:
        fontes_ok["Yahoo"] = y
    print("\n1. OS PREÇOS BATEM ENTRE FONTES DIFERENTES?")
    print("-" * 44)
    if len(fontes_ok) < 2:
        print(
            f"  Só consegui baixar de: {', '.join(fontes_ok) or 'nenhuma fonte'}. Sem segunda fonte não há como comparar aqui."
        )
        print("  Use a conferência 2 (cartão) para comparar com o TradingView.")
        return fontes_ok
    nomes = list(fontes_ok)
    ref = nomes[0]
    print(
        f"  Referência: {ref} | últimas {BARRAS_CONFERENCIA} barras fechadas em comum | 1 bps = 0,01%"
    )
    for nome in nomes[1:]:
        r = comparar_fontes(fontes_ok[ref], fontes_ok[nome])
        if r is None:
            print(f"  {nome}: poucas barras em comum com {ref}, não dá para comparar.")
            continue
        status = "BATE" if r["bate"] else "NÃO BATE"
        print(
            f"  {nome:16} {status:8} | {r['n']} barras | fechamento: mediana {r['mediana']:.1f} bps, "
            f"95% das barras até {r['p95']:.1f} bps, pior {r['max']:.1f} bps | "
            f"máxima/mínima (mediana) {r['high_med']:.1f}/{r['low_med']:.1f} bps | "
            f"volume {r['vol_razao']:.2f}x o da referência"
        )
    print(
        "  Obs.: em cripto, USDT x USD (Yahoo) difere alguns bps, e o volume muda de corretora para corretora "
        "(isso é normal; o preço é o que importa)."
    )
    ult = {n: _utc(df).index[-1] for n, df in fontes_ok.items()}
    print(
        "  Última barra de cada fonte (UTC): "
        + " | ".join(f"{n} {t:%d/%m %H:%M}" for n, t in ult.items())
    )
    return fontes_ok


# ----------------------------------------------------------------------
# 2) CARTÃO DE CONFERÊNCIA COM O TRADINGVIEW
# ----------------------------------------------------------------------
def cartao(df, intervalo):
    d = indicadores.calcular_indicadores(df, intervalo)
    b = d.iloc[-2]  # última barra FECHADA
    t = d.index[-2]
    print(
        "\n2. CARTÃO DE CONFERÊNCIA (compare com o TradingView, mesmo ativo e mesmo intervalo)"
    )
    print("-" * 80)
    t_utc = t.tz_convert("UTC") if t.tz is not None else t
    print(
        f"  Barra: abriu em {t:%d/%m/%Y %H:%M} (horário de Brasília) = {t_utc:%d/%m %H:%M} UTC | última barra FECHADA"
    )
    linhas = [
        (
            "Abertura / Máxima / Mínima / Fechamento",
            f"{b['Open']:.2f} / {b['High']:.2f} / {b['Low']:.2f} / {b['Close']:.2f}",
        ),
        ("Volume", f"{b['Volume']:,.2f}"),
        (
            "Média móvel 20 / 50 / 200 (SMA)",
            f"{b['sma20']:.2f} / {b['sma50']:.2f} / {b['sma200']:.2f}",
        ),
        ("EMA 9 / EMA 21", f"{b['ema9']:.2f} / {b['ema21']:.2f}"),
        ("RSI (14)", f"{b['rsi']:.2f}"),
        (
            "MACD (12,26,9): linha / sinal / histograma",
            f"{b['macd']:.2f} / {b['macd_sinal']:.2f} / {b['macd_hist']:.2f}",
        ),
        (
            "Bollinger (20,2): inferior / superior",
            f"{b['bb_inf']:.2f} / {b['bb_sup']:.2f}",
        ),
        ("ATR (14)", f"{b['atr']:.2f}"),
        (
            "ADX (14) / DI+ / DI-",
            f"{b['adx']:.2f} / {b['di_mais']:.2f} / {b['di_menos']:.2f}",
        ),
        ("Estocástico %K / %D (14,3,3)", f"{b['stoch_k']:.2f} / {b['stoch_d']:.2f}"),
        ("CCI (20)", f"{b['cci']:.2f}"),
        ("VWAP do dia (UTC)", f"{b['vwap']:.2f}" if not pd.isna(b["vwap"]) else "n/d"),
    ]
    for nome, valor in linhas:
        print(f"  {nome:46} {valor}")
    print(
        "\n  Como conferir: no TradingView, abra o mesmo par (ex.: BINANCE:BTCUSDT), o mesmo intervalo, e passe o"
    )
    print(
        "  mouse na vela com o mesmo horário. Adicione RSI, MACD, Bollinger, ADX e médias com os mesmos períodos."
    )
    print(
        "  Preço e volume devem ser iguais ou quase. RSI, MACD e ADX podem diferir por 0,1 a 1 ponto (histórico inicial"
    )
    print(
        "  diferente). O VWAP do TradingView reinicia à meia-noite UTC no cripto, como aqui."
    )


# ----------------------------------------------------------------------
# 3) AS PROBABILIDADES BATEM COM A REALIDADE?
# ----------------------------------------------------------------------
def calibrar(saldo, fwd):
    """
    saldo: Series (alta - baixa do placar, -1 a +1) | fwd: retorno futuro (mesmo índice).
    Retorna lista de dicts por faixa (0 = muito baixista ... 4 = muito altista).
    """
    faixa = pd.cut(
        saldo, bins=[-1.01, -0.5, -0.15, 0.15, 0.5, 1.01], labels=False
    ).astype(float)
    ok = faixa.notna() & fwd.notna()
    base = float((fwd[ok] > 0).mean()) if ok.any() else float("nan")
    out = []
    for f in range(5):
        r = fwd[ok & (faixa == f)]
        n = len(r)
        if n == 0:
            out.append({"faixa": f, "n": 0})
            continue
        sobe = int((r > 0).sum())
        lo, hi = pl.intervalo_wilson(sobe, n)
        out.append(
            {
                "faixa": f,
                "n": n,
                "p_sobe": sobe / n,
                "ic": (lo, hi),
                "media": float(r.mean() * 100),
                "base": base,
            }
        )
    return out


def veredito_calibracao(linhas, min_n=100):
    validas = [x for x in linhas if x["n"] >= min_n]
    if len(validas) < 2:
        return "poucos dados para concluir"
    baixa, alta = validas[0], validas[-1]
    sep = alta["p_sobe"] - baixa["p_sobe"]
    separa_ic = alta["ic"][0] > baixa["ic"][1]
    if sep >= SEPARACAO_MINIMA and separa_ic:
        return (
            f"SEPARA: na faixa mais altista subiu {alta['p_sobe'] * 100:.1f}% das vezes e na mais baixista "
            f"{baixa['p_sobe'] * 100:.1f}% (diferença de {sep * 100:.1f} pontos, estatisticamente distinta)"
        )
    return (
        f"NÃO SEPARA: faixa mais altista subiu {alta['p_sobe'] * 100:.1f}% e a mais baixista {baixa['p_sobe'] * 100:.1f}% "
        f"(diferença de {sep * 100:.1f} pontos). As porcentagens do placar NÃO são probabilidades reais."
    )


def conferir_probabilidades(df, intervalo):
    d = indicadores.calcular_indicadores(df, intervalo)
    placar = pl.calcular_placar(d, pl.calcular_votos(d))
    saldo = (placar["alta"] - placar["baixa"]).iloc[250:]
    print(
        f"\n3. AS PROBABILIDADES DO PLACAR BATEM COM A REALIDADE?  ({len(saldo)} barras de {intervalo})"
    )
    print("-" * 80)
    print(
        "  Para cada faixa do placar: em quantas vezes o preço REALMENTE subiu nas barras seguintes."
    )
    print(
        "  Se o placar fosse bom, a chance de subir cresceria de 'muito baixista' para 'muito altista'."
    )
    print(
        "  Obs.: acima de 1 barra, as janelas se sobrepõem, então os intervalos de confiança são otimistas;"
    )
    print(
        "  desconfie de diferenças pequenas e só confie em separação grande que apareça em vários ativos."
    )
    for h in H_CALIBRACAO:
        fwd = bt.retorno_futuro(d, h).iloc[250:]
        linhas = calibrar(saldo, fwd)
        base = next((x["base"] for x in linhas if x["n"]), float("nan"))
        print(
            f"\n  Daqui a {h} barra(s) de {intervalo} (preço subiu em {base * 100:.1f}% de todas as barras):"
        )
        for x in linhas:
            nome = ROTULOS_FAIXA[x["faixa"]]
            if x["n"] == 0:
                print(f"    {nome:15} sem casos")
                continue
            print(
                f"    {nome:15} n = {x['n']:6} | subiu {x['p_sobe'] * 100:5.1f}% (IC {x['ic'][0] * 100:.1f}-{x['ic'][1] * 100:.1f}) "
                f"| variação média {x['media']:+.3f}%"
            )
        print(f"    -> {veredito_calibracao(linhas)}")


def main():
    print("CONFERIR O MERCADO: os dados e as probabilidades batem com a realidade?")
    print("Exemplos: BTC 15m | ETH 1h | BTC 5m | 'sair' encerra")
    while True:
        entrada = input("\nAtivo e intervalo: ").strip()
        if entrada.lower() in ("sair", "exit", "q"):
            break
        pedido = dados.interpretar_entrada(entrada)
        if pedido is None:
            print("Entrada inválida. Exemplo: BTC 15m")
            continue
        escolha = ativos.resolver(entrada.split()[0])
        if escolha:
            pedido.ticker, pedido.nome = escolha[0].ticker, escolha[0].nome or None
        ticker, intervalo = pedido.ticker, pedido.intervalo
        print(
            f"Ativo: {ativos.rotulo(ticker, pedido.nome)} | barras de {cfg.INTERVALOS[intervalo][1]}"
        )
        print("Baixando de várias fontes (pode levar alguns segundos)...")
        conferir_dados(ticker, intervalo)
        antigo = cfg.BARRAS_CRIPTO.get(intervalo)
        cfg.BARRAS_CRIPTO[intervalo] = BARRAS_CALIBRACAO
        try:
            df = dados.baixar_dados(ticker, intervalo)
        finally:
            cfg.BARRAS_CRIPTO[intervalo] = antigo
        if df is None or len(df) < 600:
            print("Dados insuficientes para as conferências 2 e 3.")
            continue
        print(f"\nFonte usada nas conferências 2 e 3: {df.attrs.get('fonte', '?')}")
        cartao(df, intervalo)
        conferir_probabilidades(df, intervalo)


if __name__ == "__main__":
    main()
