"""
dados.py - Entrada do usuário, download dos dados e checagem de qualidade.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, time

import numpy as np
import pandas as pd

import cache_db
import config as cfg
import validacao

PADRAO_DEFASAGEM = re.compile(r"^-(\d{1,3})([hd])$")
PADRAO_NUM = re.compile(r"^(capital|risco)=(\d{1,9}(?:[.,]\d{1,2})?)$")


@dataclass
class Pedido:
    """Tudo o que o usuário pediu numa análise."""

    ticker: str
    intervalo: str = cfg.INTERVALO_PADRAO
    minutos_atras: "int | None" = None  # None = usar o padrão do intervalo
    rapido: bool = False  # True = não usa internet além dos preços
    capital: float = cfg.CAPITAL_PADRAO
    risco_pct: float = cfg.RISCO_PADRAO_PCT
    nome: "str | None" = None  # nome legível do ativo (ex.: Bitcoin)
    momento: object = None  # Timestamp: "analisar como estava neste instante"
    barras_fixas: "int | None" = None  # preenchido por resolver_momento()

    @property
    def minutos_efetivos(self):
        if self.minutos_atras is not None:
            return self.minutos_atras
        return 0 if self.intervalo == "1d" else cfg.DEFASAGEM_PADRAO_MIN

    @property
    def barras_atras(self):
        if self.barras_fixas is not None:
            return self.barras_fixas
        if self.momento is not None:
            return 0
        return self.minutos_efetivos // cfg.MIN_POR_BARRA[self.intervalo]


def interpretar_entrada(entrada):
    """
    'NQ 1h -2h rapido capital=5000 risco=1' -> Pedido. Retorna None se inválido.
    Pode vir em qualquer ordem depois do nome do ativo.
    """
    partes = entrada.strip().split()
    if not partes or len(partes) > 7:
        return None

    ped = Pedido(ticker="")
    viu_intervalo = False
    for token in partes[1:]:
        t = token.lower()
        if t in cfg.INTERVALOS and not viu_intervalo:
            ped.intervalo, viu_intervalo = t, True
            continue
        if t in ("rapido", "rápido"):
            ped.rapido = True
            continue
        m = PADRAO_DEFASAGEM.match(t)
        if m and ped.minutos_atras is None:
            qtd, unidade = int(m.group(1)), m.group(2)
            ped.minutos_atras = qtd * (60 if unidade == "h" else 1440)
            continue
        m = PADRAO_NUM.match(t)
        if m:
            valor = float(m.group(2).replace(",", "."))
            if m.group(1) == "capital":
                ped.capital = valor
            else:
                if not 0 < valor <= 10:
                    return None
                ped.risco_pct = valor
            continue
        return None

    texto = partes[0].upper()
    if texto in cfg.ATALHOS:
        ped.ticker = cfg.ATALHOS[texto]
    elif cfg.PADRAO_B3.match(texto):
        ped.ticker = texto + ".SA"
    elif cfg.PADRAO_TICKER.match(texto):
        ped.ticker = texto
    else:
        return None
    if ped.capital <= 0:
        return None
    return ped


# ----------------------------------------------------------------------
# Dados de teste (sem internet)
# ----------------------------------------------------------------------
def _fim_teste(intervalo):
    if intervalo == "1d":
        return pd.Timestamp("2026-10-07")
    return pd.Timestamp("2026-10-08 16:20", tz="UTC")


def gerar_dados_teste(intervalo, n=2500):
    """Dados sintéticos com regimes de tendência, para testar sem internet."""
    rng = np.random.default_rng(7 + list(cfg.INTERVALOS).index(intervalo))
    drift = np.zeros(n)
    i = 0
    while i < n:
        dur = int(rng.integers(40, 120))
        drift[i : i + dur] = rng.choice([0.0012, -0.0012, 0.0])
        i += dur
    retornos = drift + rng.normal(0, 0.012, n)
    close = 100 * np.exp(np.cumsum(retornos))
    abre = np.r_[close[0], close[:-1]]
    ruido = np.abs(rng.normal(0, 0.005, n))
    freq = {"1d": "B", "1h": "h", "15m": "15min", "5m": "5min"}[intervalo]
    return pd.DataFrame(
        {
            "Open": abre,
            "High": np.maximum(abre, close) * (1 + ruido),
            "Low": np.minimum(abre, close) * (1 - ruido),
            "Close": close,
            "Volume": rng.integers(1_000, 5_000, n).astype(float),
        },
        index=pd.date_range(end=_fim_teste(intervalo), periods=n, freq=freq),
    )


def ajustar_fuso(df):
    """Mostra os horários no fuso de Brasília (o Yahoo entrega no fuso do mercado)."""
    try:
        if getattr(df.index, "tz", None) is not None:
            df.index = df.index.tz_convert("America/Sao_Paulo")
    except Exception:
        pass
    return df


def sanear(df):
    """Limpa dados ruins ANTES de qualquer cálculo. Retorna (df_limpo, avisos).
    Reordena por data, tira datas repetidas e descarta barras com preço vazio, zero, negativo, infinito
    ou com máxima menor que a mínima. Dado normal passa intacto (avisos vazios)."""
    avisos = []
    if df is None or len(df) == 0:
        return df, avisos
    attrs = dict(getattr(df, "attrs", {}))
    df = df.copy()
    cols = [c for c in ("Open", "High", "Low", "Close") if c in df.columns]
    if not cols:
        return df, avisos
    for c in cols + (["Volume"] if "Volume" in df.columns else []):
        df[c] = pd.to_numeric(df[c], errors="coerce").replace(
            [float("inf"), float("-inf")], float("nan")
        )
    if not df.index.is_monotonic_increasing:
        df = df.sort_index()
        avisos.append("Datas fora de ordem nos dados: foram reordenadas.")
    dup = int(df.index.duplicated().sum())
    if dup:
        df = df[~df.index.duplicated(keep="last")]
        avisos.append(f"{dup} barra(s) com data repetida: ficou a última de cada data.")
    ruim = df[cols].isna().any(axis=1) | (df[cols] <= 0).any(axis=1)
    if {"High", "Low"} <= set(cols):
        ruim = ruim | (df["High"] < df["Low"])
    n_ruim = int(ruim.sum())
    if n_ruim:
        df = df[~ruim]
        avisos.append(
            f"{n_ruim} barra(s) com preço vazio, zero, negativo ou inconsistente foram descartadas."
        )
    if {"Open", "High", "Low", "Close"} <= set(cols) and len(df):
        # tick errado: pavio com mais de 2x o preço do corpo da barra (pavios reais, mesmo de cripto, não chegam perto disso)
        topo, fundo = (
            df[["Open", "Close"]].max(axis=1),
            df[["Open", "Close"]].min(axis=1),
        )
        alto_ruim, baixo_ruim = df["High"] > 2 * topo, df["Low"] < fundo / 2
        n_pico = int((alto_ruim | baixo_ruim).sum())
        if n_pico:
            df["High"] = df["High"].where(
                ~alto_ruim, topo
            )  # sem pavio: não sabemos o valor verdadeiro
            df["Low"] = df["Low"].where(~baixo_ruim, fundo)
            avisos.append(
                f"{n_pico} barra(s) com pavio absurdo (mais de 2x o preço): o pavio foi removido. Confira o ativo."
            )
    if "Volume" in df.columns:
        df["Volume"] = df["Volume"].fillna(0.0).clip(lower=0.0)
    df.attrs.update(attrs)
    return df, avisos


# ----------------------------------------------------------------------
# Download
# ----------------------------------------------------------------------
def baixar_dados(ticker, intervalo, silencioso=False, usar_cache=True):
    """Baixa OHLCV usando cache local SQLite (quando válido) ou a fonte online mais rápida.

    Se a rede falhar e houver histórico salvo no SQLite, usa o cache como reserva.
    Retorna DataFrame (com df.attrs['fonte']) ou None.
    """
    if ticker == "TESTE":
        df = ajustar_fuso(gerar_dados_teste(intervalo))
        df.attrs["fonte"] = "Dados de teste"
        return df

    cache_ativo = usar_cache and getattr(cfg, "CACHE_ATIVO", True)
    ttl = getattr(cfg, "CACHE_TTL_SEG", {}).get(intervalo, 300)

    if cache_ativo:
        df_cache = cache_db.carregar_ohlcv(ticker, intervalo, ttl_seg=ttl)
        if df_cache is not None and len(df_cache):
            return df_cache

    try:
        import fontes

        df, fonte = fontes.baixar_preferida(ticker, intervalo)
    except Exception:
        df, fonte = None, None
    if df is not None:
        df = ajustar_fuso(df)
        df, limpeza = sanear(df)
        df.attrs["fonte"] = fonte
        df.attrs["saneamento"] = limpeza
        if len(df):
            if cache_ativo:
                cache_db.salvar_ohlcv(ticker, intervalo, df)
            return df
        return None

    df = _baixar_yahoo(ticker, intervalo, silencioso)
    if df is not None:
        df, limpeza = sanear(df)
        df.attrs["fonte"] = "Yahoo Finance (pode ter atraso)"
        df.attrs["saneamento"] = limpeza
        if len(df):
            if cache_ativo:
                cache_db.salvar_ohlcv(ticker, intervalo, df)
            return df
        return None

    # Reserva offline: se todas as fontes online falharem, tenta usar o histórico já salvo no SQLite
    if cache_ativo:
        return cache_db.carregar_ohlcv(
            ticker, intervalo, ttl_seg=ttl, permitir_expirado=True
        )
    return None


def _baixar_yahoo(ticker, intervalo, silencioso=False):
    """Baixa dados OHLCV do Yahoo Finance e valida a estrutura antes de liberar para cálculo."""
    try:
        import yfinance as yf

        df = yf.download(
            ticker,
            period=cfg.INTERVALOS[intervalo][0],
            interval=intervalo,
            auto_adjust=True,
            progress=False,
        )
    except Exception as erro:
        if not silencioso:
            print(f"Erro ao baixar dados: {erro}")
        return None

    # Validação com Pydantic/pandas para evitar travamento por retornos vazios ou malformados
    df_validado, avisos_val = validacao.validar_ohlcv_df(
        df, minimo_barras=cfg.MIN_BARRAS
    )
    if df_validado is None:
        if not silencioso and avisos_val:
            print(f"Dados inválidos do Yahoo Finance para {ticker}: {avisos_val[-1]}")
        return None
    df_validado = ajustar_fuso(df_validado)
    if avisos_val:
        df_validado.attrs["saneamento"] = avisos_val
    return df_validado


def baixar_fechamentos(simbolos, periodo="1y"):
    """Fechamentos diários de vários símbolos de uma vez (colunas = símbolos)."""
    simbolos = list(simbolos)
    if "TESTE" in simbolos or any(s.startswith("TESTE") for s in simbolos):
        rng = np.random.default_rng(99)
        idx = pd.bdate_range(end="2026-10-07", periods=260)
        return pd.DataFrame(
            {
                s: 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx))))
                for s in simbolos
            },
            index=idx,
        )
    try:
        import yfinance as yf

        df = yf.download(
            simbolos,
            period=periodo,
            interval="1d",
            auto_adjust=True,
            progress=False,
        )
    except Exception:
        return None
    return validacao.validar_fechamentos_df(df, simbolos)


# ----------------------------------------------------------------------
# Qualidade dos dados
# ----------------------------------------------------------------------
def qualidade_dados(df, intervalo, ticker):
    """Lista de avisos sobre os dados. Lista vazia = nada de errado."""
    if ticker == "TESTE":
        return ["Modo TESTE: dados sintéticos, não são de mercado real."]
    avisos = list(
        getattr(df, "attrs", {}).get("saneamento", [])
    )  # o que a limpeza automática corrigiu
    barra_min = cfg.MIN_POR_BARRA[intervalo]
    cripto = ticker.endswith("-USD")

    dup = int(df.index.duplicated().sum())
    if dup:
        avisos.append(f"{dup} barra(s) duplicada(s) nos dados.")
    if not df.index.is_monotonic_increasing:
        avisos.append("Datas fora de ordem nos dados.")

    # defasagem
    try:
        agora = (
            pd.Timestamp.now(tz=df.index.tz)
            if df.index.tz is not None
            else pd.Timestamp.now()
        )
        atraso = (agora - df.index[-1]).total_seconds() / 60
        if intervalo == "1d":
            if atraso > 4 * 1440:
                avisos.append(
                    f"Último dado tem {atraso / 1440:.0f} dias: pode estar desatualizado."
                )
        elif atraso > 3 * barra_min:
            horas = atraso / 60
            if cripto:
                avisos.append(
                    f"Cripto opera 24h, mas o último dado tem {horas:.1f} h de atraso."
                )
            else:
                avisos.append(
                    f"Último dado tem {horas:.1f} h: normal se o mercado estiver fechado; "
                    "se estiver aberto, os dados estão defasados."
                )
    except Exception:
        pass

    # buracos (só faz sentido apontar em cripto, que não fecha)
    if cripto and intervalo != "1d":
        passos = df.index.to_series().diff().tail(500).dt.total_seconds() / 60
        buracos = int((passos > 5 * barra_min).sum())
        if buracos:
            avisos.append(f"{buracos} buraco(s) de dados nas últimas 500 barras.")

    # volume zerado
    if len(df) >= 50:
        zero = float((df["Volume"].tail(250) == 0).mean())
        if zero > 0.2:
            avisos.append(
                f"Volume zerado em {zero * 100:.0f}% das barras recentes: "
                "VWAP, OBV e MFI não são confiáveis para este ativo."
            )

    # saltos extremos (troca de contrato em futuros ou evento raro)
    ret = df["Close"].pct_change()
    sigma = ret.std()
    if sigma and not np.isnan(sigma):
        saltos = ret.tail(500)[ret.tail(500).abs() > 6 * sigma]
        if len(saltos):
            datas = ", ".join(f"{i:%d/%m/%Y}" for i in saltos.index[-3:])
            extra = (
                " Em futuros contínuos (=F), isso costuma ser a troca de contrato."
                if ticker.endswith("=F")
                else ""
            )
            avisos.append(
                f"{len(saltos)} salto(s) extremo(s) de preço (último(s): {datas}).{extra}"
            )
    return avisos


# ----------------------------------------------------------------------
# Perguntas guiadas: dia/mês, horário e o momento a analisar
# ----------------------------------------------------------------------
PADRAO_DATA = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{4}|\d{2}))?$")
PADRAO_HORA = re.compile(r"^(\d{1,2})(?:[:hH](\d{2})?)?$")
FUSO = "America/Sao_Paulo"


def interpretar_dia_mes(txt, agora):
    """
    '08/10' ou '08/10/2025' -> (data, aviso). Vazio = hoje.
    Sem ano, usa o ano atual (ou o anterior, se a data ainda não chegou).
    Retorna (None, mensagem_de_erro) se for inválido.
    """
    txt = txt.strip()
    if not txt:
        return agora.date(), None
    m = PADRAO_DATA.match(txt)
    if not m:
        return None, "Formato inválido. Use dia/mês, por exemplo 08/10 (ou 08/10/2025)."
    dia, mes, ano = int(m.group(1)), int(m.group(2)), m.group(3)
    aviso = None
    try:
        if ano:
            ano = int(ano)
            ano += 2000 if ano < 100 else 0
            data = date(ano, mes, dia)
        else:
            data = date(agora.year, mes, dia)
            if data > agora.date():
                data = date(agora.year - 1, mes, dia)
                aviso = f"Essa data ainda não chegou neste ano. Usando {data:%d/%m/%Y}."
    except ValueError:
        return None, "Essa data não existe. Confira o dia e o mês."
    if data > agora.date():
        return None, "Essa data está no futuro."
    return data, aviso


def interpretar_horario(txt):
    """'14:30', '14h30', '14h' ou '14' -> (time, None). Vazio -> (None, None). Inválido -> (None, mensagem)."""
    txt = txt.strip()
    if not txt:
        return None, None
    m = PADRAO_HORA.match(txt)
    if not m:
        return None, "Formato inválido. Use hora:minuto, por exemplo 14:30."
    hh, mm = int(m.group(1)), int(m.group(2) or 0)
    if hh > 23 or mm > 59:
        return None, "Horário inexistente. Use de 00:00 a 23:59."
    return time(hh, mm), None


def montar_momento(data, hora, agora):
    """
    Junta dia e horário num instante (fuso de Brasília). Retorna (Timestamp ou None, aviso).
    None significa 'agora' (usar o último dado disponível).
    """
    if hora is None:
        if data == agora.date():
            return None, None
        hora = time(23, 59)
    momento = pd.Timestamp(datetime.combine(data, hora)).tz_localize(FUSO)
    if momento >= agora:
        return None, "Esse horário ainda não chegou hoje. Usando o momento atual."
    return momento, None


def barras_ate_momento(df, intervalo, momento):
    """
    Quantas barras do FIM dos dados precisam ser descartadas para sobrar só o que já
    estava fechado em 'momento'. É o que garante que nada do futuro entra na análise.
    """
    if intervalo == "1d":
        alvo = momento.tz_localize(None) if momento.tzinfo is not None else momento
        alvo = alvo.normalize()
        idx = df.index.tz_localize(None) if df.index.tz is not None else df.index
        fechadas = idx.normalize() <= alvo
    else:
        dur = pd.Timedelta(minutes=cfg.MIN_POR_BARRA[intervalo])
        m = momento
        if df.index.tz is None and m.tzinfo is not None:
            m = m.tz_localize(None)
        elif df.index.tz is not None and m.tzinfo is None:
            m = m.tz_localize(df.index.tz)
        fechadas = (df.index + dur) <= m
    return len(df) - int(np.asarray(fechadas).sum())


def resolver_momento(pedido, df):
    """Converte pedido.momento em barras a descartar. Retorna mensagem de erro, ou None se deu certo."""
    if pedido.momento is None:
        return None
    descartar = barras_ate_momento(df, pedido.intervalo, pedido.momento)
    if len(df) - descartar < cfg.MIN_BARRAS:
        inicio = df.index[min(cfg.MIN_BARRAS, len(df) - 1)]
        formato = "%d/%m/%Y" if pedido.intervalo == "1d" else "%d/%m/%Y %H:%M"
        return (
            f"Não há dados suficientes antes desse momento para barras de "
            f"{cfg.INTERVALOS[pedido.intervalo][1]}. O histórico disponível só permite analisar a partir de "
            f"{inicio:{formato}}."
            + (
                ""
                if pedido.intervalo == "1d"
                else " Para datas mais antigas, use o intervalo 1d."
            )
        )
    pedido.barras_fixas = descartar
    return None
