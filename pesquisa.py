"""
pesquisa.py - PESQUISA: notícias, eventos e o que pode mover o mercado para cima ou para baixo.

Junta num resumo "o que está acontecendo com este ativo", ao lado da leitura técnica:
  1) Notícias recentes do ativo (Google Notícias em português e inglês + feeds de cripto) com leitura
     automática de tom (positivo/negativo) e de TEMAS (juros, regulação, ETF, hack, balanço...).
  2) Cenários: para cada tema/evento encontrado, o que costuma empurrar o preço para ALTA e para BAIXA.
  3) Próximos eventos do calendário (eventos.json) com o que observar em cada um.
  4) Fundamentos: cripto (CoinGecko: valor de mercado, ranking, distância da máxima histórica);
     ações (Yahoo: múltiplos, margens, preço-alvo de analistas).
  5) Ambiente macro: VIX, dólar, juros de 10 anos e S&P 500 nos últimos 5 dias (apetite a risco).

HONESTIDADE: os backtests mostraram que nem o placar técnico vence o acaso, e NÃO existe histórico de
notícias para medir se esta pesquisa melhora o acerto. Por isso ela é CONTEXTO: não altera o parecer
(a menos que você ligue PESQUISA_NO_PARECER em config.py) e não vira "probabilidade".
A leitura de tom é por palavras-chave (aproximada, ignora ironia e negações): leia as manchetes de verdade.
Só acessa os endereços de config.HOSTS_PESQUISA e só em tempo real (não em data passada).
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime

import pandas as pd

import config as cfg

MAX_BYTES = 1_500_000
MAX_NOTICIAS = 14
IDADE_MAX_DIAS = 7
_cache = {}


# ----------------------------------------------------------------------
# Rede segura (só hosts permitidos, sem seguir redirecionamentos, tamanho limitado)
# ----------------------------------------------------------------------
class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _baixar(url):
    partes = urllib.parse.urlparse(url)
    if partes.scheme != "https" or partes.hostname not in cfg.HOSTS_PESQUISA:
        raise ValueError("endereço não permitido")
    req = urllib.request.Request(url, headers={"User-Agent": "analisador/1.0"})
    abridor = urllib.request.build_opener(_SemRedirecionar)
    with abridor.open(req, timeout=cfg.TIMEOUT_REDE) as resp:  # nosec - host validado acima
        corpo = resp.read(MAX_BYTES + 1)
    if len(corpo) > MAX_BYTES:
        raise ValueError("resposta grande demais")
    return corpo


def _json(url):
    return json.loads(_baixar(url).decode("utf-8"))


def _rss(url, fonte_padrao=""):
    """Lê um feed RSS. Retorna lista de dicts {titulo, fonte, data, link}. Feeds com DOCTYPE/ENTITY são recusados."""
    bruto = _baixar(url)
    if b"<!DOCTYPE" in bruto.upper() or b"<!ENTITY" in bruto.upper():
        raise ValueError("feed recusado")
    raiz = ET.fromstring(bruto)
    itens = []
    for it in raiz.iter("item"):
        titulo = (it.findtext("title") or "").strip()
        if not titulo:
            continue
        fonte = fonte_padrao
        src = it.find("source")
        if src is not None and (src.text or "").strip():
            fonte = src.text.strip()
        elif " - " in titulo and fonte_padrao == "":
            titulo, _, fonte = titulo.rpartition(" - ")
        if fonte and titulo.endswith(" - " + fonte):
            titulo = titulo[: -len(fonte) - 3]
        try:
            data = pd.Timestamp(parsedate_to_datetime(it.findtext("pubDate") or ""))
            data = data.tz_convert("UTC") if data.tzinfo else data.tz_localize("UTC")
        except Exception:
            data = None
        link = (it.findtext("link") or "").strip()
        if not link.startswith("https://"):
            link = ""
        itens.append(
            {"titulo": titulo[:200], "fonte": fonte[:60], "data": data, "link": link}
        )
    return itens


# ----------------------------------------------------------------------
# Leitura de tom e de temas
# ----------------------------------------------------------------------
POSITIVAS = {
    "surge": 1,
    "surges": 1,
    "soar": 1,
    "soars": 1,
    "rally": 1,
    "rallies": 1,
    "jump": 1,
    "jumps": 1,
    "gain": 1,
    "gains": 1,
    "rebound": 1,
    "rebounds": 1,
    "recover": 1,
    "recovers": 1,
    "breakout": 1,
    "bullish": 1,
    "record high": 2,
    "all-time high": 2,
    "approval": 1,
    "approved": 1,
    "approves": 1,
    "inflow": 1,
    "inflows": 1,
    "adoption": 1,
    "partnership": 1,
    "upgrade": 1,
    "beats": 1,
    "rate cut": 1,
    "rate cuts": 1,
    "sobe": 1,
    "sobem": 1,
    "dispara": 1,
    "disparam": 1,
    "alta": 1,
    "valoriza": 1,
    "valorização": 1,
    "recorde": 1,
    "aprova": 1,
    "aprovação": 1,
    "parceria": 1,
    "otimismo": 1,
    "recupera": 1,
    "corte de juros": 1,
    "entrada de recursos": 1,
    "máxima histórica": 2,
}
NEGATIVAS = {
    "plunge": 1,
    "plunges": 1,
    "crash": 2,
    "crashes": 2,
    "slump": 1,
    "tumble": 1,
    "tumbles": 1,
    "drop": 1,
    "drops": 1,
    "fall": 1,
    "falls": 1,
    "sell-off": 1,
    "selloff": 1,
    "bearish": 1,
    "hack": 2,
    "hacked": 2,
    "exploit": 2,
    "stolen": 2,
    "breach": 2,
    "lawsuit": 1,
    "sues": 1,
    "sued": 1,
    "investigation": 1,
    "probe": 1,
    "ban": 1,
    "bans": 1,
    "crackdown": 1,
    "delist": 1,
    "delisting": 1,
    "outflow": 1,
    "outflows": 1,
    "liquidations": 1,
    "bankruptcy": 2,
    "insolvency": 2,
    "fraud": 2,
    "scam": 2,
    "rate hike": 1,
    "hawkish": 1,
    "recession": 1,
    "downgrade": 1,
    "misses": 1,
    "warning": 1,
    "cai": 1,
    "caem": 1,
    "despenca": 2,
    "desaba": 2,
    "queda": 1,
    "hacker": 2,
    "ataque": 1,
    "processo": 1,
    "investigação": 1,
    "proíbe": 1,
    "proibição": 1,
    "fraude": 2,
    "golpe": 2,
    "falência": 2,
    "recessão": 1,
    "saída de recursos": 1,
    "liquidações": 1,
    "alta de juros": 1,
}
# tema: (regex, rótulo, "o que costuma significar", "empurra para ALTA se...", "empurra para BAIXA se...")
TEMAS = [
    (
        "juros",
        r"\b(fed|fomc|powell|juros|rate cut|rate hike|interest rate|selic|copom|treasury yield)\b",
        "Juros e política monetária",
        "o BC corta juros ou sinaliza cortes (dinheiro mais barato favorece ativos de risco)",
        "o BC sobe juros ou adia cortes (dinheiro mais caro pressiona ativos de risco)",
    ),
    (
        "inflacao",
        r"\b(cpi|ppi|inflation|inflação|ipca|payroll|jobs report|desemprego|unemployment)\b",
        "Inflação e emprego",
        "o dado vem abaixo do esperado (menos pressão para juros altos)",
        "o dado vem acima do esperado (aumenta a chance de juros altos por mais tempo)",
    ),
    (
        "regulacao",
        r"\b(sec|cftc|regulat\w*|regulação|congress\w*|senate|senado|bill|lei|lawmakers|legislation)\b",
        "Regulação e política",
        "sai uma regra clara e favorável, ou um pedido é aprovado",
        "vem restrição, processo ou ação contra o ativo ou a empresa",
    ),
    (
        "etf",
        r"\b(etf|etfs|fundo de índice)\b",
        "ETFs e fluxo institucional",
        "há aprovação de ETF ou entrada líquida de dinheiro nos fundos",
        "o fluxo dos fundos vira saída líquida ou um pedido é negado",
    ),
    (
        "seguranca",
        r"\b(hack\w*|exploit\w*|breach|stolen|roubo|ataque hacker|vulnerabilit\w*|rug ?pull)\b",
        "Segurança (invasões e falhas)",
        "o problema é contido rápido e o dinheiro é recuperado",
        "o ataque é grande ou a falha afeta o ativo diretamente",
    ),
    (
        "geopolitica",
        r"\b(war|guerra|tariff\w*|tarifa\w*|sanction\w*|sanções|iran|irã|ucrânia|ukraine|russia|rússia|china|taiwan|middle east|oriente médio)\b",
        "Geopolítica e tarifas",
        "há trégua, acordo ou redução de tarifas (volta o apetite a risco)",
        "há escalada de conflito ou novas tarifas (fuga para segurança)",
    ),
    (
        "rede",
        r"\b(upgrade|hard fork|mainnet|testnet|atualização de rede|roadmap|halving)\b",
        "Atualizações da rede",
        "a atualização entrega o que prometeu no prazo",
        "há atraso, bug ou desconfiança sobre a atualização",
    ),
    (
        "oferta",
        r"\b(unlock\w*|desbloqueio\w*|burn\w*|queima|buyback|recompra|supply|oferta)\b",
        "Oferta de tokens/ações (desbloqueios, queimas, recompras)",
        "há queima, recompra ou redução de oferta circulante",
        "há desbloqueio grande de tokens ou emissão de novas ações (mais oferta para vender)",
    ),
    (
        "institucional",
        r"\b(blackrock|fidelity|grayscale|institutional|institucional|treasury reserve|tesouraria|microstrategy|strategy inc)\b",
        "Grandes instituições",
        "uma instituição relevante compra ou aumenta posição",
        "uma instituição relevante vende ou reduz posição",
    ),
    (
        "alavancagem",
        r"\b(liquidat\w*|liquidaç\w*|leverage\w*|alavanc\w*|open interest|funding)\b",
        "Alavancagem e liquidações",
        "vendidos alavancados são forçados a recomprar (repique forçado)",
        "comprados alavancados são liquidados em cascata (queda acelerada)",
    ),
    (
        "balanco",
        r"\b(earnings|balanço|resultado trimestral|guidance|lucro|revenue|receita|dividend\w*)\b",
        "Balanços e resultados",
        "o resultado e a projeção superam o esperado",
        "o resultado ou a projeção decepcionam",
    ),
]
_TEMAS_RE = [
    (k, re.compile(rx, re.IGNORECASE), rot, alta, baixa)
    for k, rx, rot, alta, baixa in TEMAS
]

# o que observar em cada tipo de evento do calendário
EVENTO_DICAS = [
    (
        r"cpi|ppi|ipca|infla",
        "Dado acima do esperado tende a pressionar ativos de risco; abaixo do esperado tende a ajudar.",
    ),
    (
        r"fomc|fed|copom|juros",
        "Tom mais duro (juros altos por mais tempo) tende a pressionar; tom mais suave tende a ajudar.",
    ),
    (
        r"payroll|emprego|jobs|desemprego",
        "Emprego muito forte pode elevar juros esperados (pressão); muito fraco assusta o mercado.",
    ),
    (
        r"balan|earnings|resultado",
        "Balanço traz gap de preço: resultado e projeção versus o esperado decidem o sentido.",
    ),
]


def pontuar(titulo):
    """(pontuação, temas) de uma manchete. Pontuação > 0 positiva, < 0 negativa."""
    t = " " + titulo.lower() + " "
    pos = sum(
        p
        for k, p in POSITIVAS.items()
        if re.search(r"(?<![\wáéíóúâêôãõç])" + re.escape(k) + r"(?![\wáéíóúâêôãõç])", t)
    )
    neg = sum(
        p
        for k, p in NEGATIVAS.items()
        if re.search(r"(?<![\wáéíóúâêôãõç])" + re.escape(k) + r"(?![\wáéíóúâêôãõç])", t)
    )
    temas = [k for k, rx, *_ in _TEMAS_RE if rx.search(titulo)]
    return int(max(-3, min(3, pos - neg))), temas


def _peso_recencia(data, agora):
    if data is None:
        return 0.3
    h = (agora - data).total_seconds() / 3600
    return 1.0 if h < 24 else 0.6 if h < 72 else 0.3


def resumir_noticias(itens, agora=None):
    """itens: lista de dicts com 'titulo' e 'data'. Retorna dict com contagens, tom médio e temas."""
    agora = agora or pd.Timestamp.now(tz="UTC")
    pos = neg = neu = 0
    soma = peso = 0.0
    temas = {}
    out = []
    for it in itens:
        sc, ts = pontuar(it["titulo"])
        lean = 1 if sc > 0 else -1 if sc < 0 else 0
        w = _peso_recencia(it.get("data"), agora)
        soma += lean * w
        peso += w
        pos += lean > 0
        neg += lean < 0
        neu += lean == 0
        for t in ts:
            temas[t] = temas.get(t, 0) + 1
        out.append({**it, "lean": lean, "temas": ts})
    media = soma / peso if peso else 0.0
    n = len(itens)
    vies = 0
    if n >= 5 and abs(media) >= 0.25:
        vies = 1 if media > 0 else -1
    return {
        "itens": out,
        "positivas": int(pos),
        "negativas": int(neg),
        "neutras": int(neu),
        "n": n,
        "tom": float(media),
        "vies": vies,
        "temas": temas,
    }


# ----------------------------------------------------------------------
# Coleta
# ----------------------------------------------------------------------
IDS_COINGECKO = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "XRP": "ripple",
    "BNB": "binancecoin",
    "DOGE": "dogecoin",
    "ADA": "cardano",
    "AVAX": "avalanche-2",
    "LINK": "chainlink",
    "DOT": "polkadot",
    "LTC": "litecoin",
    "MATIC": "matic-network",
    "UNI": "uniswap",
    "APT": "aptos",
}
FEEDS_CRIPTO = (
    ("https://www.coindesk.com/arc/outboundfeeds/rss/", "CoinDesk"),
    ("https://cointelegraph.com/rss", "Cointelegraph"),
    ("https://decrypt.co/feed", "Decrypt"),
)


def _consultas_google(ticker, nome, tipo):
    """Termos de busca para o Google Notícias."""
    base = ticker.removesuffix("-USD")
    nome_limpo = re.sub(
        r"\s*\(.*?\)|\b(Inc|Corp|Ltd|S\.A\.|SA)\b\.?", "", nome or ""
    ).strip()
    if tipo == "cripto":
        termo = nome_limpo or base
        return [f'"{termo}" crypto', f'"{termo}" cripto']
    termo = nome_limpo or base
    return [f'"{termo}" stock OR mercado', f'"{termo}" ações OR mercado']


def _google(consulta, lang):
    hl, gl, ceid = (
        ("en-US", "US", "US:en") if lang == "en" else ("pt-BR", "BR", "BR:pt-419")
    )
    q = urllib.parse.quote(consulta + " when:3d")
    return _rss(f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}")


def coletar_noticias(ticker, nome, tipo):
    """Retorna (itens do ativo, itens do mercado em geral). Falhas de rede viram listas vazias."""
    consultas = _consultas_google(ticker, nome, tipo)
    tarefas = [
        (lambda q=consultas[0]: _google(q, "en")),
        (lambda q=consultas[1]: _google(q, "pt")),
    ]
    if tipo == "cripto":
        tarefas += [(lambda u=u, f=f: _rss(u, f)) for u, f in FEEDS_CRIPTO]
    resultados = []
    with ThreadPoolExecutor(max_workers=5) as ex:
        futuros = [ex.submit(t) for t in tarefas]
        for f in futuros:
            try:
                resultados.append(f.result(timeout=cfg.TIMEOUT_REDE + 5))
            except Exception:
                resultados.append([])
    google = (resultados[0] if resultados else []) + (
        resultados[1] if len(resultados) > 1 else []
    )
    feeds = [x for r in resultados[2:] for x in r]
    base = ticker.removesuffix("-USD")
    nome_curto = (nome or "").split(" (")[0].strip().lower()
    casa = (
        re.compile(
            r"\b("
            + "|".join(re.escape(x) for x in {base.lower(), nome_curto} if x)
            + r")\b",
            re.IGNORECASE,
        )
        if (base or nome_curto)
        else None
    )
    do_ativo = list(google) + [x for x in feeds if casa and casa.search(x["titulo"])]
    geral = [x for x in feeds if x not in do_ativo]
    return _limpar_lista(do_ativo, MAX_NOTICIAS), _limpar_lista(geral, 8)


def _limpar_lista(itens, limite):
    agora = pd.Timestamp.now(tz="UTC")
    vistos, out = set(), []
    for it in sorted(
        itens,
        key=lambda x: x["data"] if x["data"] is not None else pd.Timestamp(0, tz="UTC"),
        reverse=True,
    ):
        if it["data"] is not None and (agora - it["data"]).days > IDADE_MAX_DIAS:
            continue
        chave = re.sub(r"\W+", "", it["titulo"].lower())[:60]
        if chave in vistos:
            continue
        vistos.add(chave)
        out.append(it)
        if len(out) >= limite:
            break
    return out


def fundamentos_cripto(ticker):
    base = ticker[:-4]
    cid = IDS_COINGECKO.get(base)
    if cid is None:
        res = _json(
            "https://api.coingecko.com/api/v3/search?query=" + urllib.parse.quote(base)
        )
        achados = [
            c for c in res.get("coins", []) if (c.get("symbol") or "").upper() == base
        ]
        if not achados:
            return None
        cid = achados[0]["id"]
    dados = _json(
        "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&ids="
        + urllib.parse.quote(cid)
        + "&price_change_percentage=7d,30d"
    )
    if not dados:
        return None
    c = dados[0]
    mc = c.get("market_cap")
    vol = c.get("total_volume")
    itens = [
        ("Valor de mercado", f"{_abrev(mc)} USD" if mc else "n/d"),
        (
            "Ranking por valor de mercado",
            f"#{c['market_cap_rank']}" if c.get("market_cap_rank") else "n/d",
        ),
        (
            "Volume 24h / valor de mercado",
            f"{vol / mc * 100:.1f}%".replace(".", ",") if mc and vol else "n/d",
        ),
        (
            "Distância da máxima histórica",
            f"{c['ath_change_percentage']:.1f}%".replace(".", ",")
            if c.get("ath_change_percentage") is not None
            else "n/d",
        ),
        ("Variação 7 dias", _pct(c.get("price_change_percentage_7d_in_currency"))),
        ("Variação 30 dias", _pct(c.get("price_change_percentage_30d_in_currency"))),
    ]
    if c.get("circulating_supply") and c.get("max_supply"):
        itens.append(
            (
                "Oferta circulante / máxima",
                f"{c['circulating_supply'] / c['max_supply'] * 100:.0f}%",
            )
        )
    return {"fonte": "CoinGecko", "itens": itens}


def fundamentos_acao(ticker):
    """Coleta e valida indicadores fundamentalistas de ações no Yahoo Finance."""
    import yfinance as yf

    import validacao

    raw_info = yf.Ticker(ticker).info or {}
    info = validacao.validar_fundamentos_yahoo(raw_info)
    if not info or not (info.get("marketCap") or info.get("trailingPE")):
        return None

    def g(k):
        return info.get(k)

    itens = []
    if g("marketCap"):
        itens.append(("Valor de mercado", _abrev(g("marketCap"))))
    if g("trailingPE"):
        itens.append(("P/L (12 meses)", f"{g('trailingPE'):.1f}".replace(".", ",")))
    if g("forwardPE"):
        itens.append(("P/L projetado", f"{g('forwardPE'):.1f}".replace(".", ",")))
    if g("profitMargins") is not None:
        itens.append(
            ("Margem de lucro", f"{g('profitMargins') * 100:.1f}%".replace(".", ","))
        )
    if g("revenueGrowth") is not None:
        itens.append(
            (
                "Crescimento da receita",
                f"{g('revenueGrowth') * 100:.1f}%".replace(".", ","),
            )
        )
    if g("debtToEquity") is not None:
        itens.append(("Dívida / patrimônio", f"{g('debtToEquity'):.0f}%"))
    if g("targetMeanPrice"):
        itens.append(
            (
                "Preço-alvo médio dos analistas",
                f"{g('targetMeanPrice'):.2f}".replace(".", ","),
            )
        )
    if g("recommendationMean"):
        itens.append(
            (
                "Recomendação média (1 compra forte a 5 venda forte)",
                f"{g('recommendationMean'):.1f}".replace(".", ","),
            )
        )
    return {"fonte": "Yahoo Finance", "itens": itens} if itens else None


def macro():
    """Apetite a risco pelos últimos 5 dias de VIX, dólar, juros de 10 anos e S&P 500 (Yahoo)."""
    import dados

    simbolos = {
        "VIX (medo)": "^VIX",
        "Dólar (DXY)": "DX-Y.NYB",
        "Juros 10 anos EUA": "^TNX",
        "S&P 500": "^GSPC",
    }
    fech = dados.baixar_fechamentos(list(simbolos.values()), "3mo")
    if fech is None or fech.empty:
        return None
    itens, score = [], 0
    for rot, s in simbolos.items():
        if s not in fech.columns:
            continue
        ser = fech[s].dropna()
        if len(ser) < 7:
            continue
        var = (ser.iloc[-1] / ser.iloc[-6] - 1) * 100
        if rot.startswith("VIX"):
            voto = -1 if var > 10 else 1 if var < -10 else 0
        elif rot.startswith("Dólar"):
            voto = -1 if var > 0.7 else 1 if var < -0.7 else 0
        elif rot.startswith("Juros"):
            voto = -1 if var > 4 else 1 if var < -4 else 0
        else:
            voto = 1 if var > 1.5 else -1 if var < -1.5 else 0
        score += voto
        itens.append({"nome": rot, "var5d": float(var), "voto": voto})
    if not itens:
        return None
    rot = (
        "FAVORÁVEL a ativos de risco"
        if score >= 2
        else "DESFAVORÁVEL a ativos de risco"
        if score <= -2
        else "NEUTRO"
    )
    return {
        "itens": itens,
        "score": int(score),
        "rotulo": rot,
        "voto": 1 if score >= 2 else -1 if score <= -2 else 0,
    }


# ----------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------
def _abrev(x):
    for lim, suf in ((1e12, " tri"), (1e9, " bi"), (1e6, " mi")):
        if abs(x) >= lim:
            return f"{x / lim:.2f}".replace(".", ",") + suf
    return f"{x:,.0f}".replace(",", ".")


def _pct(x):
    return "n/d" if x is None else f"{x:+.1f}%".replace(".", ",")


def _quando(data, agora):
    if data is None:
        return "data n/d"
    h = (agora - data).total_seconds() / 3600
    return (
        f"há {h * 60:.0f} min"
        if h < 1
        else f"há {h:.0f} h"
        if h < 48
        else f"há {h / 24:.0f} dias"
    )


def eventos_proximos(agora_br=None, dias=14):
    """Eventos do eventos.json nos próximos dias, com a dica do que observar."""
    import contexto

    agora_br = agora_br or pd.Timestamp.now(tz="America/Sao_Paulo")
    evs = contexto.carregar_eventos() or []
    out = []
    for ts, nome, imp in evs:
        if agora_br - pd.Timedelta(hours=6) <= ts <= agora_br + pd.Timedelta(days=dias):
            dica = next(
                (d for rx, d in EVENTO_DICAS if re.search(rx, nome, re.IGNORECASE)), ""
            )
            out.append(
                {
                    "quando": ts.strftime("%d/%m %H:%M"),
                    "nome": nome,
                    "impacto": imp,
                    "dica": dica,
                    "horas": float((ts - agora_br).total_seconds() / 3600),
                }
            )
    return out


CHECKLIST_CRIPTO = [
    "Desbloqueios de tokens do ativo (ex.: token.unlocks.app): grandes desbloqueios aumentam a oferta à venda.",
    "Fluxo de ETFs e anúncios de instituições (sites de notícias e dos próprios gestores).",
    "Liquidações e posições alavancadas (ex.: Coinglass): mostra onde pode haver movimento forçado.",
    "Comunicados oficiais do projeto (blog, X/Twitter oficial) sobre atualizações de rede e parcerias.",
]
CHECKLIST_ACAO = [
    "Data do próximo balanço e o que o mercado espera (consenso de analistas).",
    "Fato relevante e comunicados da empresa (site de relações com investidores / CVM / SEC).",
    "Decisões de juros e dados de inflação do país, que mudam o apetite por risco.",
]


# ----------------------------------------------------------------------
# Seção do relatório
# ----------------------------------------------------------------------
def montar(ticker, nome, passado=False, rapido=False, rede=True):
    """Retorna (linhas, info). Nunca levanta erro."""
    try:
        return _montar(ticker, nome, passado, rapido, rede)
    except Exception as erro:
        return (
            [
                f"  Pesquisa indisponível ({type(erro).__name__}). O restante da análise não foi afetado."
            ],
            {"disponivel": False},
        )


def _montar(ticker, nome, passado, rapido, rede):
    import contexto

    tipo = contexto._tipo_ativo(ticker)
    vazio = {
        "disponivel": False,
        "noticias": [],
        "geral": [],
        "temas": {},
        "cenarios": [],
        "eventos": [],
        "fundamentos": None,
        "macro": None,
        "vies_noticias": 0,
        "voto_macro": None,
        "checklist": [],
    }
    if ticker == "TESTE":
        return ["  Modo TESTE: pesquisa não consultada (sem internet)."], vazio
    if rapido or not rede:
        return ["  Modo rápido: pesquisa não consultada."], vazio
    if passado:
        return (
            [
                "  Notícias, fundamentos e ambiente macro só existem em tempo real.",
                "  Para uma data passada eles não são mostrados, para não misturar o presente com o passado.",
            ],
            vazio,
        )
    chave = (ticker, nome or "")
    agora_c = time.time()
    if chave in _cache and agora_c - _cache[chave][0] < 600:
        return _cache[chave][1], _cache[chave][2]

    with ThreadPoolExecutor(max_workers=3) as ex:
        f_not = ex.submit(coletar_noticias, ticker, nome, tipo)
        f_fun = (
            ex.submit(
                fundamentos_cripto if tipo == "cripto" else fundamentos_acao, ticker
            )
            if tipo in ("cripto", "acao")
            else None
        )
        f_mac = ex.submit(macro)
        try:
            do_ativo, geral = f_not.result(timeout=cfg.TIMEOUT_REDE * 2 + 5)
        except Exception:
            do_ativo, geral = [], []
        try:
            fund = f_fun.result(timeout=cfg.TIMEOUT_REDE + 5) if f_fun else None
        except Exception:
            fund = None
        try:
            mac = f_mac.result(timeout=cfg.TIMEOUT_REDE * 2 + 5)
        except Exception:
            mac = None

    agora = pd.Timestamp.now(tz="UTC")
    res = resumir_noticias(do_ativo, agora)
    res_geral = resumir_noticias(geral, agora)
    evs = eventos_proximos()
    L = []

    # ---- notícias
    L.append(
        "  NOTÍCIAS RECENTES DO ATIVO (Google Notícias e feeds de cripto, últimos dias):"
    )
    if not res["itens"]:
        L.append(
            "    Nenhuma notícia encontrada agora (sem internet, ativo pouco noticiado ou fonte fora do ar)."
        )
    else:
        tom = (
            "positivo"
            if res["tom"] >= 0.25
            else "negativo"
            if res["tom"] <= -0.25
            else "misto/neutro"
        )
        L.append(
            f"    {res['n']} manchetes: {res['positivas']} positivas | {res['negativas']} negativas | "
            f"{res['neutras']} neutras -> tom {tom} (recentes pesam mais)"
        )
        if res["n"] < 5:
            L.append("    Poucas manchetes: o tom não é confiável.")
        for it in res["itens"][:8]:
            marca = "[+]" if it["lean"] > 0 else "[-]" if it["lean"] < 0 else "[=]"
            L.append(
                f"    {marca} {it['titulo'][:95]} ({it['fonte'] or 'fonte n/d'}, {_quando(it['data'], agora)})"
            )
        L.append(
            "    Leitura por palavras-chave: ignora ironia e negações. Leia as manchetes de verdade antes de decidir."
        )
    if res_geral["itens"]:
        L.append(
            "  MERCADO CRIPTO EM GERAL (manchetes dos feeds, sem filtro por ativo):"
        )
        for it in res_geral["itens"][:4]:
            L.append(
                f"    - {it['titulo'][:95]} ({it['fonte']}, {_quando(it['data'], agora)})"
            )

    # ---- cenários
    cenarios = []
    temas = dict(res["temas"])
    for k, c in res_geral["temas"].items():
        temas[k] = temas.get(k, 0) + c
    for k, rx, rot, alta, baixa in _TEMAS_RE:
        if k in temas:
            cenarios.append(
                {
                    "tema": k,
                    "rotulo": rot,
                    "mencoes": temas[k],
                    "alta_se": alta,
                    "baixa_se": baixa,
                }
            )
    cenarios.sort(key=lambda x: -x["mencoes"])
    L += [
        "",
        "  O QUE PODE EMPURRAR O PREÇO (temas que aparecem nas notícias; é geral, não é previsão):",
    ]
    if cenarios:
        for c in cenarios[:5]:
            L.append(
                f"    * {c['rotulo']} ({c['mencoes']} {'menção' if c['mencoes'] == 1 else 'menções'})"
            )
            L.append(f"        ALTA se {c['alta_se']}")
            L.append(f"        BAIXA se {c['baixa_se']}")
    else:
        L.append("    Nenhum tema relevante detectado nas manchetes.")

    # ---- eventos
    L += ["", "  PRÓXIMOS EVENTOS (14 dias, eventos.json, horário de Brasília):"]
    if evs:
        for e in evs:
            L.append(f"    {e['quando']}  {e['nome']} [{e['impacto']}]")
            if e["dica"]:
                L.append(f"        Observe: {e['dica']}")
    else:
        L.append("    Nenhum evento cadastrado nos próximos 14 dias.")

    # ---- fundamentos
    L += ["", f"  FUNDAMENTOS ({fund['fonte'] if fund else 'indisponível'}):"]
    if fund:
        for rot, val in fund["itens"]:
            L.append(f"    {rot}: {val}")
    elif tipo in ("cripto", "acao"):
        L.append(
            "    Não consegui obter agora (fonte fora do ar, limite de consultas ou ativo não encontrado)."
        )
    else:
        L.append("    Não se aplica a este tipo de ativo.")

    # ---- macro
    L += ["", "  AMBIENTE MACRO (variação em 5 dias):"]
    if mac:
        for i in mac["itens"]:
            marca = "[+]" if i["voto"] > 0 else "[-]" if i["voto"] < 0 else "[=]"
            L.append(f"    {marca} {i['nome']}: {i['var5d']:+.1f}%".replace(".", ","))
        L.append(
            f"    Ambiente: {mac['rotulo']} (saldo {mac['score']:+d}). [+] favorece risco | [-] pressiona risco"
        )
    else:
        L.append("    Indisponível agora.")

    # ---- checklist manual
    check = CHECKLIST_CRIPTO if tipo == "cripto" else CHECKLIST_ACAO
    L += ["", "  CONFIRA NA MÃO (o programa não verifica isso sozinho):"] + [
        f"    - {c}" for c in check
    ]

    # ---- resumo da pesquisa
    risco_ativo = tipo in ("cripto", "acao", "futuro")
    voto_macro = mac["voto"] if (mac and risco_ativo) else None
    partes = []
    if res["n"] >= 5:
        partes.append(
            "notícias "
            + (
                "positivas"
                if res["vies"] > 0
                else "negativas"
                if res["vies"] < 0
                else "mistas"
            )
        )
    if mac:
        partes.append("macro " + mac["rotulo"].split(" ")[0].lower())
    L += [
        "",
        "  >>> Pesquisa (contexto, fora do parecer): "
        + (" | ".join(partes) if partes else "sem dados suficientes"),
        "  >>> Não existe histórico de notícias para medir se isto melhora o acerto: use como contexto, não como probabilidade.",
    ]

    info = {
        "disponivel": True,
        "tipo": tipo,
        "noticias": [
            {
                "titulo": i["titulo"],
                "fonte": i["fonte"],
                "link": i["link"],
                "lean": i["lean"],
                "temas": i["temas"],
                "quando": _quando(i["data"], agora),
            }
            for i in res["itens"]
        ],
        "geral": [
            {
                "titulo": i["titulo"],
                "fonte": i["fonte"],
                "link": i["link"],
                "lean": i["lean"],
                "quando": _quando(i["data"], agora),
            }
            for i in res_geral["itens"][:6]
        ],
        "resumo_noticias": {
            k: res[k] for k in ("n", "positivas", "negativas", "neutras", "tom", "vies")
        },
        "temas": temas,
        "cenarios": cenarios[:6],
        "eventos": evs,
        "fundamentos": fund,
        "macro": mac,
        "vies_noticias": res["vies"] if res["n"] >= 5 else None,
        "voto_macro": voto_macro,
        "checklist": check,
    }
    _cache[chave] = (agora_c, L, info)
    return L, info
