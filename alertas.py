"""
alertas.py - Modo monitor: reanalisa a cada X minutos e avisa quando algo muda.
Para parar: Ctrl+C.
"""

import time
from pathlib import Path

import pandas as pd

import ativos
import config as cfg
import dados
import indicadores as ind
import leitura as lt
import placar as pl


def _estado(d, p, osc, osciladores):
    u = d.iloc[-1]
    n_sc = sum(1 for i in osciladores if i[3] == 1)
    n_sv = sum(1 for i in osciladores if i[3] == -1)
    return {
        "rotulo": pl.rotulo_tendencia(p),
        "regime": osc["regime"].split(":")[0],
        "preco": float(u["Close"]),
        "rsi": float(u["rsi"]) if pd.notna(u["rsi"]) else float("nan"),
        "acima_res": bool(u["Close"] > d["res20"].iloc[-2]),
        "abaixo_sup": bool(u["Close"] < d["sup20"].iloc[-2]),
        "sc": n_sc >= 3,
        "sv": n_sv >= 3,
        "saldo": float(p["alta"] - p["baixa"]),
    }


def _diferencas(ant, atu):
    msgs = []
    if atu["rotulo"] != ant["rotulo"]:
        msgs.append(f"Tendência mudou: {ant['rotulo']} -> {atu['rotulo']}")
    if atu["regime"] != ant["regime"]:
        msgs.append(f"Regime mudou: {ant['regime']} -> {atu['regime']}")
    if atu["acima_res"] and not ant["acima_res"]:
        msgs.append("Preço ROMPEU a resistência de 20 barras")
    if atu["abaixo_sup"] and not ant["abaixo_sup"]:
        msgs.append("Preço PERDEU o suporte de 20 barras")
    if atu["sc"] and not ant["sc"]:
        msgs.append("Osciladores em SOBRECOMPRA (3 ou mais)")
    if atu["sv"] and not ant["sv"]:
        msgs.append("Osciladores em SOBREVENDA (3 ou mais)")
    return msgs


def _avisar(texto):
    print(texto)
    print("\a", end="")
    try:
        import winsound

        winsound.Beep(1000, 300)
    except Exception:
        pass


def monitorar(pedido, cada_min=5, max_ciclos=None, pausa_s=None):
    """Roda até Ctrl+C. 'max_ciclos' e 'pausa_s' existem para testes."""
    pasta = Path(cfg.PASTA_SAIDA)
    pasta.mkdir(parents=True, exist_ok=True)
    log = pasta / "alertas.log"
    espera = pausa_s if pausa_s is not None else max(60, cada_min * 60)
    nome = pedido.nome or ativos.nome_do_ativo(pedido.ticker)
    print(
        f"Monitorando {ativos.rotulo(pedido.ticker, nome)} ({cfg.INTERVALOS[pedido.intervalo][1]}) a cada {espera / 60:g} min. "
        "Ctrl+C para parar."
    )
    anterior, ciclo = None, 0
    try:
        while max_ciclos is None or ciclo < max_ciclos:
            ciclo += 1
            hora = pd.Timestamp.now().strftime("%d/%m %H:%M:%S")
            df = dados.baixar_dados(pedido.ticker, pedido.intervalo, silencioso=True)
            if df is None:
                print(f"[{hora}] sem dados (nova tentativa no próximo ciclo)")
            else:
                d = ind.calcular_indicadores(df, pedido.intervalo)
                p = pl.calcular_placar(d, pl.calcular_votos(d)).iloc[-1]
                osc = lt.analisar_oscilacao(d)
                atual = _estado(d, p, osc, lt.classificar_osciladores(d.iloc[-1]))
                print(
                    f"[{hora}] {pedido.ticker} {atual['preco']:.6g} | {atual['rotulo']} "
                    f"(alta {p['alta'] * 100:.0f}% / baixa {p['baixa'] * 100:.0f}%) | RSI {atual['rsi']:.0f}"
                )
                if anterior is not None:
                    for m in _diferencas(anterior, atual):
                        _avisar(f"  >>> ALERTA [{hora}] {pedido.ticker}: {m}")
                        with open(log, "a", encoding="utf-8") as f:
                            f.write(
                                f"{hora} | {pedido.ticker} {pedido.intervalo} | {m} | preço {atual['preco']:.6g}\n"
                            )
                anterior = atual
            if max_ciclos is not None and ciclo >= max_ciclos:
                break
            time.sleep(espera)
    except KeyboardInterrupt:
        print("\nMonitor encerrado.")
