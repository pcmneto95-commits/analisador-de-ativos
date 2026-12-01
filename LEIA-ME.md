# Analisador de Ativos

Material educativo. Não é recomendação de investimento.

## Instalar (uma vez só)

No terminal do VS Code, dentro desta pasta:

    pip install -r requirements.txt

## Usar

| O que fazer | Comando |
|---|---|
| Análise pelo terminal | `python app.py` |
| Tela no navegador | `streamlit run interface.py` |
| Medir se o placar acerta | `python backtest.py` |
| Rodar os testes | `python -m unittest -v` |

### Buscar por nome ou sigla

No primeiro passo você pode digitar o **nome** ou a **sigla**: `Bitcoin` ou `BTC`, `Apple` ou `AAPL`, `Petrobras` ou `PETR4`, `ouro`, `Nasdaq`. O programa sempre mostra **Nome (SIGLA)** para você confirmar que é o ativo certo, por exemplo `Bitcoin (BTC-USD)`. Se houver mais de um candidato (como `Vale`, que existe na B3 e nos EUA), ele lista as opções numeradas.

A busca usa primeiro um catálogo local (cripto, índices, futuros, moedas, ETFs, ações dos EUA e da B3) e, se não achar, consulta o Yahoo Finance, que cobre bolsas do mundo todo (precisa de internet). Para acrescentar ativos ao catálogo local, edite a lista `CATALOGO` no `ativos.py`.

### Fluxo guiado (recomendado)

Digite só o ativo e o programa pergunta, em ordem:

1. Ativo, por nome ou sigla (ex.: `Bitcoin`, `BTC`, `Apple`, `PETR4`)
2. Dia e mês (ex.: `08/10` ou `08/10/2025`; Enter = hoje)
3. Horário (ex.: `14:30`; Enter = fim do dia, ou agora se for hoje)
4. Intervalo das barras (`1d`, `1h`, `15m`, `5m`; Enter = sugestão)

A análise usa **só o que existia até esse momento**: indicadores, placar, suportes, correlações e calendário. Sentimento (manchetes, funding) só existe em tempo real e não aparece em datas passadas. Digite `cancelar` em qualquer pergunta para voltar ao início.

Limite dos dados gratuitos: `1h` volta cerca de 2 anos, `15m` e `5m` só uns 60 dias. Para datas antigas use `1d`.

### Atalho de uma linha

Dentro do `app.py`, se digitar mais de uma palavra, ele pula as perguntas. Exemplos:

- `BTC` análise diária de Bitcoin
- `NQ 1h` Nasdaq futuro, barras de 1 hora, como estava 1 hora atrás
- `NQ 1h -0h` o mesmo, no momento atual
- `AAPL 15m -2h` como estava 2 horas atrás
- `PETR4 capital=5000 risco=1` define capital e % de risco do plano
- `BTC 1h rapido` só preços, sem internet extra (mais veloz)
- `monitorar BTC 1h cada=5` reanalisa a cada 5 minutos e avisa quando algo muda
- `TESTE 1h` dados de mentira, para testar sem internet
- `ajuda` e `sair`

## Arquivos

| Arquivo | Para que serve |
|---|---|
| `config.py` | Todas as configurações (pesos, capital, risco, atalhos). Edite aqui. |
| `eventos.json` | Calendário de eventos (Fed, CPI, payroll). Adicione os seus. |
| `ativos.py` | Busca por nome ou sigla (catálogo local + Yahoo) |
| `dados.py` | Entrada do usuário, download e qualidade dos dados |
| `indicadores.py` | Cálculo dos indicadores |
| `placar.py` | Placar de alta/baixa/neutra e probabilidade histórica |
| `analises.py` | VWAP, pivôs, estrutura, candles, divergências, Fibonacci, sessões |
| `multitempo.py` | Alinhamento entre 5m, 15m, 1h e 1d |
| `contexto.py` | Calendário, correlações e sentimento (internet) |
| `risco.py` | Stop, alvo, tamanho da posição e cenários |
| `relatorio.py` | Junta tudo no relatório e salva em arquivo |
| `graficos.py` | Gráfico em PNG |
| `alertas.py` | Modo monitor |
| `app.py` / `interface.py` | Terminal / tela |
| `backtest.py` | Backtest e calibração dos pesos |
| `test_analisador.py` | Testes automáticos |

