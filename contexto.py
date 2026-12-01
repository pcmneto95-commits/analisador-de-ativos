"""
contexto.py - Contexto fora do gráfico: calendário, correlações e sentimento.
Precisa de internet (exceto o calendário, que lê o arquivo eventos.json).
Só acessa os endereços fixos listados em config.HOSTS_PERMITIDOS.
"""

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

import config as cfg
import dados


# ----------------------------------------------------------------------
# Rede (restrita a hosts conhecidos)
# ----------------------------------------------------------------------
def http_json(url):
    partes = urllib.parse.urlparse(url)
    if partes.scheme != "https" or partes.hostname not in cfg.HOSTS_PERMITIDOS:
        raise ValueError("endereço não permitido")
    req = urllib.request.Request(url, headers={"User-Agent": "analisador/1.0"})
    with urllib.request.urlopen(req, timeout=cfg.TIMEOUT_REDE) as resp:  # nosec - host validado acima
        return json.loads(resp.read().decode("utf-8"))


# ----------------------------------------------------------------------
# Calendário de eventos
# ----------------------------------------------------------------------
def _tipo_ativo(ticker):
    if ticker.endswith("-USD"):
        return "cripto"
    if ticker.endswith("=F"):
        return "futuro"
    if ticker.startswith("^") or ticker.endswith("=X"):
        return "indice"
    return "acao"


def carregar_eventos():
    caminho = Path(__file__).with_name(cfg.ARQUIVO_EVENTOS)
    try:
        bruto = json.loads(caminho.read_text(encoding="utf-8"))
        eventos = []
        for e in bruto.get("eventos", []):
            h, m = (int(x) for x in e.get("hora_et", "08:30").split(":"))
            ts = (
                pd.Timestamp(e["data"])
                .replace(hour=h, minute=m)
                .tz_localize("America/New_York")
            )
            eventos.append(
                (
                    ts.tz_convert("America/Sao_Paulo"),
                    e["nome"],
                    e.get("impacto", "medio"),
                )
            )
        return sorted(eventos)
    except Exception:
        return None


def calendario(ticker, rapido=False, agora=None):
    """Retorna (linhas, evento_alto_impacto_em_24h). 'agora' permite olhar a partir de uma data passada."""
    historico = agora is not None
    if agora is None:
        agora = pd.Timestamp.now(tz="America/Sao_Paulo")
    linhas, alerta24 = [], False
    eventos = carregar_eventos()
    if eventos is None:
        linhas.append(
            "Arquivo eventos.json não encontrado ou inválido: calendário indisponível."
        )
        eventos = []

    proximos = [
        e
        for e in eventos
        if agora - pd.Timedelta(hours=12) <= e[0] <= agora + pd.Timedelta(days=10)
    ]
    if proximos:
        linhas.append("Eventos econômicos nos próximos 10 dias (horário de Brasília):")
        for ts, nome, imp in proximos:
            falta = ts - agora
            horas = falta.total_seconds() / 3600
            if horas < 0:
                quando = f"já saiu há {-horas:.0f} h"
            elif horas < 24:
                quando = f"em {horas:.0f} h"
            else:
                quando = f"em {horas / 24:.1f} dias"
            destaque = ""
            if 0 <= horas <= 24 and imp == "alto":
                destaque = "  <- ATENÇÃO: alto impacto nas próximas 24h"
                alerta24 = True
            linhas.append(f"  {ts:%d/%m %H:%M}  {nome} [{imp}] ({quando}){destaque}")
        linhas.append(
            "  Em dias de dado de alto impacto, o preço pode dar saltos e o spread aumenta."
        )
    elif eventos:
        linhas.append(
            "Nenhum evento do arquivo eventos.json na janela de 10 dias"
            + (
                " a partir dessa data (o arquivo cobre só as datas cadastradas)."
                if historico
                else "."
            )
        )

    # balanços (só ações)
    if (
        not rapido
        and not historico
        and _tipo_ativo(ticker) == "acao"
        and ticker != "TESTE"
    ):
        try:
            import yfinance as yf

            cal = yf.Ticker(ticker).calendar
            datas = cal.get("Earnings Date") if isinstance(cal, dict) else None
            if datas:
                prox = [pd.Timestamp(x) for x in datas]
                futuras = [x for x in prox if x.date() >= agora.date()]
                if futuras:
                    dias = (futuras[0].date() - agora.date()).days
                    linhas.append(
                        f"Próximo balanço da empresa: {futuras[0]:%d/%m/%Y} (em {dias} dia(s))."
                    )
                    if dias <= 2:
                        linhas.append(
                            "  Atenção: balanço muito próximo, risco de gap de preço."
                        )
                        alerta24 = alerta24 or dias <= 1
        except Exception:
            pass
    linhas.append(
        "Obs.: o calendário cobre eventos dos EUA; para Copom, IPCA e outros, edite o eventos.json."
    )
    return linhas, alerta24


