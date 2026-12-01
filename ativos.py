"""
ativos.py - Busca de ativos por NOME ou SIGLA, sempre mostrando os dois juntos.

Como funciona:
  1. Procura primeiro num catálogo local (rápido, funciona sem internet).
  2. Se não achar uma correspondência exata, pergunta ao Yahoo Finance, que conhece
     ações, ETFs, cripto, índices, futuros e moedas de bolsas do mundo todo.
  3. O resultado é sempre "Nome (SIGLA)", para você conferir se é o ativo certo.

O catálogo abaixo é só um atalho. Se faltar algo, a busca do Yahoo cobre; e você
pode acrescentar linhas à vontade (ticker, nome, tipo, apelidos separados por |).
"""

import re
import unicodedata
from dataclasses import dataclass

import config as cfg

MAX_RESULTADOS = 8
TIMEOUT_YAHOO = 8


@dataclass(frozen=True)
class Ativo:
    ticker: str  # símbolo usado para baixar os dados (ex.: BTC-USD, PETR4.SA)
    nome: str  # nome legível (ex.: Bitcoin)
    tipo: str = ""  # Cripto, Ação EUA, Ação Brasil, Índice, Futuro...
    bolsa: str = ""  # informado pelo Yahoo (ex.: NASDAQ)
    origem: str = "local"  # local ou yahoo


def descrever(a):
    """'Bitcoin (BTC-USD) - Cripto'  -> sempre nome e sigla juntos."""
    base = f"{a.nome} ({a.ticker})" if a.nome else a.ticker
    extra = " - ".join(x for x in (a.tipo, a.bolsa) if x)
    return f"{base} - {extra}" if extra else base


def rotulo(ticker, nome=None):
    """'Bitcoin (BTC-USD)' ou só a sigla, se o nome não for conhecido."""
    return f"{nome} ({ticker})" if nome else ticker