Relatórios, gráficos e o `historico.csv` ficam na pasta `relatorios/`.

## Cuidados

- O placar mede o quanto os indicadores concordam. Só vale o que o `backtest.py` mostrar para o seu ativo.
- Os dados do Yahoo são gratuitos e podem ter atraso. Para operar de verdade, use os dados da corretora.
- As datas do `eventos.json` foram conferidas no Fed e no BLS em outubro/2026 e podem mudar.

## Fontes de dados e atraso

O programa escolhe sozinho a fonte mais rápida (arquivo `fontes.py`), sem você fazer nada:

| Ativo | Fonte usada | Atraso |
|---|---|---|
| Cripto (BTC-USD, ETH-USD...) | Binance -> Binance espelho -> Bybit -> Yahoo | tempo real |
| Ações dos EUA (AAPL...) | Alpaca IEX (só se configurar chaves) -> Yahoo | tempo real (Alpaca) |
| Futuros (NQ=F, ES=F), índices, B3, câmbio | Yahoo Finance | ~10-15 min (não existe fonte grátis melhor) |

O relatório mostra a fonte usada na seção "Qualidade dos dados".

Para medir o atraso na sua internet: `python testar_fontes.py`

Alpaca (opcional): crie conta grátis em alpaca.markets, gere as chaves da API de dados e, no PowerShell:
    $env:ALPACA_KEY="sua_chave"; $env:ALPACA_SECRET="seu_segredo"
    python app.py
Obs.: o plano grátis usa a bolsa IEX, então o VOLUME é só de uma parte do mercado (preço em tempo real, volume parcial).

Para desligar as fontes rápidas e usar só o Yahoo: `FONTES_RAPIDAS = False` em `config.py`.

## Backtest de 5 minutos a favor da tendência do dia

`python backtest_5m.py` (digite só o ativo, ex.: BTC). Cada operação dura 1 barra de 5 min e só é
feita no sentido da tendência do dia (regime diário + preço vs VWAP do dia + preço vs abertura do dia).
Mostra 5 variantes, o acerto com intervalo de confiança, o acaso, o bruto e o líquido com 3 níveis de
custo (0,02% / 0,08% / 0,20%), e separa os dados em duas metades para ver se o resultado se repete.

## Backtest "1ª hora observa, depois opera" (backtest_abertura.py)

`python backtest_abertura.py` (ex.: BTC, ETH, SOL; `BTC 13` = abertura às 13h UTC).
A 1ª hora do dia não opera: só lê a direção. Ao fim dela confere o regime diário e o sentimento
(Medo e Ganância + funding da Binance) e, só então, entra no sentido da 1ª hora (no máximo 1 operação por dia).
Saídas comparadas: 1h, 4h, 12h, fim do dia e SAÍDA POR VOLUME CONTRÁRIO (fica na operação até aparecer uma
barra de volume >= 2x a média das 24 barras anteriores fechando contra a posição; sai na abertura da barra
seguinte; se não aparecer, sai no fim do dia). Usa ~4,5 anos de barras de 1 h.
A combinação principal é V3 + volume contrário (a ideia completa); as outras servem de comparação.
Os parâmetros ficam no topo do arquivo (VOLUME_X, VOLUME_JANELA).

## Conferir se o programa bate com o mercado real (conferir_mercado.py)

