# Arquitetura do Sistema — Analisador Pro

Este documento apresenta a arquitetura técnica do **Analisador de Ativos (`analisador_pro`)** baseada fielmente na estrutura real dos módulos Python, modelos Pydantic, cache SQLite e interfaces visuais.

---

## 1. Fluxograma de Arquitetura e Fluxo de Dados

O diagrama abaixo mostra como os dados trafegam desde as 3 interfaces de entrada até a camada de cache, coleta externa, validação, motor de análise técnica e renderização visual.

```mermaid
flowchart TD
    subgraph Entradas["Camada de Entrada e Interfaces"]
        WEB["Site Local (servidor.py + web/)"]
        ST["Dashboard Streamlit (interface.py)"]
        CLI["Terminal / Monitor (app.py + alertas.py)"]
    end

    subgraph Orquestracao["Orquestração e Dados"]
        AT["Resolução de Ativos (ativos.py)"]
        DD["Gerenciador de Dados (dados.py)"]
        CFG["Configurações (config.py)"]
    end

    subgraph Cache["Camada de Cache Local"]
        SQL["SQLite WAL (cache_db.py / cache_cotacoes.sqlite)"]
    end

    subgraph Coleta["Coleta Externa e Validação"]
        FNT["Fontes Rápidas (fontes.py: Binance, Bybit, Alpaca)"]
        YF["Yahoo Finance (yfinance)"]
        VAL["Validação e Saneamento (validacao.py / Pydantic)"]
    end

    subgraph Motor["Motor de Análise Técnica e Contexto"]
        IND["Indicadores (indicadores.py: Médias, IFR, MACD, ADX)"]
        PLC["Placar e Probabilidades (placar.py)"]
        ANA["Análises Avançadas (analises.py: VWAP, Pivôs, Candles, Fib)"]
        ZON["Zonas e Livro de Ordens (zonas.py + visao_binance.py)"]
        MTF["Alinhamento Multitempo (multitempo.py)"]
        CTX["Contexto e Pesquisa (contexto.py + pesquisa.py)"]
        RSK["Gestão de Risco e Parecer (risco.py + parecer.py)"]
        REL["Montagem do Relatório (relatorio.py)"]
    end

    subgraph Saida["Camada de Saída Visual e Persistência"]
        LWC["Gráfico Interativo Dark Mode (Lightweight Charts)"]
        PLY["Gráfico Interativo Plotly (graficos_interativos.py)"]
        PNG["Relatório TXT, CSV e Painel PNG (graficos.py)"]
        DIA["Diário de Operações (diario.py / diario.json)"]
    end

    WEB --> AT
    WEB --> DD
    ST --> AT
    ST --> DD
    CLI --> AT
    CLI --> DD

    CFG -.-> DD
    CFG -.-> SQL
    CFG -.-> RSK

    DD -->|"1. Verifica TTL"| SQL
    SQL -->|"Cache Hit / Fallback"| DD
    DD -->|"2. Cache Miss"| FNT
    FNT -->|"Fallback"| YF
    FNT --> VAL
    YF --> VAL
    VAL -->|"Dados Limpos"| DD
    DD -->|"3. Gravação idempotente (INSERT OR REPLACE)"| SQL

    DD --> REL
    REL --> IND
    REL --> PLC
    REL --> ANA
    REL --> ZON
    REL --> MTF
    REL --> CTX
    IND --> RSK
    PLC --> RSK
    RSK --> REL

    REL -->|"JSON /API"| WEB
    WEB --> LWC
    WEB --> DIA
    REL --> ST
    ST --> PLY
    REL --> CLI
    REL --> PNG
```

**Destaques arquiteturais:**
* **Desacoplamento de interfaces:** `servidor.py`, `interface.py` e `app.py` consomem exatamente o mesmo motor em `dados.py` e `relatorio.py`, garantindo consistência nos cálculos.
* **Proteção contra dados ruins:** qualquer retorno externo (especialmente do `yfinance`) passa por `validacao.py` (modelos Pydantic) e `dados.sanear()` antes de entrar nos cálculos matemáticos.
* **Resiliência offline:** além de acelerar consultas repetidas dentro do TTL (`CACHE_TTL_SEG`), o `cache_db.py` atua como reserva automática caso a rede falhe.

---

## 2. Diagrama de Sequência UML (Fluxo de Análise no Navegador)

Este diagrama detalha a linha do tempo desde o clique do usuário em **Analisar** no navegador até a renderização do gráfico interativo, do Modo Foco e do relatório em abas.

