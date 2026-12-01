"""
config.py - TODAS as configurações num lugar só. Pode editar à vontade.
"""

import re
from pathlib import Path

# ---------------- Intervalos: (histórico baixado, nome da barra)
INTERVALOS = {
    "1d": ("max", "1 dia"),
    "1h": ("730d", "1 hora"),
    "15m": ("60d", "15 min"),
    "5m": ("60d", "5 min"),
}
INTERVALO_PADRAO = "1d"
MIN_POR_BARRA = {"1d": 1440, "1h": 60, "15m": 15, "5m": 5}

# Nos intervalos de horas/minutos, a análise usa o mercado como estava X minutos atrás.
# 60 = uma hora atrás. Para o momento atual, digite -0h (ex.: NQ 1h -0h).
DEFASAGEM_PADRAO_MIN = 60

HORIZONTES = (1, 5)  # barras à frente medidas na probabilidade histórica
MIN_AMOSTRA = 30  # abaixo disso o resultado histórico é fraco
MIN_BARRAS = 250  # mínimo de barras para calcular tudo
ADX_LATERAL = 20  # abaixo disso, indicadores de tendência perdem metade do peso

# ---------------- Vários intervalos ao mesmo tempo (alinhamento)
INTERVALOS_MTF = ("5m", "15m", "1h", "1d")
PESO_MTF = {"5m": 1.0, "15m": 1.5, "1h": 2.0, "1d": 3.0}  # intervalo maior pesa mais

# ---------------- Gestão de risco
CAPITAL_PADRAO = 10000.0  # na moeda do ativo (USD para EUA/cripto, BRL para B3)
RISCO_PADRAO_PCT = 1.0  # % do capital arriscado por operação
ATR_STOP = 1.5  # stop a 1,5 ATR da entrada
ATR_ALVO = 3.0  # alvo a 3 ATR (relação risco-retorno de 1:2)
# valor de 1 ponto por contrato (futuros)
MULTIPLICADORES = {
    "ES=F": 50.0,
    "MES=F": 5.0,
    "NQ=F": 20.0,
    "MNQ=F": 2.0,
    "YM=F": 5.0,
    "GC=F": 100.0,
    "CL=F": 1000.0,
}

# ---------------- Contexto externo (precisa de internet)
CORRELACOES = {
    "S&P 500": "^GSPC",
    "Nasdaq 100": "^NDX",
    "Dólar (DXY)": "DX-Y.NYB",
    "VIX (medo)": "^VIX",
    "Juros 10 anos EUA": "^TNX",
    "Bitcoin": "BTC-USD",
    "Ouro": "GC=F",
}
JANELA_CORRELACAO = 60
TIMEOUT_REDE = 10
HOSTS_PERMITIDOS = (
    "api.alternative.me",
    "fapi.binance.com",
)  # só estes hosts são acessados

# ---------------- Fontes de dados de preço (menor atraso possível)
FONTES_RAPIDAS = True  # False = usa só o Yahoo Finance
HOSTS_DADOS = (
    "api.binance.com",
    "data-api.binance.vision",
    "api.bybit.com",
    "data.alpaca.markets",
)
# quantas barras pedir à Binance/Bybit (a Yahoo limita 5m/15m a ~60 dias; aqui vai além)
BARRAS_CRIPTO = {"1d": 1500, "1h": 6000, "15m": 6000, "5m": 6000}
BARRAS_ZONAS = 2500  # candles diários usados para achar zonas de preço (cripto: ~7 anos na Binance)
# ---------------- Pesquisa (notícias, fundamentos, macro): só estes endereços são acessados
HOSTS_PESQUISA = (
    "news.google.com",
    "www.coindesk.com",
    "cointelegraph.com",
    "decrypt.co",
    "api.coingecko.com",
)
PESQUISA_NO_PARECER = False  # True = notícias e macro entram na pontuação do parecer (só ligue depois de medir)
ARQUIVO_EVENTOS = "eventos.json"

# ---------------- Cache local (SQLite)
CACHE_ATIVO = True
CACHE_TTL_SEG = {
    "5m": 60,  # 1 min
    "15m": 180,  # 3 min
    "1h": 300,  # 5 min
    "1d": 1800,  # 30 min
}

# ---------------- Saída
PASTA_SAIDA = str(
    Path(__file__).resolve().parent / "relatorios"
)  # fica ao lado dos scripts
SALVAR_AUTOMATICO = True  # salva cada análise em relatorios/
GERAR_GRAFICO = True  # gera PNG (precisa de matplotlib)
ABRIR_PAINEL = True  # abre o painel final sozinho ao terminar a análise (app.py)
BARRAS_NO_GRAFICO = 120

# ---------------- Atalhos de ativos: o que você digita -> símbolo do Yahoo Finance
ATALHOS = {
    "BTC": "BTC-USD",
    "BITCOIN": "BTC-USD",
    "ETH": "ETH-USD",
    "ETHEREUM": "ETH-USD",
    "SOL": "SOL-USD",
    "SOLANA": "SOL-USD",
    "XRP": "XRP-USD",
    "BNB": "BNB-USD",
    "DOGE": "DOGE-USD",
    "ES": "ES=F",
    "SP500": "ES=F",
    "S&P500": "ES=F",
    "MES": "MES=F",
    "NQ": "NQ=F",
    "NASDAQ": "NQ=F",
    "MNQ": "MNQ=F",
    "YM": "YM=F",
    "DOW": "YM=F",
    "OURO": "GC=F",
    "GOLD": "GC=F",
    "PETROLEO": "CL=F",
    "PETRÓLEO": "CL=F",
    "OIL": "CL=F",
    "DOLAR": "BRL=X",
    "DÓLAR": "BRL=X",
    "IBOV": "^BVSP",
    "IBOVESPA": "^BVSP",
}

PADRAO_TICKER = re.compile(r"^[A-Z0-9.\-=^]{1,15}$")
PADRAO_B3 = re.compile(r"^[A-Z]{4}\d{1,2}$")

# ---------------- Placar: cada indicador vota (alta +1, baixa -1, neutro 0)
# nome: (peso, categoria)
VOTOS = {
    "Preço vs média 20": (1.0, "tendência"),
    "Preço vs média 50": (1.5, "tendência"),
    "Preço vs média 200": (2.0, "tendência"),
    "EMA 9 vs EMA 21": (1.0, "tendência"),
    "Média 50 vs média 200": (1.5, "tendência"),
    "MACD (histograma)": (1.5, "tendência"),
    "DI+ vs DI- (ADX)": (1.5, "tendência"),
    "RSI (14)": (1.5, "momento"),
    "Estocástico (%K vs %D)": (1.0, "momento"),
    "CCI (20)": (1.0, "momento"),
    "ROC (12)": (1.0, "momento"),
    "MFI (14)": (1.0, "volume"),
    "OBV vs sua média": (1.0, "volume"),
    "Preço vs meio da faixa 20": (1.0, "estrutura"),
}

# ---------------- Site local (servidor.py)
SERVIDOR_HOST = (
    "127.0.0.1"  # só este computador acessa (não mude para 0.0.0.0 sem saber o que faz)
)
SERVIDOR_PORTA = 8000
SITE_BARRAS = 220  # quantas barras o gráfico do site mostra