`python conferir_mercado.py` (ex.: BTC 15m, ETH 1h). Faz três conferências:
1. Dados: compara os preços de Binance, Bybit e Yahoo barra a barra (BATE / NÃO BATE).
2. Cartão de conferência: valores da última barra fechada (preço, RSI, MACD, ADX, VWAP...) para você comparar
   com o mesmo candle no TradingView.
3. Probabilidades: no histórico, em cada faixa do placar, quantas vezes o preço realmente subiu
   (se o placar "separa" altista de baixista ou não).

## Painel final, ferramentas de tendência e parecer final (novo)

Toda análise agora termina com três coisas:
1. **Quadro "Ferramentas de medição de tendência"** (seção 4): médias, MACD, ADX/DI, Aroon, regressão linear,
   Supertrend, SAR parabólico, Ichimoku, VWAP, estrutura e alinhamento dos intervalos, cada uma votando alta,
   baixa ou neutro, e o **índice de tendência de -100 a +100**. É informativo: não altera o placar nem os backtests.
2. **Parecer final** (seção 21): diz o lado mais favorecido (COMPRA, VENDA ou AGUARDAR), a confiança, os fatores
   a favor e contra, o que reduz a confiança, referências de entrada/stop/alvo, onde a leitura deixa de valer e a
   saída por volume contrário. A confiança é limitada quando, no histórico daquele ativo/intervalo, o placar não
   separou subidas de quedas.
3. **Painel final** (imagem `..._painel.png`, abre sozinha no `app.py`): termômetro de para onde o mercado pende,
   placar alta x baixa x neutra, ferramentas de tendência, alinhamento dos intervalos, fatores do parecer e conclusão.
   Para não abrir sozinho: `ABRIR_PAINEL = False` em `config.py`.

O `historico.csv` ganhou as colunas indice_tendencia, lado_favorecido e confianca (o arquivo antigo é guardado
como historico_antigo_AAAAMMDD_HHMMSS.csv).


## Visão do gráfico estilo Binance (novo)
Seção nova do relatório ("VISÃO DO GRÁFICO") que mostra os mesmos números da tela da Binance, para você
comparar lado a lado e acompanhar os gatilhos. Nada do que existia foi removido.

- **Barra analisada:** Abertura, Máximo, Mínimo, Fechamento, VARIAÇÃO (fechamento sobre abertura) e
  AMPLITUDE ((máx - mín) / mín), com os mesmos nomes e o formato brasileiro (2.534,50) da Binance.
- **Médias MA(7), MA(25), MA(99)** e **volume com MA(5) e MA(10)**, como no gráfico da Binance.
- **Gatilhos** (últimas 3 barras fechadas): cruzamento MA(7) x MA(25), preço cruzando MA(25) e MA(99),
  rompimento da máxima/mínima das 20 barras, volume 2x acima da média.
- **Contexto:** alinhamento das médias, preço vs cada média, inclinação, esticado da MA(25), forma da barra.
- **Níveis para ficar de olho:** preço de compra/venda por rompimento e as médias como suporte/resistência.
- **Ao vivo (só cripto, só em tempo real):** barra em formação com tempo até fechar, 24h, livro de ordens
  (desequilíbrio compra x venda e maiores paredes), últimos 500 trades (compradores x vendedores a mercado).
- **Fluxo da barra** (% de compras agressivas e volume em USDT) também vale para datas passadas.

Para o preço bater com a tela: use o mesmo par (ETH-USD = ETH/USDT) e o mesmo intervalo (15m). A análise usa
só barras FECHADAS; a Binance desenha a barra em formação, por isso MA e volume na tela diferem um pouco até
a barra fechar (a seção ao vivo mostra também os valores com a barra em formação). O gráfico PNG agora tem
MA(7), MA(25) e MA(99) nas cores da Binance. Tudo é informativo: não altera o placar, o parecer nem os backtests.

## Site local (novo): a mesma análise numa tela fácil de ler
O site é só a "tela": todos os cálculos continuam no Python que você já tem (nada foi trocado).

