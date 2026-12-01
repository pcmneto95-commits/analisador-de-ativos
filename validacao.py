"""
validacao.py - Validação e proteção de dados externos (especialmente yfinance) usando Pydantic.

Evita que retornos vazios, colunas ausentes, valores NaN/infinitos ou formatos
inesperados das APIs externas travem o restante da análise.
"""

import math

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _numero_finito(valor):
    """Converte para float e garante que o número é finito (não é NaN nem infinito)."""
    if valor is None:
        raise ValueError("valor nulo")
    num = float(valor)
    if not math.isfinite(num):
        raise ValueError("valor não finito (NaN ou infinito)")
    return num


class BarraOHLCV(BaseModel):
    """Modelo Pydantic que representa uma barra válida de preço e volume (OHLCV)."""

    model_config = ConfigDict(extra="ignore")

    open: float = Field(gt=0, description="Preço de abertura positivo")
    high: float = Field(gt=0, description="Preço máximo positivo")
    low: float = Field(gt=0, description="Preço mínimo positivo")
    close: float = Field(gt=0, description="Preço de fechamento positivo")
    volume: float = Field(
        default=0.0, ge=0, description="Volume negociado não negativo"
    )

    @field_validator("open", "high", "low", "close", "volume", mode="before")
    @classmethod
    def validar_finito(cls, v):
        return _numero_finito(v)

    @model_validator(mode="after")
    def validar_limites_barra(self):
        if self.high < self.low:
            raise ValueError("máxima menor que a mínima")
        return self


class NoticiaYahoo(BaseModel):
    """Modelo Pydantic para validar itens de notícia retornados pelo yfinance."""

    model_config = ConfigDict(extra="ignore")

    title: str | None = None
    content: dict | None = None

    def obter_titulo(self) -> str | None:
        """Extrai o título da notícia de forma segura, suportando formatos antigos e novos do yfinance."""
        titulo = self.title or (self.content or {}).get("title")
        if isinstance(titulo, str) and titulo.strip():
            return titulo.strip()
        return None


class FundamentosYahoo(BaseModel):
    """Modelo Pydantic para validar indicadores fundamentalistas retornados pelo yfinance."""

    model_config = ConfigDict(extra="ignore")

    marketCap: float | None = None
    trailingPE: float | None = None
    forwardPE: float | None = None
    profitMargins: float | None = None
    revenueGrowth: float | None = None
    debtToEquity: float | None = None
    targetMeanPrice: float | None = None
    recommendationMean: float | None = None

    @field_validator("*", mode="before")
    @classmethod
    def limpar_nao_finitos(cls, v):
        if v is None or isinstance(v, bool):
            return None
        try:
            num = float(v)
        except (TypeError, ValueError):
            return None
        return num if math.isfinite(num) else None


def validar_ohlcv_df(df, minimo_barras: int = 0):
    """
    Valida e padroniza um DataFrame OHLCV vindo do yfinance ou de outras fontes.

    Retorna (df_limpo, avisos). Se o DataFrame estiver vazio, sem colunas
    essenciais ou abaixo de `minimo_barras`, retorna (None, avisos).
    """
    avisos = []
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None, ["Nenhum dado de preço retornado pela fonte."]

    df = df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    obrigatorias = ("Open", "High", "Low", "Close")
    faltando = [c for c in obrigatorias if c not in df.columns]
    if faltando:
        return None, [f"Colunas essenciais ausentes nos dados: {', '.join(faltando)}."]

    if "Volume" not in df.columns:
        df["Volume"] = 0.0

    colunas = ["Open", "High", "Low", "Close", "Volume"]
    df = df[colunas].copy()

    for col in colunas:
        df[col] = pd.to_numeric(df[col], errors="coerce").replace(
            [float("inf"), float("-inf")], float("nan")
        )

    antes = len(df)
    validos = (
        df[list(obrigatorias)].notna().all(axis=1)
        & (df[list(obrigatorias)] > 0).all(axis=1)
        & (df["High"] >= df["Low"])
    )
    df = df[validos]
    descartadas = antes - len(df)
    if descartadas > 0:
        avisos.append(
            f"{descartadas} barra(s) inválida(s) (vazia, zero ou inconsistente) descartada(s) na validação."
        )

    if df.empty:
        return None, [*avisos, "Todas as barras retornadas eram inválidas."]

    df["Volume"] = df["Volume"].fillna(0.0).clip(lower=0.0)

    # Valida a primeira e a última barra com o esquema Pydantic para garantir o contrato final
    for idx in (0, -1):
        linha = df.iloc[idx]
        BarraOHLCV(
            open=linha["Open"],
            high=linha["High"],
            low=linha["Low"],
            close=linha["Close"],
            volume=linha["Volume"],
        )

    if minimo_barras > 0 and len(df) < minimo_barras:
        avisos.append(
            f"Histórico insuficiente: {len(df)} barra(s) (mínimo {minimo_barras})."
        )
        return None, avisos

    return df, avisos


def validar_fechamentos_df(df, simbolos, normalizar_data: bool = True):
    """
    Valida e extrai a matriz de preços de fechamento ('Close') retornada por `yf.download`.
    Retorna DataFrame limpo ou None se não houver dados válidos.
    """
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None

    simbolos = list(simbolos)
    if not simbolos:
        return None

    if isinstance(df.columns, pd.MultiIndex):
        if "Close" not in df.columns.get_level_values(0):
            return None
        close = df["Close"].copy()
    else:
        if "Close" not in df.columns:
            return None
        close = df[["Close"]].rename(columns={"Close": simbolos[0]}).copy()

    if isinstance(close, pd.Series):
        close = close.to_frame(simbolos[0])

    for col in close.columns:
        close[col] = pd.to_numeric(close[col], errors="coerce").replace(
            [float("inf"), float("-inf")], float("nan")
        )

    close.index = pd.to_datetime(close.index, errors="coerce")
    close = close[close.index.notna()]
    if close.empty:
        return None
    if normalizar_data:
        if getattr(close.index, "tz", None) is not None:
            close.index = close.index.tz_localize(None)
        close.index = close.index.normalize()
    close = close.dropna(how="all")
    return None if close.empty else close


def extrair_titulos_noticias(itens, limite: int = 8) -> list[str]:
    """Valida a lista de notícias do yfinance com Pydantic e retorna apenas títulos válidos."""
    if not isinstance(itens, list):
        return []
    titulos = []
    for item in itens[:limite]:
        if not isinstance(item, dict):
            continue
        titulo = NoticiaYahoo.model_validate(item).obter_titulo()
        if titulo:
            titulos.append(titulo)
    return titulos


def validar_fundamentos_yahoo(info) -> dict:
    """Valida o dicionário `.info` do yfinance com Pydantic, descartando valores inválidos."""
    if not isinstance(info, dict) or not info:
        return {}
    modelo = FundamentosYahoo.model_validate(info)
    return modelo.model_dump(exclude_none=True)