# ----------------------------------------------------------------------
# Catálogo local: (ticker, nome, tipo, apelidos separados por |)
# ----------------------------------------------------------------------
CATALOGO = [
    # ---- modo de teste
    ("TESTE", "Dados de teste (sintéticos)", "Teste", "teste|demo"),
    # ---- cripto
    ("BTC-USD", "Bitcoin", "Cripto", "btc|bitcoin"),
    ("ETH-USD", "Ethereum", "Cripto", "eth|ethereum|ether"),
    ("BNB-USD", "BNB (Binance Coin)", "Cripto", "bnb|binance coin"),
    ("SOL-USD", "Solana", "Cripto", "sol|solana"),
    ("XRP-USD", "XRP (Ripple)", "Cripto", "xrp|ripple"),
    ("ADA-USD", "Cardano", "Cripto", "ada|cardano"),
    ("DOGE-USD", "Dogecoin", "Cripto", "doge|dogecoin"),
    ("TRX-USD", "TRON", "Cripto", "trx|tron"),
    ("AVAX-USD", "Avalanche", "Cripto", "avax|avalanche"),
    ("LINK-USD", "Chainlink", "Cripto", "link|chainlink"),
    ("DOT-USD", "Polkadot", "Cripto", "dot|polkadot"),
    ("SHIB-USD", "Shiba Inu", "Cripto", "shib|shiba|shiba inu"),
    ("LTC-USD", "Litecoin", "Cripto", "ltc|litecoin"),
    ("BCH-USD", "Bitcoin Cash", "Cripto", "bch|bitcoin cash"),
    ("XLM-USD", "Stellar", "Cripto", "xlm|stellar"),
    ("ATOM-USD", "Cosmos", "Cripto", "atom|cosmos"),
    ("UNI7083-USD", "Uniswap", "Cripto", "uni|uniswap"),
    ("NEAR-USD", "NEAR Protocol", "Cripto", "near|near protocol"),
    ("ETC-USD", "Ethereum Classic", "Cripto", "etc|ethereum classic"),
    ("XMR-USD", "Monero", "Cripto", "xmr|monero"),
    ("FIL-USD", "Filecoin", "Cripto", "fil|filecoin"),
    ("APT21794-USD", "Aptos", "Cripto", "apt|aptos"),
    ("HBAR-USD", "Hedera", "Cripto", "hbar|hedera"),
    ("ICP-USD", "Internet Computer", "Cripto", "icp|internet computer"),
    ("AAVE-USD", "Aave", "Cripto", "aave"),
    ("ALGO-USD", "Algorand", "Cripto", "algo|algorand"),
    ("VET-USD", "VeChain", "Cripto", "vet|vechain"),
    # ---- índices
    ("^GSPC", "S&P 500", "Índice", "sp500|s&p500|s&p 500|spx|s&p"),
    ("^NDX", "Nasdaq 100", "Índice", "nasdaq|ndx|nasdaq 100"),
    ("^IXIC", "Nasdaq Composite", "Índice", "ixic|nasdaq composite"),
    ("^DJI", "Dow Jones", "Índice", "dow|dow jones|dji"),
    ("^RUT", "Russell 2000", "Índice", "russell|russell 2000|rut"),
    ("^VIX", "VIX - índice do medo", "Índice", "vix|medo"),
    ("^BVSP", "Ibovespa", "Índice", "ibov|ibovespa|bvsp"),
    ("^FTSE", "FTSE 100 - Londres", "Índice", "ftse|ftse 100"),
    ("^GDAXI", "DAX - Alemanha", "Índice", "dax|gdaxi"),
    ("^N225", "Nikkei 225 - Japão", "Índice", "nikkei|n225"),
    ("^HSI", "Hang Seng - Hong Kong", "Índice", "hang seng|hsi"),
    # ---- futuros
    ("ES=F", "E-mini S&P 500", "Futuro", "es|sp500 futuro|mini sp500"),
    ("MES=F", "Micro E-mini S&P 500", "Futuro", "mes|micro sp500"),
    ("NQ=F", "E-mini Nasdaq 100", "Futuro", "nq|nasdaq futuro|mini nasdaq"),
    ("MNQ=F", "Micro E-mini Nasdaq 100", "Futuro", "mnq|micro nasdaq"),
    ("YM=F", "E-mini Dow Jones", "Futuro", "ym|dow futuro"),
    ("MYM=F", "Micro E-mini Dow Jones", "Futuro", "mym|micro dow"),
    ("RTY=F", "E-mini Russell 2000", "Futuro", "rty|russell futuro"),
    # ---- commodities
    ("GC=F", "Ouro", "Commodity", "gc|ouro|gold"),
    ("SI=F", "Prata", "Commodity", "si|prata|silver"),
    ("CL=F", "Petróleo WTI", "Commodity", "cl|petroleo|petróleo|oil|wti"),
    ("BZ=F", "Petróleo Brent", "Commodity", "bz|brent"),
    ("NG=F", "Gás natural", "Commodity", "ng|gas natural|gás natural"),
    ("HG=F", "Cobre", "Commodity", "hg|cobre|copper"),
    ("ZS=F", "Soja", "Commodity", "zs|soja"),
    ("ZC=F", "Milho", "Commodity", "zc|milho"),
    ("ZW=F", "Trigo", "Commodity", "zw|trigo"),
    ("KC=F", "Café", "Commodity", "kc|cafe|café"),
    ("SB=F", "Açúcar", "Commodity", "sb|acucar|açúcar"),
    # ---- moedas
    ("BRL=X", "Dólar x Real (USD/BRL)", "Moeda", "dolar|dólar|usdbrl|brl"),
    ("EURBRL=X", "Euro x Real (EUR/BRL)", "Moeda", "euro|eurbrl"),
    ("EURUSD=X", "Euro x Dólar (EUR/USD)", "Moeda", "eurusd"),
    ("GBPUSD=X", "Libra x Dólar (GBP/USD)", "Moeda", "gbpusd|libra"),
    ("JPY=X", "Dólar x Iene (USD/JPY)", "Moeda", "usdjpy|iene"),
    ("DX-Y.NYB", "Índice do Dólar (DXY)", "Moeda", "dxy|indice dolar"),
    # ---- ETFs (EUA)
    ("SPY", "SPDR S&P 500 ETF", "ETF", "spy"),
    ("VOO", "Vanguard S&P 500 ETF", "ETF", "voo"),
    ("IVV", "iShares Core S&P 500 ETF", "ETF", "ivv"),
    ("QQQ", "Invesco QQQ (Nasdaq 100) ETF", "ETF", "qqq"),
    ("DIA", "SPDR Dow Jones ETF", "ETF", "dia"),
    ("IWM", "iShares Russell 2000 ETF", "ETF", "iwm"),
    ("GLD", "SPDR Gold Shares (ouro) ETF", "ETF", "gld"),
    ("SLV", "iShares Silver Trust (prata) ETF", "ETF", "slv"),
    ("TLT", "iShares 20+ Year Treasury Bond ETF", "ETF", "tlt"),
    ("EEM", "iShares MSCI Emerging Markets ETF", "ETF", "eem"),
    ("ARKK", "ARK Innovation ETF", "ETF", "arkk|ark"),
    ("XLK", "Technology Select Sector SPDR ETF", "ETF", "xlk"),
    ("BOVA11.SA", "iShares Ibovespa ETF", "ETF Brasil", "bova11|bova"),
    ("IVVB11.SA", "iShares S&P 500 ETF (B3)", "ETF Brasil", "ivvb11|ivvb"),
    ("SMAL11.SA", "iShares Small Caps ETF (B3)", "ETF Brasil", "smal11|smal"),
    # ---- ações EUA
    ("AAPL", "Apple", "Ação EUA", "apple|aapl"),
    ("MSFT", "Microsoft", "Ação EUA", "microsoft"),
    ("GOOGL", "Alphabet / Google (classe A)", "Ação EUA", "google|alphabet"),
    ("GOOG", "Alphabet / Google (classe C)", "Ação EUA", ""),
    ("AMZN", "Amazon", "Ação EUA", "amazon"),
    ("NVDA", "NVIDIA", "Ação EUA", "nvidia"),
    (
        "META",
        "Meta Platforms (Facebook)",
        "Ação EUA",
        "meta|facebook|instagram|whatsapp",
    ),
    ("TSLA", "Tesla", "Ação EUA", "tesla"),
    (
        "BRK-B",
        "Berkshire Hathaway (classe B)",
        "Ação EUA",
        "berkshire|berkshire hathaway|brkb",
    ),
    ("JPM", "JPMorgan Chase", "Ação EUA", "jpmorgan|jp morgan"),
    ("V", "Visa", "Ação EUA", "visa"),
    ("MA", "Mastercard", "Ação EUA", "mastercard"),
    ("WMT", "Walmart", "Ação EUA", "walmart"),
    ("JNJ", "Johnson & Johnson", "Ação EUA", "johnson|johnson & johnson"),
    ("XOM", "Exxon Mobil", "Ação EUA", "exxon|exxon mobil"),
    ("CVX", "Chevron", "Ação EUA", "chevron"),
    ("PG", "Procter & Gamble", "Ação EUA", "procter|procter & gamble"),
    ("HD", "Home Depot", "Ação EUA", "home depot"),
    ("KO", "Coca-Cola", "Ação EUA", "coca-cola|coca cola|coke"),
    ("PEP", "PepsiCo", "Ação EUA", "pepsi|pepsico"),
    ("MCD", "McDonald's", "Ação EUA", "mcdonalds|mcdonald's|mc donalds"),
    ("DIS", "Walt Disney", "Ação EUA", "disney|walt disney"),
    ("NFLX", "Netflix", "Ação EUA", "netflix"),
    ("AMD", "Advanced Micro Devices (AMD)", "Ação EUA", "amd"),
    ("INTC", "Intel", "Ação EUA", "intel"),
    ("ORCL", "Oracle", "Ação EUA", "oracle"),
    ("CRM", "Salesforce", "Ação EUA", "salesforce"),
    ("ADBE", "Adobe", "Ação EUA", "adobe"),
    ("CSCO", "Cisco Systems", "Ação EUA", "cisco"),
    ("IBM", "IBM", "Ação EUA", "ibm"),
    ("QCOM", "Qualcomm", "Ação EUA", "qualcomm"),
    ("AVGO", "Broadcom", "Ação EUA", "broadcom"),
    ("TSM", "Taiwan Semiconductor (TSMC)", "Ação EUA", "tsmc|taiwan semiconductor"),
    ("BABA", "Alibaba", "Ação EUA", "alibaba"),
    ("NKE", "Nike", "Ação EUA", "nike"),
    ("BA", "Boeing", "Ação EUA", "boeing"),
    ("PFE", "Pfizer", "Ação EUA", "pfizer"),
    ("MRK", "Merck", "Ação EUA", "merck"),
    ("LLY", "Eli Lilly", "Ação EUA", "lilly|eli lilly"),
    ("UNH", "UnitedHealth Group", "Ação EUA", "unitedhealth"),
    ("COST", "Costco", "Ação EUA", "costco"),
    ("SBUX", "Starbucks", "Ação EUA", "starbucks"),
    ("UBER", "Uber", "Ação EUA", "uber"),
    ("ABNB", "Airbnb", "Ação EUA", "airbnb"),
    ("PYPL", "PayPal", "Ação EUA", "paypal"),
    ("SHOP", "Shopify", "Ação EUA", "shopify"),
    ("COIN", "Coinbase", "Ação EUA", "coinbase"),
    ("MSTR", "MicroStrategy", "Ação EUA", "microstrategy"),
    ("PLTR", "Palantir", "Ação EUA", "palantir"),
    ("GS", "Goldman Sachs", "Ação EUA", "goldman|goldman sachs"),
    ("MS", "Morgan Stanley", "Ação EUA", "morgan stanley"),
    ("BAC", "Bank of America", "Ação EUA", "bank of america"),
    ("C", "Citigroup", "Ação EUA", "citi|citigroup"),
    ("WFC", "Wells Fargo", "Ação EUA", "wells fargo"),
    ("T", "AT&T", "Ação EUA", "at&t|att"),
    ("VZ", "Verizon", "Ação EUA", "verizon"),
    ("F", "Ford", "Ação EUA", "ford"),
    ("GM", "General Motors", "Ação EUA", "general motors"),
    ("MELI", "MercadoLibre (Mercado Livre)", "Ação EUA", "mercadolibre|mercado livre"),
    ("NU", "Nu Holdings (Nubank)", "Ação EUA", "nubank|nu holdings"),
    ("PBR", "Petrobras (ADR, EUA)", "Ação EUA", ""),
    ("VALE", "Vale (ADR, EUA)", "Ação EUA", ""),
    # ---- ações Brasil (B3)
    ("PETR4.SA", "Petrobras PN", "Ação Brasil", "petr4|petrobras"),
    ("PETR3.SA", "Petrobras ON", "Ação Brasil", "petr3"),
    ("VALE3.SA", "Vale ON", "Ação Brasil", "vale3|vale"),
    ("ITUB4.SA", "Itaú Unibanco PN", "Ação Brasil", "itub4|itau|itaú|itau unibanco"),
    ("BBDC4.SA", "Bradesco PN", "Ação Brasil", "bbdc4|bradesco"),
    ("BBAS3.SA", "Banco do Brasil ON", "Ação Brasil", "bbas3|banco do brasil"),
    ("ABEV3.SA", "Ambev ON", "Ação Brasil", "abev3|ambev"),
    ("B3SA3.SA", "B3 (Bolsa do Brasil) ON", "Ação Brasil", "b3sa3|b3"),
    ("WEGE3.SA", "WEG ON", "Ação Brasil", "wege3|weg"),
    ("RENT3.SA", "Localiza ON", "Ação Brasil", "rent3|localiza"),
    ("SUZB3.SA", "Suzano ON", "Ação Brasil", "suzb3|suzano"),
    ("JBSS3.SA", "JBS ON", "Ação Brasil", "jbss3|jbs"),
    ("ELET3.SA", "Eletrobras ON", "Ação Brasil", "elet3|eletrobras"),
    ("EQTL3.SA", "Equatorial ON", "Ação Brasil", "eqtl3|equatorial"),
    ("RADL3.SA", "Raia Drogasil ON", "Ação Brasil", "radl3|raia drogasil|drogasil"),
    ("RAIL3.SA", "Rumo ON", "Ação Brasil", "rail3|rumo"),
    ("PRIO3.SA", "PRIO ON", "Ação Brasil", "prio3|prio"),
    ("LREN3.SA", "Lojas Renner ON", "Ação Brasil", "lren3|renner|lojas renner"),
    ("MGLU3.SA", "Magazine Luiza ON", "Ação Brasil", "mglu3|magalu|magazine luiza"),
    ("CSAN3.SA", "Cosan ON", "Ação Brasil", "csan3|cosan"),
    ("GGBR4.SA", "Gerdau PN", "Ação Brasil", "ggbr4|gerdau"),
    ("CSNA3.SA", "CSN ON", "Ação Brasil", "csna3|csn"),
    ("USIM5.SA", "Usiminas PNA", "Ação Brasil", "usim5|usiminas"),
    ("CMIG4.SA", "Cemig PN", "Ação Brasil", "cmig4|cemig"),
    ("SBSP3.SA", "Sabesp ON", "Ação Brasil", "sbsp3|sabesp"),
    ("VIVT3.SA", "Vivo (Telefônica Brasil) ON", "Ação Brasil", "vivt3|vivo|telefonica"),
    ("TIMS3.SA", "TIM ON", "Ação Brasil", "tims3|tim"),
    ("HAPV3.SA", "Hapvida ON", "Ação Brasil", "hapv3|hapvida"),
    ("RDOR3.SA", "Rede D'Or ON", "Ação Brasil", "rdor3|rede dor|rede d'or"),
    ("KLBN11.SA", "Klabin UNIT", "Ação Brasil", "klbn11|klabin"),
    ("UGPA3.SA", "Ultrapar ON", "Ação Brasil", "ugpa3|ultrapar"),
    ("CCRO3.SA", "CCR ON", "Ação Brasil", "ccro3|ccr"),
    ("EMBR3.SA", "Embraer ON", "Ação Brasil", "embr3|embraer"),
    ("BRFS3.SA", "BRF ON", "Ação Brasil", "brfs3|brf"),
    ("MRFG3.SA", "Marfrig ON", "Ação Brasil", "mrfg3|marfrig"),
    ("CYRE3.SA", "Cyrela ON", "Ação Brasil", "cyre3|cyrela"),
    ("MRVE3.SA", "MRV ON", "Ação Brasil", "mrve3|mrv"),
    ("AZUL4.SA", "Azul PN", "Ação Brasil", "azul4|azul"),
    ("ASAI3.SA", "Assaí ON", "Ação Brasil", "asai3|assai|assaí"),
    ("BPAC11.SA", "BTG Pactual UNIT", "Ação Brasil", "bpac11|btg|btg pactual"),
    ("SANB11.SA", "Santander Brasil UNIT", "Ação Brasil", "sanb11|santander"),
    ("ITSA4.SA", "Itaúsa PN", "Ação Brasil", "itsa4|itausa|itaúsa"),
    ("TOTS3.SA", "Totvs ON", "Ação Brasil", "tots3|totvs"),
    ("VBBR3.SA", "Vibra Energia ON", "Ação Brasil", "vbbr3|vibra"),
    ("ENEV3.SA", "Eneva ON", "Ação Brasil", "enev3|eneva"),
    ("MULT3.SA", "Multiplan ON", "Ação Brasil", "mult3|multiplan"),
    ("CPLE6.SA", "Copel PNB", "Ação Brasil", "cple6|copel"),
    ("BBSE3.SA", "BB Seguridade ON", "Ação Brasil", "bbse3|bb seguridade"),
    ("CRFB3.SA", "Carrefour Brasil ON", "Ação Brasil", "crfb3|carrefour"),
    ("COGN3.SA", "Cogna ON", "Ação Brasil", "cogn3|cogna"),
    ("SLCE3.SA", "SLC Agrícola ON", "Ação Brasil", "slce3|slc"),
]