# ----------------------------------------------------------------------
# Correlações e ambiente de risco
# ----------------------------------------------------------------------
def _var(serie, n):
    if len(serie.dropna()) <= n:
        return np.nan
    s = serie.dropna()
    return (s.iloc[-1] / s.iloc[-1 - n] - 1) * 100


def correlacoes(ticker, d, intervalo, ate=None):
    """'ate' (Timestamp) limita tudo aos dados até aquela data, para análises do passado."""
    refs = {k: v for k, v in cfg.CORRELACOES.items() if v != ticker}
    simbolos = [ticker] + list(refs.values())
    if ticker == "TESTE":
        simbolos = ["TESTE"] + list(refs.values())
    periodo = "1y"
    if ate is not None:
        dias = (pd.Timestamp.now(tz="America/Sao_Paulo") - ate).days
        periodo = "1y" if dias < 250 else "5y" if dias < 1700 else "max"
    fech = dados.baixar_fechamentos(simbolos, periodo)
    if fech is not None and ate is not None:
        fech = fech[fech.index <= pd.Timestamp(ate).tz_localize(None).normalize()]
    if fech is None or ticker not in fech.columns or len(fech) < 30:
        return ["Não consegui dados de correlação suficientes para esse período."]

    ret = fech.pct_change().dropna(how="all")
    janela = ret.tail(cfg.JANELA_CORRELACAO)
    linhas = [
        (
            f"Correlação diária dos últimos {cfg.JANELA_CORRELACAO} dias com {ticker} "
            "(1 = move junto, -1 = move ao contrário, 0 = independente):"
        )
    ]
    linhas.append(f"  {'Referência':<20}{'Correl.':>8}{'Var. 5d':>9}{'Var. 20d':>10}")
    for nome, simbolo in refs.items():
        if simbolo not in fech.columns:
            continue
        par = janela[[ticker, simbolo]].dropna()
        corr = par[ticker].corr(par[simbolo]) if len(par) > 20 else np.nan
        c_txt = "n/d" if pd.isna(corr) else f"{corr:+.2f}"
        v5, v20 = _var(fech[simbolo], 5), _var(fech[simbolo], 20)
        linhas.append(
            f"  {nome:<20}{c_txt:>8}"
            f"{('n/d' if pd.isna(v5) else f'{v5:+.1f}%'):>9}"
            f"{('n/d' if pd.isna(v20) else f'{v20:+.1f}%'):>10}"
        )

    # ambiente de risco
    ambiente = []
    vix = fech.get("^VIX")
    if vix is not None and vix.dropna().size > 5:
        nivel = float(vix.dropna().iloc[-1])
        zona = "calmo" if nivel < 15 else "normal" if nivel < 25 else "estresse alto"
        ambiente.append(f"VIX em {nivel:.1f} ({zona})")
    dxy = fech.get("DX-Y.NYB")
    if dxy is not None and dxy.dropna().size > 6:
        v = _var(dxy, 5)
        ambiente.append(
            f"dólar (DXY) {v:+.1f}% em 5 dias ({'forte' if v > 0.5 else 'fraco' if v < -0.5 else 'estável'})"
        )
    tnx = fech.get("^TNX")
    if tnx is not None and tnx.dropna().size > 6:
        v = _var(tnx, 5)
        ambiente.append(
            f"juros de 10 anos {v:+.1f}% em 5 dias ({'subindo' if v > 2 else 'caindo' if v < -2 else 'estáveis'})"
        )
    if ambiente:
        linhas.append("Ambiente de risco: " + "; ".join(ambiente) + ".")
        linhas.append(
            "  VIX alto e dólar forte costumam pressionar ações e cripto; juros subindo pesam em tecnologia."
        )
    linhas.append(
        "  Correlação muda com o tempo e não indica causa: use como contexto, não como sinal."
    )
    return linhas


# ----------------------------------------------------------------------
# Sentimento
# ----------------------------------------------------------------------
POSITIVAS = {
    "surge",
    "surges",
    "rally",
    "rallies",
    "gain",
    "gains",
    "beat",
    "beats",
    "record",
    "upgrade",
    "upgrades",
    "bullish",
    "soar",
    "soars",
    "jump",
    "jumps",
    "rise",
    "rises",
    "growth",
    "strong",
    "profit",
    "outperform",
    "approval",
    "approved",
    "adoption",
    "breakout",
    "higher",
    "boost",
}
NEGATIVAS = {
    "plunge",
    "plunges",
    "drop",
    "drops",
    "fall",
    "falls",
    "miss",
    "misses",
    "downgrade",
    "downgrades",
    "bearish",
    "crash",
    "crashes",
    "slump",
    "loss",
    "losses",
    "lawsuit",
    "probe",
    "hack",
    "hacked",
    "ban",
    "bans",
    "fraud",
    "recession",
    "weak",
    "cut",
    "cuts",
    "selloff",
    "fear",
    "fears",
    "warning",
    "lower",
    "decline",
    "declines",
}