```mermaid
sequenceDiagram
    actor U as Usuário (Navegador)
    participant W as Frontend (web/app.js)
    participant S as Servidor HTTP (servidor.py)
    participant D as Dados (dados.py)
    participant C as Cache SQLite (cache_db.py)
    participant F as Fontes / yfinance
    participant V as Validador (validacao.py)
    participant M as Motor (relatorio.py)

    U->>W: Seleciona ativo, intervalo e clica em Analisar
    W->>S: POST /api/analisar (ticker, data, hora, intervalo)
    S->>D: baixar_dados(ticker, intervalo)
    D->>C: carregar_ohlcv(ticker, intervalo, ttl_seg)

    alt Cache Hit (dentro do TTL)
        C-->>D: DataFrame OHLCV + metadados
    else Cache Miss (expirado ou inexistente)
        C-->>D: None
        D->>F: baixar_preferida() ou _baixar_yahoo()
        F-->>D: Dados brutos (OHLCV)
        D->>V: validar_ohlcv_df(df, minimo_barras)
        V-->>D: DataFrame validado + avisos
        D->>D: ajustar_fuso() + sanear()
        D->>C: salvar_ohlcv(ticker, intervalo, df) [gravação idempotente]
    end

    S->>D: resolver_momento(pedido, df)
    S->>M: montar_relatorio(pedido, df)
    M->>M: Calcula indicadores, placar, zonas, risco e parecer
    M-->>S: Objeto Relatorio (resumo + 25 seções)
    S->>S: graficos_para_site() + frescor.medir()
    S-->>W: Resposta JSON (200 OK)

    W->>W: desenharGrafico() com HUD Dinâmico e Modo Foco
    W->>W: desenharLeituraRapida() + desenharRelatorio() em 4 abas
    W-->>U: Exibe gráfico Dark Mode e painel interativo
```

---

## 3. Diagrama de Classes e Módulos UML

O diagrama abaixo mapeia as principais classes (`Pedido`, `Ativo`, `Relatorio`), os modelos Pydantic de validação (`BarraOHLCV`, `NoticiaYahoo`, `FundamentosYahoo`) e os módulos centrais do sistema.

```mermaid
classDiagram
    class Pedido {
        <<dataclass>>
        +str ticker
        +str intervalo
        +int minutos_atras
        +bool rapido
        +float capital
        +float risco_pct
        +str nome
        +object momento
        +minutos_efetivos() int
        +barras_atras() int
    }

    class Ativo {
        <<dataclass>>
        +str ticker
        +str nome
        +str tipo
        +str bolsa
        +tuple apelidos
    }

    class Relatorio {
        <<dataclass>>
        +Pedido pedido
        +list cabecalho
        +list secoes
        +dict resumo
        +DataFrame d
        +dict caminhos
        +texto() str
    }

    class BarraOHLCV {
        <<BaseModel>>
        +float open
        +float high
        +float low
        +float close
        +float volume
        +validar_finito() float
        +validar_limites_barra() BarraOHLCV
    }

    class NoticiaYahoo {
        <<BaseModel>>
        +str title
        +dict content
        +obter_titulo() str
    }

    class FundamentosYahoo {
        <<BaseModel>>
        +float marketCap
        +float trailingPE
        +float profitMargins
        +float targetMeanPrice
        +limpar_nao_finitos() float
    }

    class CacheSQLite {
        <<module cache_db>>
        +caminho_banco() Path
        +salvar_ohlcv(ticker, intervalo, df) None
        +carregar_ohlcv(ticker, intervalo, ttl_seg, permitir_expirado) DataFrame
        +limpar_cache(ticker) None
    }

    class MotorAnalise {
        <<module relatorio>>
        +montar_relatorio(pedido, df) Relatorio
        +salvar(rel) dict
    }

    class ServidorWeb {
        <<module servidor>>
        +analisar(corpo) tuple
        +montar_resposta(rel) dict
        +graficos_para_site(rel, n) dict
        +rota_diario(rota, corpo) tuple
    }

    Pedido --> Relatorio : origina
    Ativo ..> Pedido : identifica ticker e nome
    BarraOHLCV ..> CacheSQLite : garante dados limpos
    NoticiaYahoo ..> MotorAnalise : valida notícias
    FundamentosYahoo ..> MotorAnalise : valida fundamentos
    CacheSQLite --> MotorAnalise : fornece DataFrame
    MotorAnalise --> Relatorio : constrói
    ServidorWeb --> MotorAnalise : consome e serializa JSON
```
