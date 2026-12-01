"""
cache_db.py - Cache local em SQLite (nativo do Python) para histórico de cotações OHLCV.

Salva os dados já baixados em `relatorios/cache_cotacoes.sqlite` para evitar
downloads repetidos dentro da janela de validade (TTL) e também servir como
reserva caso a rede falhe temporariamente.
"""

import json
import sqlite3
import time
from pathlib import Path

import pandas as pd

import config as cfg


def caminho_banco() -> Path:
    """Retorna o caminho do arquivo SQLite dentro da pasta de saída configurada."""
    return Path(cfg.PASTA_SAIDA) / "cache_cotacoes.sqlite"


def _conectar() -> sqlite3.Connection:
    """Abre conexão com o banco SQLite local e garante que as tabelas existam."""
    caminho = caminho_banco()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(caminho), timeout=10)
    con.execute("PRAGMA journal_mode=WAL;")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS cotacoes_ohlcv (
            ticker TEXT NOT NULL,
            intervalo TEXT NOT NULL,
            ts INTEGER NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL,
            PRIMARY KEY (ticker, intervalo, ts)
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS cache_meta (
            ticker TEXT NOT NULL,
            intervalo TEXT NOT NULL,
            atualizado_em REAL NOT NULL,
            fonte TEXT,
            tz TEXT,
            saneamento_json TEXT,
            PRIMARY KEY (ticker, intervalo)
        )
        """
    )
    return con


def _indice_para_epoch_seg(indice: pd.DatetimeIndex) -> list[int]:
    """Converte o índice de datas do DataFrame para segundos UTC inteiros."""
    idx = pd.DatetimeIndex(indice)
    if idx.tz is None:
        idx_utc = idx.tz_localize("UTC")
    else:
        idx_utc = idx.tz_convert("UTC")
    return [int(ts.timestamp()) for ts in idx_utc]


def salvar_ohlcv(ticker: str, intervalo: str, df: pd.DataFrame) -> None:
    """Salva (ou atualiza) as barras OHLCV de um ativo/intervalo no cache SQLite."""
    if df is None or df.empty or ticker == "TESTE":
        return

    tz_nome = str(df.index.tz) if getattr(df.index, "tz", None) is not None else ""
    epochs = _indice_para_epoch_seg(df.index)
    linhas = [
        (
            ticker,
            intervalo,
            epochs[i],
            float(row.Open),
            float(row.High),
            float(row.Low),
            float(row.Close),
            float(row.Volume) if hasattr(row, "Volume") else 0.0,
        )
        for i, row in enumerate(df.itertuples(index=False))
    ]

    fonte = df.attrs.get("fonte", "")
    saneamento = list(df.attrs.get("saneamento", []))
    saneamento_json = json.dumps(saneamento, ensure_ascii=False)

    con = _conectar()
    try:
        with con:
            con.execute(
                "DELETE FROM cotacoes_ohlcv WHERE ticker = ? AND intervalo = ?",
                (ticker, intervalo),
            )
            con.executemany(
                """
                INSERT OR REPLACE INTO cotacoes_ohlcv
                    (ticker, intervalo, ts, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                linhas,
            )
            con.execute(
                """
                INSERT OR REPLACE INTO cache_meta
                    (ticker, intervalo, atualizado_em, fonte, tz, saneamento_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ticker, intervalo, time.time(), fonte, tz_nome, saneamento_json),
            )
    finally:
        con.close()


def carregar_ohlcv(
    ticker: str,
    intervalo: str,
    ttl_seg: float | None = None,
    permitir_expirado: bool = False,
) -> pd.DataFrame | None:
    """
    Busca as barras OHLCV salvas no cache SQLite local.

    Retorna None se não houver registro ou se o TTL tiver expirado
    (a menos que `permitir_expirado=True`).
    """
    if ticker == "TESTE":
        return None
    caminho = caminho_banco()
    if not caminho.exists():
        return None

    con = _conectar()
    try:
        meta = con.execute(
            """
            SELECT atualizado_em, fonte, tz, saneamento_json
            FROM cache_meta
            WHERE ticker = ? AND intervalo = ?
            """,
            (ticker, intervalo),
        ).fetchone()
        if meta is None:
            return None

        atualizado_em, fonte, tz_nome, saneamento_json = meta
        idade = time.time() - float(atualizado_em)
        expirado = ttl_seg is not None and idade > ttl_seg
        if expirado and not permitir_expirado:
            return None

        registros = con.execute(
            """
            SELECT ts, open, high, low, close, volume
            FROM cotacoes_ohlcv
            WHERE ticker = ? AND intervalo = ?
            ORDER BY ts ASC
            """,
            (ticker, intervalo),
        ).fetchall()
    finally:
        con.close()

    if not registros:
        return None

    df = pd.DataFrame(
        registros,
        columns=["ts", "Open", "High", "Low", "Close", "Volume"],
    )
    indice = pd.to_datetime(df.pop("ts"), unit="s", utc=True)
    if tz_nome:
        try:
            indice = indice.dt.tz_convert(tz_nome)
        except Exception:
            indice = indice.dt.tz_convert("America/Sao_Paulo")
    else:
        indice = indice.dt.tz_localize(None)
    df.index = pd.DatetimeIndex(indice)

    try:
        saneamento = json.loads(saneamento_json) if saneamento_json else []
    except ValueError:
        saneamento = []
    if expirado:
        saneamento.append(
            "Sem resposta da rede: usando histórico salvo no cache local (pode estar defasado)."
        )

    df.attrs["fonte"] = fonte or "Cache local (SQLite)"
    df.attrs["saneamento"] = saneamento
    df.attrs["cache"] = True
    return df


def limpar_cache(ticker: str | None = None) -> None:
    """Remove dados do cache SQLite (de um ativo específico ou de todo o banco)."""
    caminho = caminho_banco()
    if not caminho.exists():
        return
    con = _conectar()
    try:
        with con:
            if ticker is None:
                con.execute("DELETE FROM cotacoes_ohlcv")
                con.execute("DELETE FROM cache_meta")
            else:
                con.execute("DELETE FROM cotacoes_ohlcv WHERE ticker = ?", (ticker,))
                con.execute("DELETE FROM cache_meta WHERE ticker = ?", (ticker,))
    finally:
        con.close()