1. No terminal, dentro da pasta com o `app.py`, rode: `python servidor.py`
2. O navegador abre sozinho em `http://127.0.0.1:8000` (se não abrir, copie esse endereço).
3. Escolha o ativo (digite e clique na sugestão), o dia, o horário (vazio = agora) e o intervalo, e clique em **Analisar**.
4. Para parar: `Ctrl+C` no terminal.

O que a tela mostra: parecer em letras grandes (COMPRA, VENDA ou AGUARDAR) com a confiança, medidor de tendência
de -100 a +100, placar de alta x baixa, gráfico de candles com MA(7), MA(25), MA(99), volume e linhas de gatilho/stop/alvo,
gatilhos, pressão ao vivo (livro e trades, só cripto), plano de risco, o que pesou no parecer, alinhamento dos
intervalos, ferramentas de tendência e o relatório completo em seções que abrem ao clicar.

Segurança e limites: só este computador acessa o site (`SERVIDOR_HOST` em `config.py`); não mude para `0.0.0.0`.
Não precisa instalar nada novo. O gráfico usa a biblioteca Lightweight Charts (Apache 2.0, já incluída em `web/vendor`,
funciona sem internet). A porta pode ser trocada em `SERVIDOR_PORTA`. O site não envia ordens.

## Zonas de preço e ordens abertas (novo)
Seção 7 do relatório ("ZONAS DE PREÇO QUE JÁ IMPORTARAM E ORDENS ABERTAS") e faixas marcadas direto no gráfico do site.

- **Zonas históricas** (qualquer ativo): preços onde o mercado virou várias vezes, achados no histórico DIÁRIO (cripto: até
  ~7 anos da Binance; outros ativos: Yahoo). Para cada zona: tipo (suporte ou resistência), faixa de preço, número de toques,
  o que o preço fez nos 5 dias seguintes (subiu, caiu ou ficou lateral; rejeitou a zona ou a rompeu), mês/ano da última
  reação e o dinheiro NEGOCIADO naquela faixa (volume x preço, e % do total do período).
- **Alertas de proximidade:** o resumo e o site avisam quando o preço está perto (meio ATR diário) ou dentro de uma zona.
- **Paredes ao vivo** (só cripto, só em tempo real): as faixas de 0,1% com mais dinheiro em ordens abertas no livro da Binance,
  até 5% do preço. Em data passada elas não aparecem.
- **Limites honestos:** não existe histórico público de ordens abertas nem mapa de liquidações gratuito. O "negociado na
  faixa" é uma pista de onde houve interesse, não ordens abertas nem valor de mercado. Poucos toques = pouca confiança
  (o programa marca "amostra pequena"). Só usa barras diárias já fechadas no momento analisado (sem olhar o futuro).
- Configuração: `BARRAS_ZONAS` em `config.py` (quantos dias de histórico usar).

## Pesquisa: notícias, eventos e o que pode mover o mercado (novo)
Seção 15 do relatório e um bloco no site. Responde: "o que está acontecendo com este ativo e o que poderia empurrar o preço para cima ou para baixo?"

- **Notícias** (Google Notícias em português e inglês + CoinDesk, Cointelegraph e Decrypt para cripto): as manchetes dos
  últimos dias com tom positivo/negativo/neutro (as mais recentes pesam mais) e os TEMAS detectados (juros, inflação, regulação,
  ETF, segurança, geopolítica, rede, oferta/desbloqueios, instituições, alavancagem, balanços).
- **Cenários:** para cada tema que aparece, o que costuma empurrar o preço para ALTA e para BAIXA (geral, não é previsão).
- **Próximos eventos** do `eventos.json` (14 dias) com o que observar em cada um. Edite o arquivo para acrescentar Copom, IPCA etc.
- **Fundamentos:** cripto = CoinGecko (valor de mercado, ranking, distância da máxima histórica, variação 7 e 30 dias);
  ações = Yahoo (P/L, margem, crescimento, dívida, preço-alvo dos analistas).
