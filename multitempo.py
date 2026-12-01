"""
multitempo.py - Analisa vários intervalos ao mesmo tempo e mede o alinhamento.
"""

import pandas as pd

import config as cfg
import dados
import indicadores as ind
import placar as pl


def _cortar(df, intervalo, corte):
    """Mantém só as barras que já estavam FECHADAS no instante 'corte' (sem olhar o futuro)."""
    if corte is None:
        return df
    dur = pd.Timedelta(minutes=cfg.MIN_POR_BARRA[intervalo])
    c = corte
    if df.index.tz is None and c.tzinfo is not None:
        c = c.tz_localize(None)
    elif df.index.tz is not None and c.tzinfo is None:
        c = c.tz_localize(df.index.tz)
    return df[(df.index + dur) <= c]


def analisar_mtf(ticker, corte=None, detalhe=None):
    """
    Retorna (linhas, saldo_ponderado, rotulo_alinhamento, ok).
    saldo_ponderado vai de -1 (tudo baixista) a +1 (tudo altista).
    Se 'detalhe' for uma lista, ela recebe um dict por intervalo (itv, saldo, dir, adx, alta, baixa, neutra).
    """
    resultados = []
    for itv in cfg.INTERVALOS_MTF:
        df = dados.baixar_dados(ticker, itv, silencioso=True)
        if df is None:
            continue
        df = _cortar(df, itv, corte)
        if len(df) < cfg.MIN_BARRAS:
            continue
        d = ind.calcular_indicadores(df, itv)
        placar = pl.calcular_placar(d, pl.calcular_votos(d)).iloc[-1]
        if placar.isna().any():
            continue
        u = d.iloc[-1]
        resultados.append(
            {
                "itv": itv,
                "nome": cfg.INTERVALOS[itv][1],
                "p": placar,
                "saldo": placar["alta"] - placar["baixa"],
                "dir": pl.direcao(placar),
                "adx": u["adx"],
                "rsi": u["rsi"],
            }
        )

    if len(resultados) < 2:
        return (
            [
                "Não consegui dados de intervalos suficientes para comparar (em datas antigas, os intervalos menores não existem)."
            ],
            0.0,
            "indisponível",
            False,
        )

    linhas = [
        f"  {'Intervalo':<8}{'Alta':>6}{'Baixa':>7}{'Neutra':>8}{'ADX':>6}{'RSI':>6}  Leitura"
    ]
    for r in resultados:
        p = r["p"]
        linhas.append(
            f"  {r['itv']:<8}{p['alta'] * 100:>5.0f}%{p['baixa'] * 100:>6.0f}%{p['neutra'] * 100:>7.0f}%"
            f"{r['adx']:>6.0f}{r['rsi']:>6.0f}  {pl.rotulo_tendencia(p)}"
        )

    if detalhe is not None:
        detalhe += [
            {
                "itv": r["itv"],
                "saldo": float(r["saldo"]),
                "dir": int(r["dir"]),
                "adx": float(r["adx"]),
                "alta": float(r["p"]["alta"]),
                "baixa": float(r["p"]["baixa"]),
                "neutra": float(r["p"]["neutra"]),
            }
            for r in resultados
        ]
    pesos = [cfg.PESO_MTF.get(r["itv"], 1.0) for r in resultados]
    saldo = sum(w * r["saldo"] for w, r in zip(pesos, resultados)) / sum(pesos)
    direcoes = [r["dir"] for r in resultados]
    if all(x == 1 for x in direcoes):
        rotulo = "TODOS os intervalos apontam ALTA (alinhamento forte)"
    elif all(x == -1 for x in direcoes):
        rotulo = "TODOS os intervalos apontam BAIXA (alinhamento forte)"
    elif saldo > 0.15:
        rotulo = "Maioria ponderada para ALTA (alinhamento parcial)"
    elif saldo < -0.15:
        rotulo = "Maioria ponderada para BAIXA (alinhamento parcial)"
    else:
        rotulo = "Intervalos DIVERGEM entre si (sem alinhamento)"
    linhas.append(
        f"  Alinhamento: {rotulo}  (saldo ponderado {saldo * 100:+.0f} pts; intervalo maior pesa mais)"
    )
    if (
        resultados[0]["dir"] != resultados[-1]["dir"]
        and resultados[0]["dir"]
        and resultados[-1]["dir"]
    ):
        linhas.append(
            "  Atenção: o intervalo menor vai contra o maior. Operar contra o maior costuma ser mais arriscado."
        )
    return linhas, float(saldo), rotulo, True
