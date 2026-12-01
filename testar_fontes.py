"""
testar_fontes.py - Mede o ATRASO real dos dados na sua internet.
Rodar:  python testar_fontes.py
Opcional: python testar_fontes.py BTC-USD NQ=F AAPL
"""

import sys
import time

import pandas as pd

import config as cfg
import dados

PADRAO = ["BTC-USD", "ETH-USD", "NQ=F", "ES=F", "AAPL", "PETR4.SA"]


def medir(ticker, intervalo="5m"):
    t0 = time.time()
    df = dados.baixar_dados(ticker, intervalo, silencioso=True)
    seg = time.time() - t0
    if df is None:
        print(f"{ticker:10} FALHOU (sem dados em nenhuma fonte)")
        return
    agora = pd.Timestamp.now(tz=df.index.tz)
    idade = (agora - df.index[-1]).total_seconds() / 60
    atraso = max(0.0, idade - cfg.MIN_POR_BARRA[intervalo])
    print(
        f"{ticker:10} {df.attrs.get('fonte', '?'):45} barras={len(df):5} "
        f"última barra começou há {idade:6.1f} min | atraso ~{atraso:6.1f} min | baixou em {seg:4.1f}s"
    )


if __name__ == "__main__":
    print("Atraso por fonte (barras de 5 min). Atraso ~0 = tempo real.")
    print(
        "Obs.: se o mercado do ativo estiver FECHADO, o atraso aparece alto e é normal.\n"
    )
    for t in sys.argv[1:] or PADRAO:
        medir(t)
    if not sys.argv[1:]:
        print("\nComparação (BTC-USD pelo Yahoo, para ver a diferença):")
        cfg.FONTES_RAPIDAS = False
        medir("BTC-USD")
