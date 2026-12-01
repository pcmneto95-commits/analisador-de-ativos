"""
frescor.py - QUÃO NOVO É O DADO? Mede o atraso real da fonte e mostra, junto com os valores, quanto o
preço costuma andar nesse tempo de atraso.

Como mede: baixa as últimas barras de 1 MINUTO da mesma fonte e compara o horário da última com o relógio.
  - Binance (cripto): atraso de ~0 a 1 minuto = tempo real.
  - Yahoo (futuros, ações, B3): costuma vir 10 a 15 minutos atrasado.
Também diz se a barra analisada ainda está em formação e estima "a diferença esperada só por causa do atraso":
mediana e percentil 90 da variação do preço em janelas do tamanho do atraso, nas últimas ~1000 barras de 1 minuto.
É uma estimativa estatística, não uma garantia: o preço pode andar mais ou menos que isso.

Nunca levanta erro: se algo falhar devolve {"disponivel": False, "motivo": ...} e o resto da análise segue.
"""

import numpy as np
import pandas as pd

import config as cfg

FUSO = "America/Sao_Paulo"
LIMITE_TEMPO_REAL_MIN = 3  # até aqui conta como tempo real
LIMITE_ATRASADO_MIN = 45  # acima disso: mercado fechado ou fonte parada


# ----------------------------------------------------------------------
# Download das barras de 1 minuto
# ----------------------------------------------------------------------
def _baixar_1m(ticker):
    """Retorna (DataFrame com Close, nome da fonte) ou (None, None). O índice vem com fuso."""
    try:
        import fontes

        par = fontes.par_cripto(ticker)
        if par:
            for host in ("api.binance.com", "data-api.binance.vision"):
                try:
                    lote = fontes._get_json(
                        f"https://{host}/api/v3/klines?symbol={par}&interval=1m&limit=1000",
                        tentativas=1,
                    )
                except Exception:
                    continue
                df = (
                    fontes._para_df(
                        [(k[0], k[1], k[2], k[3], k[4], k[5]) for k in lote]
                    )
                    if isinstance(lote, list)
                    else None
                )
                if df is not None and len(df):
                    return df, "Binance"
    except Exception:
        pass
    try:
        import yfinance as yf

        import validacao

        df = yf.download(
            ticker, period="2d", interval="1m", auto_adjust=True, progress=False
        )
        close = validacao.validar_fechamentos_df(df, [ticker], normalizar_data=False)
        if close is None or close.empty:
            return None, None
        return close.rename(columns={ticker: "Close"}), "Yahoo Finance"
    except Exception:
        return None, None


# ----------------------------------------------------------------------
# Cálculos (puros: fáceis de testar)
# ----------------------------------------------------------------------
def _para_brasilia(indice):
    indice = pd.DatetimeIndex(indice)
    return indice.tz_localize(FUSO) if indice.tz is None else indice.tz_convert(FUSO)


def estado_do_atraso(atraso_min):
    if atraso_min <= LIMITE_TEMPO_REAL_MIN:
        return "tempo_real"
    if atraso_min <= LIMITE_ATRASADO_MIN:
        return "atrasado"
    return "parado"


def variacao_no_atraso(df1m, janela_min):
    """Quanto o preço costuma andar em `janela_min` minutos (só janelas contínuas, sem pular pausa de mercado).
    Retorna dict ou None se houver poucas amostras."""
    k = int(max(1, min(120, round(janela_min))))
    c = df1m["Close"].to_numpy(dtype=float)
    if len(c) < k + 60:
        return None
    t = _para_brasilia(df1m.index).asi8.astype("int64") / 6e10  # minutos
    span = t[k:] - t[:-k]
    dif = np.abs(c[k:] - c[:-k])
    ok = (span <= 1.6 * k) & np.isfinite(dif)
    dif = dif[ok]
    if len(dif) < 50:
        return None
    ref = float(c[-1])
    med, p90 = float(np.median(dif)), float(np.percentile(dif, 90))
    return {
        "janela_min": k,
        "mediana": med,
        "p90": p90,
        "mediana_pct": med / ref * 100 if ref else None,
        "p90_pct": p90 / ref * 100 if ref else None,
        "amostras": len(dif),
    }


def descrever_barra(ultima_barra, intervalo, agora):
    """Início, fim e se a barra ainda está em formação (agora < fim)."""
    ini = pd.Timestamp(ultima_barra)
    ini = ini.tz_localize(FUSO) if ini.tzinfo is None else ini.tz_convert(FUSO)
    fim = ini + pd.Timedelta(minutes=cfg.MIN_POR_BARRA[intervalo])
    return {
        "inicio": ini.strftime("%d/%m %H:%M"),
        "fim": fim.strftime("%d/%m %H:%M"),
        "em_formacao": bool(agora < fim),
        "faltam_min": max(0.0, (fim - agora).total_seconds() / 60),
        "intervalo_nome": cfg.INTERVALOS[intervalo][1],
    }


def calcular(df1m, fonte, ultima_barra, intervalo, agora):
    """Junta tudo. df1m: barras de 1 min; agora: Timestamp com fuso."""
    idx = _para_brasilia(df1m.index)
    ultimo = idx[-1]
    atraso = max(0.0, (agora - ultimo).total_seconds() / 60)
    out = {
        "disponivel": True,
        "fonte": fonte,
        "agora": agora.strftime("%H:%M:%S"),
        "ultimo_dado": ultimo.strftime("%d/%m %H:%M"),
        "ultimo_dado_hoje": bool(ultimo.date() == agora.date()),
        "atraso_min": round(atraso, 1),
        "estado": estado_do_atraso(atraso),
        "preco_ultimo_minuto": float(df1m["Close"].iloc[-1]),
        "barra": descrever_barra(ultima_barra, intervalo, agora),
        "variacao": variacao_no_atraso(df1m, atraso) if atraso >= 2 else None,
    }
    return out


def montar(ticker, ultima_barra, intervalo, passado=False, agora=None, baixar=None):
    """Ponto de entrada. Nunca levanta erro."""
    try:
        if ticker == "TESTE":
            return {"disponivel": False, "motivo": "teste"}
        if passado:
            return {"disponivel": False, "motivo": "passado"}
        agora = agora if agora is not None else pd.Timestamp.now(tz=FUSO)
        df1m, fonte = (baixar or _baixar_1m)(ticker)
        if df1m is None or len(df1m) == 0:
            return {"disponivel": False, "motivo": "sem_dados"}
        return calcular(df1m, fonte, ultima_barra, intervalo, agora)
    except Exception as erro:
        return {"disponivel": False, "motivo": f"erro ({type(erro).__name__})"}