- **Ambiente macro:** VIX, dólar, juros de 10 anos e S&P 500 em 5 dias, resumidos em favorável, neutro ou desfavorável a ativos de risco.
- **Confira na mão:** itens que o programa não verifica sozinho (desbloqueio de tokens, fluxo de ETFs, liquidações, comunicados).

**Honestidade:** os backtests mostraram que nem o placar técnico vence o acaso, e não existe histórico de notícias para medir se esta
pesquisa melhora o acerto. Por isso ela é CONTEXTO: fica FORA da pontuação do parecer. Para testar, ligue
`PESQUISA_NO_PARECER = True` em `config.py` (e compare no diário/backtests antes de confiar). A leitura de tom é por palavras-chave
(ignora ironia e negações): leia as manchetes de verdade. Só funciona em tempo real (não em data passada nem no modo rápido).
Só acessa os endereços de `HOSTS_PESQUISA` em `config.py`; links das manchetes só aparecem se forem https.

## Diário de operações e como testar no mercado de verdade (novo)

O site tem a aba **Diário de operações**. Ela registra cada operação do treino e calcula, no seu computador
(arquivo `relatorios/diario.json`), o que realmente importa: taxa de acerto com intervalo de confiança, resultado em **R**
(1R = o que você arriscava no stop), fator de lucro, maior sequência de perdas, curva de resultado e se o parecer ajudou.
Não envia ordem nenhuma: você opera na conta demo da corretora e anota aqui.

Rotina de teste (conta demo, mercado ao vivo, com internet):
1. `python servidor.py` e abra http://127.0.0.1:8000
2. Abra a conta demo da corretora ao lado (Binance Spot Testnet ou a plataforma que você escolheu).
3. No site: ativo, dia de hoje, horário vazio (= agora) e o mesmo intervalo do gráfico da corretora. Clique em Analisar.
4. Confira se preço, médias MA(7/25/99) e volume batem com a tela da corretora. Se não baterem, anote e me mande o print.
5. Se for operar: defina entrada, stop e alvo ANTES. Clique em "Registrar no diário" (preenche com o parecer da hora) e confira os campos.
6. Faça a operação na conta demo com o MESMO stop e alvo.
7. Ao sair, feche a operação no diário com o preço real de saída e o motivo (alvo, stop ou manual).
8. Repita com disciplina. Opere também quando o parecer disser AGUARDAR? Só se quiser medir isso: o diário separa os grupos.
9. Só interprete com 50 operações fechadas ou mais. Antes disso o intervalo de confiança é largo demais.
10. Critério para pensar em dinheiro real: R médio positivo e estável depois de custos, em 50 a 100 operações, e queda máxima que você aguenta.

Cuidados: resultado em demo costuma ser melhor que em conta real (sem derrapagem, sem emoção, execução perfeita).
Os backtests anteriores com indicadores clássicos não mostraram vantagem estatística; o diário existe para você medir isso com os seus dados.

### Ajuste de 21/10: gráfico mais limpo
- Zonas de preço têm no máximo 2% de largura (`LARGURA_MAX_PCT` em `zonas.py`), para não cobrirem o gráfico todo.
- Paredes de ordens abertas: todas as linhas aparecem, mas só as 2 maiores de cada lado ganham etiqueta; a lista completa está na tabela abaixo do gráfico.

### Visual novo (30/10): tema claro e limpo
O site agora abre num tema claro (cartões brancos, abas e botões em pílula, azul de destaque). O visual escuro de antes continua no botão **Tema escuro / Tema claro** no topo, e a escolha fica salva no navegador. Nenhuma função foi removida: só as cores e o formato dos cartões mudaram (arquivos `web/estilo.css`, `web/tema.js` e as cores do gráfico em `web/app.js`).

