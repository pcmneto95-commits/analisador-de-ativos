# Analisador Pro — Análise Técnica e Apoio à Decisão

![Python](https://img.shields.io/badge/Python-3.13%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Servidor Web](https://img.shields.io/badge/Web_Local-HTTP_%2B_Lightweight_Charts-0ECB81?style=for-the-badge)
![Streamlit](https://img.shields.io/badge/Streamlit-Plotly_Interativo-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Cache_Local-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-Valida%C3%A7%C3%A3o_de_Dados-E92063?style=for-the-badge&logo=pydantic&logoColor=white)
![Ruff](https://img.shields.io/badge/Ruff-Lint_%26_Format-D7FF64?style=for-the-badge&logo=ruff&logoColor=black)

> [!IMPORTANT]
> **Aviso Legal:** Este projeto tem finalidade estritamente educativa e de apoio à decisão. Ele **não** envia ordens para corretoras e **não** constitui recomendação de investimento.

---

## O problema que o sistema resolve

Analisar ativos financeiros (criptomoedas, ações dos EUA, ações da B3, índices e futuros) costuma exigir múltiplas abas abertas para cruzar médias móveis, osciladores, suportes/resistências, notícias e gestão de risco — além de sofrer com lentidão de APIs gratuitas e gráficos visualmente poluídos.

O **Analisador Pro** centraliza todo esse fluxo em um único motor em Python com foco em **clareza visual, velocidade e confiabilidade dos dados**:

* **Gráfico Dark Mode Interativo (Lightweight Charts & Plotly):**
  * **HUD Dinâmico** no canto superior esquerdo exibindo em tempo real (`subscribeCrosshairMove`) Abertura, Máxima, Mínima, Fechamento, Variação % e valores de `MA(7)`, `MA(25)` e `MA(99)`.
  * **Modo Foco:** exibe apenas a resistência mais próxima acima e o suporte mais próximo abaixo do preço (opacidade suave de 8%) e os 2 níveis mais relevantes do livro de ordens, com botão para expandir todas as zonas quando necessário.
  * **Seletor de Cenário (`Compra` / `Venda` / `Ocultar Gatilhos`)** e bloco de **Leitura Rápida do Mercado** abaixo do gráfico explicando tendência, distância até o gatilho e relação Risco/Retorno em português simples.
* **Relatório Completo Modernizado (4 Abas):** as 25 seções técnicas foram organizadas em mini-cards responsivos, badges coloridos de status, barras proporcionais de placar, medidor de tendência (`-100 a +100`), busca rápida de indicadores e botão **Copiar resumo**.
* **Cache Local em SQLite (`WAL`):** armazena históricos OHLCV já baixados em `relatorios/cache_cotacoes.sqlite` com expiração configurável por intervalo (`5m`, `15m`, `1h`, `1d`) e fallback automático em caso de falha de rede.
* **Validação Estrita com Pydantic:** protege o sistema contra retornos vazios, `NaN`, valores infinitos, colunas ausentes ou preços inconsistentes vindos do `yfinance`.
* **Diário de Operações e Backtests:** registro local de operações em conta demo (métricas em **R**, fator de lucro e taxa de acerto) e scripts de backtest sem *look-ahead bias*.

---

## Arquitetura do Sistema

```mermaid
flowchart TD
    subgraph Entradas["Camada de Entrada"]
        WEB["Site Local (servidor.py + web/)"]
        ST["Streamlit (interface.py + Plotly)"]
        CLI["Terminal / Monitor (app.py)"]
    end

    subgraph Nucleo["Dados, Cache e Validação"]
        DD["dados.py"]
        SQL["Cache SQLite (cache_db.py)"]
        VAL["Validação Pydantic (validacao.py)"]
        EXT["Binance / Bybit / Alpaca / yfinance"]
    end

    subgraph Motor["Motor de Análise"]
        REL["relatorio.py + indicadores + zonas + risco + parecer"]
    end

    WEB --> DD
    ST --> DD
    CLI --> DD
    DD <-->|"TTL / Reserva Offline"| SQL
    DD --> EXT --> VAL --> DD
    DD --> REL
    REL --> WEB
    REL --> ST
    REL --> CLI
```

Para ver os diagramas detalhados de **Arquitetura**, **Sequência UML** e **Classes/Módulos UML**, acesse [ARQUITETURA.md](./ARQUITETURA.md).

---

## Estrutura de Pastas

```text
analisador_pro/
├── app.py                     # Interface de terminal (fluxo guiado, atalhos e monitor)
├── servidor.py                # Servidor HTTP local para a interface web moderna
├── interface.py               # Dashboard interativo em Streamlit + Plotly
├── config.py                  # Configurações globais (intervalos, pesos, risco, cache TTL)
├── dados.py                   # Orquestração de download, saneamento e corte temporal
├── cache_db.py                # Cache local em SQLite (WAL) para séries OHLCV
├── validacao.py               # Modelos Pydantic (BarraOHLCV, NoticiaYahoo, FundamentosYahoo)
├── fontes.py                  # Coleta de alta velocidade (Binance, Bybit, Alpaca)
├── frescor.py                 # Medição de atraso em minutos da cotação
├── ativos.py                  # Catálogo local + busca no Yahoo Finance
├── indicadores.py             # Médias, IFR/RSI, MACD, ADX, Estocástico, CCI, OBV, MFI
├── placar.py                  # Placar ponderado (alta / baixa / neutra)
├── analises.py                # VWAP, pivôs, estrutura, candles, divergências e Fibonacci
├── tendencia.py               # Quadro de ferramentas de medição de tendência (-100 a +100)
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
├── diario.py                  # Persistência e métricas do diário de operações
├── alertas.py                 # Monitoramento periódico no terminal
├── backtest.py                # Backtest e calibração de pesos do placar
├── backtest_5m.py             # Backtest intradiário de 5 minutos a favor da tendência
├── backtest_abertura.py       # Backtest da estratégia de abertura + volume contrário
├── test_analisador.py         # Suíte de testes unitários e de integração
├── eventos.json               # Calendário de eventos macroeconômicos
├── requirements.txt           # Dependências Python do projeto
├── ARQUITETURA.md             # Documentação técnica e diagramas UML em Mermaid
├── .streamlit/config.toml     # Tema Dark Mode padrão para o Streamlit
└── web/                       # Frontend da interface web local (HTML, CSS, JS, Lightweight Charts)
```

---

## Como Instalar e Rodar Localmente

### 1. Pré-requisitos
* **Python 3.11+** instalado (testado em Python 3.13).

### 2. Instalação
Clone o repositório, entre na pasta do projeto e instale as dependências:

```bash
pip install -r requirements.txt
```

### 3. Executar a aplicação

Escolha uma das 3 interfaces disponíveis:

* **Site Local Moderno (Recomendado — Lightweight Charts + Dark Mode):**
  ```bash
  python servidor.py
  ```
  Acesse no navegador: `http://127.0.0.1:8000`

* **Dashboard Streamlit (Plotly Interativo):**
  ```bash
  streamlit run interface.py
  ```

* **Terminal (Modo Guiado ou Atalhos):**
  ```bash
  python app.py
  ```
  > Dica: para testar sem internet, utilize o ativo sintético `TESTE` (ex.: `TESTE 1h`).

### 4. Qualidade de Código e Testes

```bash
# Formatar e verificar lint com Ruff
ruff format --check .
ruff check --ignore BLE001,S110,S112 .

# Rodar a suíte de testes
python -m unittest -v
```