def _titulos_noticias(ticker, limite=8):
    """Busca e valida os títulos de notícias recentes no Yahoo Finance via Pydantic."""
    import yfinance as yf

    import validacao

    itens = yf.Ticker(ticker).news or []
    return validacao.extrair_titulos_noticias(itens, limite=limite)


def _pontuar(titulo):
    palavras = set(re.findall(r"[a-z\-]+", titulo.lower()))
    return len(palavras & POSITIVAS) - len(palavras & NEGATIVAS)


def sentimento(ticker, rapido=False, info=None):
    """Linhas de texto. 'info' (dict opcional) recebe os números: fng_hoje, fng_ontem, funding_pct, oi_var, tom."""
    linhas = []
    info = info if info is not None else {}
    if ticker == "TESTE":
        return ["Modo TESTE: sentimento não consultado (sem internet)."]
    if rapido:
        return ["Modo rápido: sentimento não consultado."]

    tipo = _tipo_ativo(ticker)
    m = re.match(r"^([A-Z0-9]{2,10})-USD$", ticker)
    if tipo == "cripto" and m:
        base = m.group(1)
        try:
            fg = http_json("https://api.alternative.me/fng/?limit=2")["data"]
            hoje, ontem = int(fg[0]["value"]), int(fg[1]["value"])
            info["fng_hoje"], info["fng_ontem"] = hoje, ontem
            linhas.append(
                f"Índice de Medo e Ganância (cripto): {hoje}/100 - {fg[0]['value_classification']} "
                f"(ontem: {ontem})"
            )
            linhas.append(
                "  Medo extremo costuma coincidir com fundos; ganância extrema, com topos. Não é sinal exato."
            )
        except Exception:
            linhas.append("Índice de Medo e Ganância indisponível agora.")
        try:
            par = base + "USDT"
            prem = http_json(
                f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={par}"
            )
            taxa = float(prem["lastFundingRate"]) * 100
            info["funding_pct"] = taxa
            if taxa > 0.03:
                leit = "alta: muita gente comprada com alavancagem (risco de liquidação em cascata)"
            elif taxa < -0.01:
                leit = "negativa: vendedores pagando para ficar vendidos (risco de repique forçado)"
            else:
                leit = "neutra"
            linhas.append(
                f"Funding rate (Binance, futuros perpétuos): {taxa:+.4f}% a cada 8h -> {leit}"
            )
            try:
                hist = http_json(
                    f"https://fapi.binance.com/futures/data/openInterestHist?symbol={par}&period=1h&limit=24"
                )
                oi0, oi1 = (
                    float(hist[0]["sumOpenInterest"]),
                    float(hist[-1]["sumOpenInterest"]),
                )
                var = (oi1 / oi0 - 1) * 100
                info["oi_var"] = var
                linhas.append(
                    f"Open interest (posições abertas): {var:+.1f}% em 24h "
                    "(sobe com preço subindo = força real; sobe com preço caindo = vendas novas)."
                )
            except Exception:
                oi = http_json(
                    f"https://fapi.binance.com/fapi/v1/openInterest?symbol={par}"
                )
                linhas.append(
                    f"Open interest atual: {float(oi['openInterest']):,.0f} {base}"
                )
        except Exception:
            linhas.append(
                "Funding rate e open interest indisponíveis (a Binance pode estar bloqueada na sua rede)."
            )

    # manchetes
    try:
        titulos = _titulos_noticias(ticker)
        if titulos:
            pontos = [_pontuar(t) for t in titulos]
            soma = sum(pontos)
            info["tom"] = soma
            geral = (
                "levemente positivo"
                if soma > 0
                else "levemente negativo"
                if soma < 0
                else "neutro"
            )
            linhas.append(
                f"Manchetes recentes ({len(titulos)}): tom {geral} (leitura automática simples, só em inglês)"
            )
            for t, p in list(zip(titulos, pontos))[:5]:
                linhas.append(
                    f"  {'[+]' if p > 0 else '[-]' if p < 0 else '[=]'} {t[:90]}"
                )
            linhas.append(
                "  A contagem de palavras é grosseira: leia as manchetes de verdade antes de decidir."
            )
    except Exception:
        pass
    if not linhas:
        linhas.append("Sentimento indisponível para este ativo.")
    return linhas