### Painel interativo (31/10): gráficos logo abaixo do gráfico principal
Abaixo do gráfico principal há um painel no estilo do MSN Dinheiro: à esquerda uma lista de tópicos (visão geral, intervalos, gatilhos, zonas, fluxo ao vivo, plano de risco, pesquisa e ferramentas), cada um com um resumo e bolinhas coloridas (verde = aponta alta, vermelho = baixa, amarelo = neutro, vazia = sem dado). À direita aparece o gráfico do tópico escolhido:
- Visão geral: medidor em 5 faixas com ponteiro animado, barras do que pesou no parecer e barra do placar.
- Intervalos: barra empilhada alta/neutra/baixa por intervalo, com o ADX.
- Gatilhos e médias: gatilhos ativos, contexto das médias e régua dos níveis de rompimento.
- Zonas: escada de preços com as zonas e as paredes de ordens, e como o preço reagiu depois de cada toque. Clique numa zona para destacá-la.
- Fluxo ao vivo: rosquinhas de livro de ordens, trades e barra em formação (cripto, tempo real).
- Plano de risco: régua stop, entrada e alvo, com perda e ganho aproximados.
- Pesquisa: tom das manchetes, temas mais citados e ambiente macro.
- Ferramentas: um quadradinho por ferramenta de tendência.
Passe o mouse (ou use Tab) nos gráficos para ver os detalhes. Use as setas do teclado para trocar de tópico. O botão "Ver cartão completo abaixo" leva ao cartão detalhado de sempre, que continua na página.

### Proteções contra dado ruim e erros (31/10, revisão geral)
- Os dados passam por uma limpeza automática antes de qualquer cálculo (`dados.sanear`): reordena as datas, tira datas repetidas, descarta barras com preço vazio, zero, negativo ou infinito, e remove pavios absurdos (mais de 2x o preço, tick errado). Tudo o que for corrigido aparece como aviso na seção "Qualidade dos dados" do relatório.
- Se a porta 8000 estiver ocupada (servidor antigo ainda aberto), o servidor usa a próxima livre e avisa no terminal.
- O diário nunca perde o histórico: se o `diario.json` estiver corrompido ou com entradas incompletas, uma cópia `diario.*.bak` é guardada na pasta `relatorios` antes de seguir.
- O site responde com mensagem clara (e não erro 500) para data como número ou anterior a 2000.

## Frescor dos dados (atraso)
Logo abaixo do título do resultado aparece uma linha com: etiqueta (Tempo real / Com atraso / Sem dados novos),
horário do último dado (Brasília), atraso em minutos, preço do último minuto e se a barra ainda está em formação.
Quando há atraso, mostra também quanto o preço costuma variar nesse tempo (mediana e 9 em 10 vezes).
Como mede: baixa as barras de 1 minuto da mesma fonte e compara a última com o relógio (arquivo `frescor.py`).
Não aparece em análises de momento passado nem no ativo TESTE. Se a medição falhar, o resto da análise segue normal.

## Gráfico limpo + mini-gráficos
O gráfico principal mostra só candles, médias, linhas de gatilho/stop/alvo e as zonas como faixas leves (sem texto em cima).
Abaixo dele ficam mini-gráficos alinhados no mesmo tempo (zoom e arraste movem todos; o cursor acompanha):
- **Volume** (com média de 10), **IFR** (7 períodos em laranja e 14 em azul, linhas de 30 e 70) e **Gatilhos**.
- Gatilho de compra = a barra fechou acima da máxima das 20 barras anteriores; de venda = fechou abaixo da mínima.
  O título mostra quantos houve e quantos andaram a favor em 5 barras (é só contagem do passado, não garantia).
- Os botões acima do gráfico (Volume, IFR, Gatilhos, Etiquetas das zonas) ligam e desligam cada parte; a escolha fica salva no navegador.
  O texto das zonas continua na lista de zonas abaixo e pode ser mostrado no gráfico pelo botão "Etiquetas das zonas".
