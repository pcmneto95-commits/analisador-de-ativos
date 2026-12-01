"""
fontes.py - Fontes de dados com o MENOR atraso possível.

Ordem de tentativa (a primeira que funcionar é usada):
  Cripto (BTC-USD, ETH-USD...):
      1) Binance (tempo real, grátis, sem chave)
      2) Binance - espelho de dados (data-api.binance.vision)
      3) Bybit (tempo real, grátis, sem chave)
      4) Yahoo Finance (fallback, pode ter atraso)
  Ações dos EUA:
      1) Alpaca (tempo real IEX) - SÓ se você configurar as chaves (opcional)
      2) Yahoo Finance
  Futuros, índices, B3, câmbio: Yahoo Finance (não existe fonte grátis melhor).

Só acessa os endereços de config.HOSTS_DADOS.
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

import config as cfg

COLUNAS = ["Open", "High", "Low", "Close", "Volume"]
_PADRAO_BASE = re.compile(r"^[A-Z0-9]{2,10}$")


# ----------------------------------------------------------------------
# Rede (restrita a hosts conhecidos)
# ----------------------------------------------------------------------
def _get_json(url, headers=None, tentativas=2):
    partes = urllib.parse.urlparse(url)
    if partes.scheme != "https" or partes.hostname not in cfg.HOSTS_DADOS:
        raise ValueError("endereço não permitido")
    cab = {"User-Agent": "analisador/1.0"}
    cab.update(headers or {})
    ultimo = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers=cab)
            with urllib.request.urlopen(req, timeout=cfg.TIMEOUT_REDE) as resp:  # nosec - host validado acima
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as erro:
            if erro.code in (400, 401, 403, 404, 451):  # repetir não adianta
                raise
            ultimo = erro
        except Exception as erro:
            ultimo = erro
        time.sleep(0.4 * (i + 1))
    raise ultimo


def _para_df(linhas):
    """linhas: [(timestamp_ms, open, high, low, close, volume), ...] -> DataFrame (UTC)."""
    if not linhas:
        return None
    df = pd.DataFrame(linhas, columns=["t"] + COLUNAS)
    df["t"] = pd.to_datetime(df["t"].astype("int64"), unit="ms", utc=True)
    df = df.drop_duplicates("t").set_index("t").sort_index().astype(float)
    df.index.name = None
    return df.dropna(subset=["Close"])


# ----------------------------------------------------------------------
# Cripto: Binance e Bybit
# ----------------------------------------------------------------------
def par_cripto(ticker):
    """BTC-USD -> BTCUSDT. Retorna None se não for um símbolo de cripto simples."""
    if not ticker.endswith("-USD"):
        return None
    base = ticker[:-4]
    if not _PADRAO_BASE.match(base):
        return None
    return base + "USDT"


def _binance(host, par, intervalo, n_barras):
    passo_ms = cfg.MIN_POR_BARRA[intervalo] * 60_000
    agora_ms = int(time.time() * 1000)
    inicio = agora_ms - n_barras * passo_ms
    linhas = []
    while inicio < agora_ms:
        url = (
            f"https://{host}/api/v3/klines?symbol={par}&interval={intervalo}"
            f"&startTime={inicio}&limit=1000"
        )
        lote = _get_json(url)
        if not isinstance(lote, list) or not lote:
            break
        linhas += [(k[0], k[1], k[2], k[3], k[4], k[5]) for k in lote]
        proximo = int(lote[-1][0]) + passo_ms
        if proximo <= inicio or len(lote) < 1000:
            break
        inicio = proximo
    return _para_df(linhas)


def _bybit(par, intervalo, n_barras):
    mapa = {"1d": "D", "1h": "60", "15m": "15", "5m": "5"}
    passo_ms = cfg.MIN_POR_BARRA[intervalo] * 60_000
    fim = int(time.time() * 1000)
    limite_inicio = fim - n_barras * passo_ms
    linhas = []
    while fim > limite_inicio:
        url = (
            f"https://api.bybit.com/v5/market/kline?category=spot&symbol={par}"
            f"&interval={mapa[intervalo]}&end={fim}&limit=1000"
        )
        resp = _get_json(url)
        lote = (resp.get("result") or {}).get("list") or []
        if resp.get("retCode", 0) != 0 or not lote:
            break
        linhas += [(k[0], k[1], k[2], k[3], k[4], k[5]) for k in lote]
        mais_antigo = min(int(k[0]) for k in lote)
        if mais_antigo >= fim or len(lote) < 1000:
            break
        fim = mais_antigo - 1
    return _para_df(linhas)


def baixar_cripto(ticker, intervalo):
    """Tenta Binance -> espelho Binance -> Bybit. Retorna (DataFrame, fonte) ou (None, None)."""
    par = par_cripto(ticker)
    if par is None:
        return None, None
    n = cfg.BARRAS_CRIPTO.get(intervalo, 3000)
    tentativas = (
        (
            "Binance (tempo real)",
            lambda: _binance("api.binance.com", par, intervalo, n),
        ),
        (
            "Binance espelho (tempo real)",
            lambda: _binance("data-api.binance.vision", par, intervalo, n),
        ),
        ("Bybit (tempo real)", lambda: _bybit(par, intervalo, n)),
    )
    for nome, fn in tentativas:
        try:
            df = fn()
        except Exception:
            continue
        if df is not None and len(df) >= cfg.MIN_BARRAS:
            return df, nome
    return None, None


# ----------------------------------------------------------------------
# Ações dos EUA: Alpaca (opcional, precisa de chave gratuita)
# ----------------------------------------------------------------------
def _chaves_alpaca():
    k, s = (
        os.environ.get("ALPACA_KEY", "").strip(),
        os.environ.get("ALPACA_SECRET", "").strip(),
    )
    return (k, s) if k and s else None


def _acao_eua(ticker):
    return bool(re.fullmatch(r"[A-Z]{1,5}", ticker))


def baixar_alpaca(ticker, intervalo):
    """Retorna (DataFrame, fonte) ou (None, None). Só funciona com ALPACA_KEY/ALPACA_SECRET."""
    chaves = _chaves_alpaca()
    if chaves is None or not _acao_eua(ticker):
        return None, None
    tf = {"1d": "1Day", "1h": "1Hour", "15m": "15Min", "5m": "5Min"}[intervalo]
    dias = {"1d": 365 * 6, "1h": 365 * 2, "15m": 365, "5m": 365}[intervalo]
    inicio = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=dias)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    cab = {"APCA-API-KEY-ID": chaves[0], "APCA-API-SECRET-KEY": chaves[1]}
    linhas, token = [], None
    try:
        for _ in range(30):
            url = (
                f"https://data.alpaca.markets/v2/stocks/{ticker}/bars?timeframe={tf}"
                f"&start={inicio}&limit=10000&adjustment=all&feed=iex"
            )
            if token:
                url += f"&page_token={token}"
            resp = _get_json(url, headers=cab)
            for b in resp.get("bars") or []:
                t = pd.Timestamp(b["t"]).value // 1_000_000  # ms
                linhas.append((t, b["o"], b["h"], b["l"], b["c"], b["v"]))
            token = resp.get("next_page_token")
            if not token:
                break
    except Exception:
        return None, None
    df = _para_df(linhas)
    if df is not None and len(df) >= cfg.MIN_BARRAS:
        return df, "Alpaca IEX (tempo real; volume só da bolsa IEX)"
    return None, None


def baixar_todas(ticker, intervalo, n_barras=None):
    """Para CONFERÊNCIA: baixa de cada fonte separadamente. Retorna {nome: DataFrame em UTC}."""
    out = {}
    par = par_cripto(ticker)
    n = n_barras or cfg.BARRAS_CRIPTO.get(intervalo, 3000)
    if par:
        for nome, fn in (
            ("Binance", lambda: _binance("api.binance.com", par, intervalo, n)),
            (
                "Binance espelho",
                lambda: _binance("data-api.binance.vision", par, intervalo, n),
            ),
            ("Bybit", lambda: _bybit(par, intervalo, n)),
        ):
            try:
                df = fn()
            except Exception:
                df = None
            if df is not None and len(df) >= cfg.MIN_BARRAS:
                out[nome] = df
    df, nome = baixar_alpaca(ticker, intervalo)
    if df is not None:
        out["Alpaca"] = df
    return out


# ----------------------------------------------------------------------
# Ponto de entrada
# ----------------------------------------------------------------------
def baixar_preferida(ticker, intervalo):
    """Melhor fonte disponível para o ativo. (None, None) = usar o Yahoo."""
    if cfg.FONTES_RAPIDAS is False:
        return None, None
    if ticker.endswith("-USD"):
        return baixar_cripto(ticker, intervalo)
    return baixar_alpaca(ticker, intervalo)