# ----------------------------------------------------------------------
# Texto: normalização e busca local
# ----------------------------------------------------------------------
def _norm(txt):
    """minúsculas, sem acento e sem espaços extras."""
    txt = (
        unicodedata.normalize("NFKD", str(txt))
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return re.sub(r"\s+", " ", txt.lower()).strip()


def _sigla_curta(ticker):
    """BTC-USD -> btc | PETR4.SA -> petr4 | NQ=F -> nq | ^BVSP -> bvsp"""
    t = ticker.lower().lstrip("^")
    for suf in ("-usd", ".sa", "=f", "=x"):
        t = t.removesuffix(suf)
    return t


_INDICE = None


def _indice():
    global _INDICE
    if _INDICE is None:
        _INDICE = []
        for ordem, (ticker, nome, tipo, apelidos) in enumerate(CATALOGO):
            ap = {_norm(a) for a in apelidos.split("|") if a.strip()}
            _INDICE.append(
                (
                    Ativo(ticker, nome, tipo),
                    _norm(ticker),
                    _sigla_curta(ticker),
                    ap,
                    _norm(nome),
                    ordem,
                )
            )
    return _INDICE


def buscar_local(texto, limite=MAX_RESULTADOS):
    """Retorna (lista de Ativo, achou_exato). 'exato' = bateu sigla ou apelido inteiro."""
    q = _norm(texto)
    if not q:
        return [], False
    pontuados = []
    for ativo, tick, curta, apelidos, nome, ordem in _indice():
        if q == tick or q == curta or q in apelidos:
            nota = 100
        elif len(q) >= 2 and nome.startswith(q):
            nota = 80
        elif len(q) >= 2 and any(
            p.startswith(q) for p in nome.replace("(", " ").replace(")", " ").split()
        ):
            nota = 70
        elif len(q) >= 3 and (q in nome or any(q in a for a in apelidos)):
            nota = 50
        else:
            continue
        pontuados.append((-nota, ordem, ativo))
    pontuados.sort(key=lambda x: (x[0], x[1]))
    exatos = [a for n, _, a in pontuados if n == -100]

    # apelidos que o usuário cadastrou em config.ATALHOS também contam como exatos
    extra = cfg.ATALHOS.get(texto.strip().upper())
    if extra and not any(a.ticker == extra for a in exatos):
        achado = next(
            (i[0] for i in _indice() if _norm(i[0].ticker) == _norm(extra)), None
        )
        exatos.append(achado or Ativo(extra, "", "Atalho seu"))
    if exatos:
        return exatos[:limite], True
    return [a for _, _, a in pontuados][:limite], False


def nome_local(ticker):
    for ativo, tick, *_ in _indice():
        if tick == _norm(ticker):
            return ativo.nome
    return None


# ----------------------------------------------------------------------
# Yahoo Finance (internet): bolsas do mundo todo
# ----------------------------------------------------------------------
TIPOS_YAHOO = {
    "EQUITY": "Ação",
    "ETF": "ETF",
    "CRYPTOCURRENCY": "Cripto",
    "INDEX": "Índice",
    "FUTURE": "Futuro",
    "CURRENCY": "Moeda",
    "MUTUALFUND": "Fundo",
}
_cache_busca = {}
_cache_nome = {}


def _yahoo_quotes(texto, max_results=MAX_RESULTADOS):
    """Resposta crua do Yahoo (lista de dicts). Lista vazia se estiver sem internet."""
    try:
        import yfinance as yf

        return list(
            yf.Search(
                texto, max_results=max_results, news_count=0, timeout=TIMEOUT_YAHOO
            ).quotes
            or []
        )
    except Exception:
        return []


def buscar_yahoo(texto, limite=MAX_RESULTADOS):
    chave = _norm(texto)
    if chave not in _cache_busca:
        achados = []
        for q in _yahoo_quotes(texto, limite):
            tipo = TIPOS_YAHOO.get(str(q.get("quoteType", "")).upper())
            simbolo = q.get("symbol")
            if not tipo or not simbolo:
                continue
            nome = q.get("shortname") or q.get("longname") or ""
            achados.append(
                Ativo(simbolo, nome.strip(), tipo, q.get("exchDisp") or "", "yahoo")
            )
        _cache_busca[chave] = achados
    return _cache_busca[chave][:limite]


def nome_do_ativo(ticker, rede=True):
    """Nome legível do ticker (catálogo, cache ou Yahoo). None se não souber."""
    nome = nome_local(ticker)
    if nome:
        return nome
    if ticker in _cache_nome:
        return _cache_nome[ticker]
    if not rede:
        return None
    nome = None
    for a in buscar_yahoo(ticker, 5):
        if a.ticker.upper() == ticker.upper() and a.nome:
            nome = a.nome
            break
    _cache_nome[ticker] = nome
    return nome


# ----------------------------------------------------------------------
# Resolver: o que o programa chama
# ----------------------------------------------------------------------
def resolver(texto, usar_internet=True, limite=MAX_RESULTADOS):
    """
    Devolve a lista de candidatos para o que o usuário digitou (nome ou sigla).
    Se bater exatamente com uma sigla/apelido conhecido, não consulta a internet.
    """
    locais, exato = buscar_local(texto, limite)
    if exato or not usar_internet:
        return locais
    vistos = {a.ticker.upper() for a in locais}
    resultado = list(locais)
    for a in buscar_yahoo(texto, limite):
        if a.ticker.upper() not in vistos:
            resultado.append(a)
            vistos.add(a.ticker.upper())
    return resultado[:limite]
