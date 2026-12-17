# Analisador Pro — Análise Técnica e Apoio à Decisão

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Servidor Web](https://img.shields.io/badge/Web_Local-HTTP_%2B_Lightweight_Charts-0ECB81?style=for-the-badge)
![Streamlit](https://img.shields.io/badge/Streamlit-Plotly_Interativo-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Cache_Local-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-Valida%C3%A7%C3%A3o_de_Dados-E92063?style=for-the-badge&logo=pydantic&logoColor=white)
![Ruff](https://img.shields.io/badge/Ruff-Lint_%26_Format-D7FF64?style=for-the-badge&logo=ruff&logoColor=black)

> [!IMPORTANT]
> **Aviso Legal:** Este projeto tem finalidade estritamente educativa e de apoio à decisão. Ele **não** envia ordens para corretoras, **não** utiliza APIs externas de IA generativa e **não** constitui recomendação de investimento.

---

## Visão Geral e Funcionalidades

Analisar ativos financeiros (criptomoedas, ações dos EUA, ações da B3, índices, câmbio e futuros) normalmente exige cruzar múltiplos gráficos, osciladores, suportes/resistências, notícias e gestão de risco. O **Analisador Pro** centraliza esse fluxo em um motor único em Python com execução 100% local:

* **Três Interfaces Integradas sobre o Mesmo Motor:**
  * **Site Local (`servidor.py` + `web/`):** interface HTTP local (`127.0.0.1`) com **Lightweight Charts**, tema claro/escuro, **HUD Dinâmico** (`OHLCV` e `MA(7)`, `MA(25)`, `MA(99)`), **Modo Foco** nas zonas de preço e livro de ordens, seletor de cenários (`Compra` / `Venda` / `Ocultar Gatilhos`), painel interativo por tópicos, relatório em 4 abas com busca e **Diário de Operações**.
  * **Dashboard Streamlit (`interface.py` + `graficos_interativos.py`):** gráficos interativos de candlesticks e volume em Dark Mode com **Plotly**, linhas de entrada/stop/alvo e visualização do `historico.csv`.
  * **Terminal / Monitor (`app.py` + `alertas.py` + `graficos.py`):** fluxo guiado ou por atalhos de linha única, monitoramento periódico e exportação de relatório `.txt`, gráficos `.png` e painel-resumo (`matplotlib`).
* **Motor de Análise Técnica em 25 Seções (`relatorio.py`):**
  * Cálculo de médias, IFR/RSI, MACD, ADX/DI, Estocástico, CCI, OBV, MFI, Supertrend, SAR parabólico, Ichimoku, Aroon, VWAP, pivôs, estrutura de mercado, padrões de candle, divergências, Fibonacci, alinhamento multitempo (`5m`, `15m`, `1h`, `1d`), zonas históricas de suporte/resistência, fluxo estilo Binance, correlações, sentimento, pesquisa RSS/CoinGecko, probabilidade histórica, plano de risco (ATR) e parecer final (`COMPRA`, `VENDA` ou `AGUARDAR`).
* **Cache Local em SQLite WAL (`cache_db.py`):**
  * Armazena históricos OHLCV em `relatorios/cache_cotacoes.sqlite` com TTL configurável por intervalo (`5m`: 60s, `15m`: 180s, `1h`: 300s, `1d`: 1800s), gravação **idempotente** por chave primária `(ticker, intervalo, ts)` / `(ticker, intervalo)` via `INSERT OR REPLACE` e reserva automática (*fallback* offline) quando a rede falha.
* **Validação Estrita com Pydantic (`validacao.py`):**
  * Modelos `BarraOHLCV`, `NoticiaYahoo` e `FundamentosYahoo` protegem os cálculos contra retornos vazios, valores `NaN`/infinitos, colunas ausentes e inconsistências entre máxima e mínima.
* **Diário de Operações e Backtests sem *Look-Ahead Bias*:**
  * `diario.py` registra operações em `relatorios/diario.json` com escrita atômica (`.tmp` + `os.replace`), backup automático (`.bak`) em caso de corrupção e cálculo de métricas em **R** e fator de lucro.
  * Scripts `backtest.py`, `backtest_5m.py`, `backtest_abertura.py` e `conferir_mercado.py` avaliam a eficácia histórica dos sinais.

---

## Arquitetura e Fluxo de Dados

```mermaid
flowchart TD
    subgraph Entradas["Camada de Entrada (3 Interfaces)"]
        WEB["Site Local (servidor.py + web/)"]
        ST["Dashboard Streamlit (interface.py + Plotly)"]
        CLI["Terminal / Monitor (app.py + alertas.py)"]
    end

    subgraph Nucleo["Dados, Cache Idempotente e Validação"]
        DD["Orquestração e Saneamento (dados.py)"]
        SQL["Cache SQLite WAL (cache_db.py)"]
        VAL["Validação Pydantic (validacao.py)"]
        EXT["Fontes: Binance / Bybit / Alpaca / yfinance"]
    end

    subgraph Motor["Motor de Análise (25 Seções)"]
        REL["relatorio.py + indicadores + placar + zonas + risco + parecer"]
    end

    subgraph Saida["Saídas Visuais e Persistência Local"]
        OUT["Lightweight Charts / Plotly / PNG / TXT / CSV / diario.json"]
    end

    WEB --> DD
    ST --> DD
    CLI --> DD
    DD -->|"1. Verifica TTL (5m..1d)"| SQL
    SQL -->|"Cache Hit / Fallback Offline"| DD
    DD -->|"2. Cache Miss"| EXT
    EXT -->|"Dados brutos"| VAL
    VAL -->|"OHLCV limpo"| DD
    DD -->|"3. Gravação idempotente (INSERT OR REPLACE)"| SQL
    DD --> REL
    REL --> OUT
```

Para os diagramas detalhados de **Arquitetura**, **Sequência UML** e **Classes/Módulos UML**, consulte [ARQUITETURA.md](./ARQUITETURA.md). Para o guia detalhado de uso de cada comando e backtest, consulte [LEIA-ME.md](./LEIA-ME.md).

---

## Estrutura do Projeto

```text
analisador_pro/
├── app.py                     # Interface de terminal (fluxo guiado, atalhos e monitor)
├── servidor.py                # Servidor HTTP local (127.0.0.1) para a interface web
├── interface.py               # Dashboard interativo em Streamlit + Plotly
├── config.py                  # Configurações globais (intervalos, pesos, risco, cache TTL)
├── dados.py                   # Orquestração de download, saneamento e corte temporal
├── cache_db.py                # Cache local em SQLite (WAL) idempotente para séries OHLCV
├── validacao.py               # Modelos Pydantic (BarraOHLCV, NoticiaYahoo, FundamentosYahoo)
├── fontes.py                  # Coleta rápida (Binance, Bybit, Alpaca) com fallback Yahoo
├── frescor.py                 # Medição de atraso em minutos da última barra
├── ativos.py                  # Catálogo local + resolução de tickers no Yahoo Finance
├── indicadores.py             # Médias, IFR/RSI, MACD, ADX, Estocástico, CCI, OBV, MFI
├── placar.py                  # Placar ponderado (alta / baixa / neutra) e probabilidade
├── analises.py                # VWAP, pivôs, estrutura, candles, divergências e Fibonacci
├── leitura.py                 # Classificação de osciladores e regime de oscilação
├── tendencia.py               # Quadro de ferramentas de tendência (-100 a +100)
├── zonas.py                   # Zonas históricas de suporte/resistência e paredes do livro
├── visao_binance.py           # Médias MA(7/25/99), gatilhos de rompimento e fluxo ao vivo
├── multitempo.py              # Alinhamento entre 5m, 15m, 1h e 1d
├── contexto.py                # Calendário econômico, correlações e sentimento
├── pesquisa.py                # Notícias RSS, CoinGecko, fundamentos e ambiente macro
├── risco.py                   # Cálculo de stop, alvo, tamanho de posição e cenários
├── parecer.py                 # Síntese final (COMPRA / VENDA / AGUARDAR) e confiança
├── relatorio.py               # Consolidação das 25 seções e exportação (.txt / .csv)
├── graficos.py                # Geração de gráficos e painel estático (matplotlib)
├── graficos_interativos.py    # Gráficos interativos de candlesticks em Dark Mode (Plotly)
├── diario.py                  # Persistência atômica e métricas em R do diário
├── alertas.py                 # Monitoramento periódico no terminal
├── backtest.py                # Backtest e calibração de pesos do placar
├── backtest_5m.py             # Backtest intradiário de 5 minutos a favor da tendência
├── backtest_abertura.py       # Backtest da estratégia de abertura + volume contrário
├── conferir_mercado.py        # Conferência de fontes, indicadores e calibração
├── testar_fontes.py           # Diagnóstico de latência e atraso das fontes de dados
├── test_analisador.py         # Suíte de testes unitários e de integração (unittest)
├── eventos.json               # Calendário de eventos macroeconômicos
├── requirements.txt           # Dependências Python do projeto
├── .gitignore                 # Ignora cache SQLite, relatórios, __pycache__ e .env*
├── .streamlit/config.toml     # Tema Dark Mode padrão para o Streamlit
├── ARQUITETURA.md             # Documentação técnica e diagramas UML em Mermaid
├── LEIA-ME.md                 # Guia completo de uso, atalhos e backtests
└── web/                       # Frontend local (HTML, CSS, JS, Lightweight Charts)
```

---

## Como Instalar e Executar Localmente

### 1. Pré-requisitos
* **Python 3.11+** instalado (testado em Python 3.13).

### 2. Instalação
Entre na pasta do projeto (`analisador_pro/`) e instale as dependências:

```bash
pip install -r requirements.txt
```

### 3. Executar uma das 3 interfaces

* **Site Local (Recomendado — Lightweight Charts + Diário + Abas):**
  ```bash
  python servidor.py
  ```
  Acesse no navegador: `http://127.0.0.1:8000` (vinculado estritamente ao `localhost`).

* **Dashboard Streamlit (Plotly Dark Mode Interativo):**
  ```bash
  streamlit run interface.py
  ```

* **Terminal (Fluxo Guiado, Atalhos e Monitor):**
  ```bash
  python app.py
  ```
  > Dica: para testar offline com dados sintéticos, utilize o ativo `TESTE` (ex.: `TESTE 1h`).

### 4. Backtests e Conferência
```bash
python backtest.py
python backtest_5m.py
python backtest_abertura.py
python conferir_mercado.py
```

---

## Qualidade de Código, Segurança e Testes

```bash
# Compilação de sintaxe Python
python -m compileall -q .

# Formatação e lint com Ruff
ruff format --check .
ruff check --ignore BLE001,S110,S112 .

# Suíte de testes automatizados (sem necessidade de internet)
python -m unittest -v
```

> [!NOTE]
> Em ambientes Windows ou execuções sandboxed com permissão de reuso de socket (`SO_REUSEADDR`), o teste `TestRobustez.test_porta_ocupada_usa_a_proxima` pode falhar pontualmente por permitir o bind simultâneo na mesma porta (`120/121` testes aprovados nesse cenário).
>
> **Segurança:** o projeto não exige chaves de API de terceiros para rodar localmente (a chave opcional da Alpaca via variáveis de ambiente é restrita a ações dos EUA). Arquivos locais como `.env`, `.env.*`, `*.sqlite*` e `relatorios/` estão protegidos pelo `.gitignore`.
