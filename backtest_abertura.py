"""
backtest_abertura.py - "Primeira hora observa, depois opera a favor do dia".

Regra do teste (uma operação por dia, no máximo):
  1) A 1ª HORA do dia NÃO opera. Só serve para ler a direção (fechamento vs abertura da hora).
  2) Ao fim da 1ª hora, confere o REGIME (tendência dos dias anteriores) e o SENTIMENTO
     (Medo e Ganância subindo ou caindo + funding das perpétuas da Binance).
  3) Só então entra, NO SENTIDO da 1ª hora. Saídas comparadas:
       - prazo fixo (1h, 4h, 12h ou fim do dia), e
       - SAÍDA POR VOLUME CONTRÁRIO (a sua ideia): fica na operação enquanto a tendência segue e
         sai quando aparece uma barra de volume forte CONTRA a posição (volume >= 2x a média das
         24 barras anteriores e a barra fecha contra a operação). Sai na abertura da barra seguinte.
         Se isso nunca acontece no dia, sai no fim do dia.

Tudo é decidido só com informação que já existia no momento da entrada (sem olhar o futuro):
  - regime: usa o fechamento do dia ANTERIOR e anteriores
  - Medo e Ganância: valor de ontem comparado com o de 4 dias atrás
  - funding: média das 3 últimas cobranças (24 h) até a entrada
  - volume: compara com a média das barras ANTERIORES (nunca com a atual ou futuras)

Variantes (fixadas antes de olhar os dados):
  V1  só a direção da 1ª hora
  V2  V1 + regime concordando
  V3  V2 + sentimento concordando   <- a sua ideia completa (variante PRINCIPAL)
  V4  V1 + sentimento concordando (sem regime)

Como o teste é de 1 operação por dia, usa 1 hora como barra e vários anos de histórico,
incluindo períodos de queda.

Uso:  python backtest_abertura.py     (ex.: BTC | ETH | SOL | BTC 13  -> abertura às 13h UTC)
      Cripto: o "dia" começa às 00h UTC (ou a hora que você digitar, em UTC).
      Ações: o dia é o pregão (usa a 1ª barra de 1 h do pregão; sem sentimento, que é só cripto).
"""

import numpy as np
import pandas as pd

import ativos
import config as cfg
import contexto
import dados
import fontes
import placar as pl
from backtest_5m import liquido, pct

CUSTOS_PCT = (0.02, 0.08, 0.20)  # ida e volta, em % (otimista / futuros cripto / spot)
VOLUME_X = 2.0  # volume "significativo" = pelo menos 2x a média das barras anteriores
VOLUME_JANELA = 24  # quantas barras anteriores entram na média de volume
HORIZONTES = {
    "1h": 1,
    "4h": 4,
    "12h": 12,
    "fim do dia": None,
    "volume contrário": "vol",
}
VARIANTES = {
    "V1": "só a direção da 1ª hora",
    "V2": "V1 + regime diário concordando",
    "V3": "V2 + sentimento concordando (ideia completa)",
    "V4": "V1 + sentimento concordando (sem regime)",
}
PRINCIPAL = ("V3", "volume contrário")
BARRAS_1H_BACKTEST = 40000  # ~4,5 anos em cripto
MIN_OPS = 100
MIN_DIAS_REGIME = 60


# ----------------------------------------------------------------------
# 1) SESSÕES: uma linha por dia
# ----------------------------------------------------------------------
def e_cripto(ticker):
    return ticker.endswith("-USD") or ticker == "TESTE"


def chave_sessao(idx_utc, ticker, hora_utc=0):
    """Dia (sessão) a que cada barra pertence."""
    if e_cripto(ticker):
        local = idx_utc - pd.Timedelta(hours=hora_utc)
    elif ticker.endswith(".SA"):
        local = idx_utc.tz_convert("America/Sao_Paulo")
    else:
        local = idx_utc.tz_convert("America/New_York")
    return pd.DatetimeIndex(local.tz_localize(None).normalize())


def montar_sessoes(h, ticker, hora_utc=0):
    """
    Uma linha por dia COMPLETO, com tudo que se sabe ao fim da 1ª hora e os preços de saída.
    O último dia (ainda em andamento) é descartado.
    """
    idx = (
        h.index.tz_convert("UTC")
        if h.index.tz is not None
        else h.index.tz_localize("UTC")
    )
    chave = chave_sessao(idx, ticker, hora_utc)
    abre, fecha = h["Open"].to_numpy(), h["Close"].to_numpy()
    vol = h["Volume"].to_numpy(dtype=float)
    media_vol = (
        h["Volume"].rolling(VOLUME_JANELA).mean().shift(1).to_numpy()
    )  # só barras ANTERIORES
    min_barras = 20 if e_cripto(ticker) else 5
    # posições de cada dia
    codigo, _dias = pd.factorize(chave)
    ordem = np.argsort(codigo, kind="stable")
    cortes = np.flatnonzero(np.diff(codigo[ordem])) + 1
    grupos = np.split(ordem, cortes)

    linhas = []
    for g in grupos[:-1]:  # descarta o último dia (incompleto)
        if len(g) < min_barras:
            continue
        p0, p1, ult = g[0], g[1], g[-1]
        reg = {
            "dia": chave[p0],
            "t_decisao": idx[p1],
            "abre1": abre[p0],
            "fecha1": fecha[p0],
            "entrada": abre[p1],
            "fecha_dia": fecha[ult],
        }
        lado = np.sign(fecha[p0] - abre[p0])
        for nome, n in HORIZONTES.items():
            if n == "vol":
                continue
            pos = ult if n is None else min(g[1] + n - 1, ult)
            reg[f"saida_{nome}"] = fecha[pos]
        # saída por volume contrário: 1ª barra (a partir da entrada) com volume forte contra o lado
        saida, barras_seg, gatilho = fecha[ult], len(g) - 1, False
        if lado != 0:
            for k, pos in enumerate(g[1:], start=1):
                forte = media_vol[pos] > 0 and vol[pos] >= VOLUME_X * media_vol[pos]
                contra = (
                    (fecha[pos] < abre[pos]) if lado > 0 else (fecha[pos] > abre[pos])
                )
                if forte and contra:
                    saida = abre[pos + 1] if pos < ult else fecha[pos]
                    barras_seg, gatilho = k, True
                    break
        reg["saida_volume contrário"] = saida
        reg["barras_volume"] = barras_seg
        reg["gatilho_volume"] = gatilho
        linhas.append(reg)
    s = pd.DataFrame(linhas).set_index("dia")
    s["dir1"] = np.sign(s["fecha1"] - s["abre1"])
    return s


def regime_diario(fecha_dia):
    """+1/-1/0 para cada dia, calculado com o fechamento DAQUELE dia (use shift(1) para usar ontem)."""
    ema20 = fecha_dia.ewm(span=20, adjust=False).mean()
    ema50 = fecha_dia.ewm(span=50, adjust=False).mean()
    r = pd.Series(0.0, index=fecha_dia.index)
    r[(fecha_dia > ema20) & (ema20 > ema50)] = 1.0
    r[(fecha_dia < ema20) & (ema20 < ema50)] = -1.0
    r[np.arange(len(r)) < MIN_DIAS_REGIME] = np.nan
    return r


def sentimento_por_dia(s, fng=None, funding=None):
    """
    +1 / -1 / 0 por dia. Soma o sinal da variação do Medo e Ganância (ontem vs 4 dias atrás)
    com o sinal do funding médio das 3 últimas cobranças até a entrada.
    fng: Series (índice = data) | funding: Series (índice = hora da cobrança em UTC, valor = média móvel de 3)
    Retorna Series com NaN onde não há dado nenhum.
    """
    partes = []
    if fng is not None:
        v1 = fng.reindex(s.index - pd.Timedelta(days=1)).to_numpy()
        v4 = fng.reindex(s.index - pd.Timedelta(days=4)).to_numpy()
        partes.append(pd.Series(np.sign(v1 - v4), index=s.index))
    if funding is not None and len(funding):
        esq = pd.DataFrame(
            {"t": s["t_decisao"].astype("datetime64[ns, UTC]")}
        ).reset_index()
        dir_ = pd.DataFrame(
            {"t": funding.index.astype("datetime64[ns, UTC]"), "f": funding.to_numpy()}
        )
        m = pd.merge_asof(
            esq.sort_values("t"), dir_.sort_values("t"), on="t", direction="backward"
        )
        partes.append(
            pd.Series(np.sign(m["f"].to_numpy()), index=m["dia"].to_numpy()).reindex(
                s.index
            )
        )
    if not partes:
        return pd.Series(np.nan, index=s.index)
    total = sum(p.fillna(0) for p in partes)
    sem_dado = pd.concat([p.isna() for p in partes], axis=1).all(axis=1)
    return np.sign(total).where(~sem_dado)


def construir_sinais(s, fng=None, funding=None):
    """Acrescenta regime, sentimento e as 4 variantes (+1 compra, -1 venda, 0 não opera)."""
    s = s.copy()
    s["regime"] = regime_diario(s["fecha_dia"]).shift(1)  # usa o dia anterior
    s["sent"] = sentimento_por_dia(s, fng, funding)
    d = s["dir1"]
    com_regime = s["regime"].notna()
    s["V1"] = d.where(d != 0, 0.0)
    s["V2"] = d.where((d == s["regime"]) & (d != 0), 0.0).where(com_regime)
    s["V3"] = d.where((d == s["regime"]) & (d == s["sent"]) & (d != 0), 0.0).where(
        com_regime & s["sent"].notna()
    )
    s["V4"] = d.where((d == s["sent"]) & (d != 0), 0.0).where(s["sent"].notna())
    return s


# ----------------------------------------------------------------------
# 2) AVALIAÇÃO
# ----------------------------------------------------------------------
def retorno_bruto(s, horizonte):
    return s[f"saida_{horizonte}"] / s["entrada"] - 1


def avaliar(sinal, ret, mascara):
    m = mascara & ret.notna() & ((sinal == 1) | (sinal == -1))
    lado = sinal[m]
    bruto = (lado * ret[m]).to_numpy()
    base = mascara & ret.notna()
    p_alta = float((ret[base] > 0).mean()) if base.any() else 0.5
    comprado = float((lado == 1).mean()) if len(lado) else 0.0
    return {
        "n": len(bruto),
        "bruto": bruto,
        "acertos": int((bruto > 0).sum()),
        "pct_comprado": comprado,
        "acaso": comprado * p_alta + (1 - comprado) * (1 - p_alta),
    }


def linha(nome, r, dias):
    if r["n"] == 0:
        return f"  {nome:3} sem operações"
    lo, hi = pl.intervalo_wilson(r["acertos"], r["n"])
    liqs = [liquido(r, c)["media"] for c in CUSTOS_PCT]
    return (
        f"  {nome:3} {r['n']:5} ops ({r['n'] / max(dias, 1) * 100:3.0f}% dos dias, {pct(r['pct_comprado'])} compras) | "
        f"acerto {pct(r['acertos'] / r['n']):>6} (IC {pct(lo)}-{pct(hi)}) acaso {pct(r['acaso'])} | "
        f"bruto {r['bruto'].mean() * 100:+.3f}% | líquido "
        + " / ".join(f"{x:+.3f}%" for x in liqs)
    )


def veredito(r_todo, r_h1, r_h2):
    if r_todo["n"] < MIN_OPS:
        return f"poucas operações ({r_todo['n']}), não dá para concluir"
    lo, _ = pl.intervalo_wilson(r_todo["acertos"], r_todo["n"])
    meio = CUSTOS_PCT[1]
    liq = [liquido(r, meio)["media"] for r in (r_h1, r_h2) if r["n"] >= 30]
    if lo > r_todo["acaso"] and len(liq) == 2 and all(x > 0 for x in liq):
        return (
            "POSSÍVEL vantagem (acerto acima do acaso e lucro líquido nas duas metades)"
        )
    if lo > r_todo["acaso"]:
        return "acerta acima do acaso, mas o lucro NÃO sobra depois dos custos / não se repete nas duas metades"
    return "sem evidência de vantagem"


def executar(ticker, h, fng=None, funding=None, nome=None, hora_utc=0):
    s = construir_sinais(montar_sessoes(h, ticker, hora_utc), fng, funding)
    n = len(s)
    meio = n // 2
    todo = pd.Series(True, index=s.index)
    h1 = pd.Series(np.arange(n) < meio, index=s.index)
    h2 = ~h1
    print(f"\nAtivo: {ativos.rotulo(ticker, nome)}")
    print(
        f"Dados: {n} dias completos, de {s.index[0]:%d/%m/%Y} a {s.index[-1]:%d/%m/%Y} (barras de 1 h)"
    )
    print(f"Fonte: {h.attrs.get('fonte', '?')}")
    abre_txt = f"{hora_utc:02d}h UTC" if e_cripto(ticker) else "abertura do pregão"
    print(
        f"Abertura do dia: {abre_txt}. A 1ª hora não opera; entra na abertura da 2ª hora."
    )
    print(
        f"Sentimento: Medo e Ganância {'sim' if fng is not None else 'NÃO disponível'} | "
        f"funding {'sim' if funding is not None and len(funding) else 'NÃO disponível'}"
    )
    com_reg = s["regime"].notna()
    print(
        f"Regime diário dos dias: ALTA {pct((s['regime'] == 1).sum() / max(com_reg.sum(), 1))}, "
        f"BAIXA {pct((s['regime'] == -1).sum() / max(com_reg.sum(), 1))}, resto sem regime claro."
    )
    print(
        "Custos (ida e volta): "
        + " / ".join(f"{c}%" for c in CUSTOS_PCT)
        + "  (não inclui o funding pago ao segurar posição em perpétuas)"
    )

    for hz in HORIZONTES:
        ret = retorno_bruto(s, hz)
        print(
            f"\nPRAZO: {hz}   (colunas de líquido = custo "
            + " / ".join(f"{c}%" for c in CUSTOS_PCT)
            + ")"
        )
        print("-" * 110)
        for v in VARIANTES:
            marca = "  <- PRINCIPAL" if (v, hz) == PRINCIPAL else ""
            print(linha(v, avaliar(s[v], ret, todo), n) + marca)

    print(
        "\nVEREDITO (1ª metade / 2ª metade dos dias; só a combinação PRINCIPAL é o teste da sua ideia)"
    )
    print("-" * 80)
    for hz in HORIZONTES:
        ret = retorno_bruto(s, hz)
        for v in VARIANTES:
            r_t, r_1, r_2 = (avaliar(s[v], ret, m) for m in (todo, h1, h2))
            marca = "*" if (v, hz) == PRINCIPAL else " "
            print(f" {marca}{v} {hz:10}: {veredito(r_t, r_1, r_2)}")

    v, hz = PRINCIPAL
    ret = retorno_bruto(s, hz)
    op = s[v].isin([1.0, -1.0])
    if op.any():
        gat = s.loc[op, "gatilho_volume"]
        print(
            f"\nSAÍDA POR VOLUME ({v}): em {pct(float(gat.mean()))} das operações o volume contrário apareceu "
            f"antes do fim do dia"
            + (
                f" (média de {s.loc[op & s['gatilho_volume'], 'barras_volume'].mean():.1f} barras "
                f"de 1 h seguradas)"
                if gat.any()
                else ""
            )
            + "; no resto, saiu no fim do dia."
        )
        res = retorno_bruto(s, "fim do dia")
        r_vol = avaliar(s[v], ret, todo)
        r_fim = avaliar(s[v], res, todo)
        print(
            f"  Resultado bruto médio: saindo por volume {r_vol['bruto'].mean() * 100:+.3f}% "
            f"x saindo só no fim do dia {r_fim['bruto'].mean() * 100:+.3f}%"
        )
    print(f"\nPOR ANO ({v}, prazo '{hz}'): a ideia funcionou em anos de queda também?")
    print("-" * 70)
    for ano in sorted(set(s.index.year)):
        m = pd.Series(s.index.year == ano, index=s.index)
        r = avaliar(s[v], ret, m)
        if r["n"] == 0:
            print(f"  {ano}: sem operações")
            continue
        liq = liquido(r, CUSTOS_PCT[1])["media"]
        print(
            f"  {ano}: {r['n']:4} ops | acerto {pct(r['acertos'] / r['n'])} (acaso {pct(r['acaso'])}) "
            f"| líquido a {CUSTOS_PCT[1]}%: {liq:+.3f}% por operação | {pct(r['pct_comprado'])} compras"
        )

    print("\nAVISOS")
    print(
        "  - São 4 variantes x 5 saídas = 20 testes: um pode parecer bom só por sorte. "
        "Confie apenas na combinação principal (*) e se repetir em outros ativos."
    )
    print(
        "  - Seguir a 1ª hora costuma coincidir com a tendência do dia; compare sempre com o 'acaso' "
        "(que já considera a mistura de compras e vendas e a alta geral do período)."
    )
    return s


# ----------------------------------------------------------------------
# 3) DADOS (internet)
# ----------------------------------------------------------------------
def baixar_fng():
    """Índice Medo e Ganância diário (todo o histórico). Series indexada pela data."""
    try:
        bruto = contexto.http_json(
            "https://api.alternative.me/fng/?limit=0&format=json"
        )["data"]
        datas = pd.to_datetime(
            [int(x["timestamp"]) for x in bruto], unit="s"
        ).normalize()
        serie = pd.Series([float(x["value"]) for x in bruto], index=datas).sort_index()
        return serie[~serie.index.duplicated(keep="last")]
    except Exception:
        return None


def baixar_funding(ticker, desde_ms):
    """Funding das perpétuas da Binance: média móvel de 3 cobranças, indexada pela hora da cobrança."""
    par = fontes.par_cripto(ticker)
    if par is None:
        return None
    linhas, inicio = [], int(desde_ms)
    try:
        for _ in range(40):
            lote = contexto.http_json(
                f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={par}&startTime={inicio}&limit=1000"
            )
            if not lote:
                break
            linhas += [(int(x["fundingTime"]), float(x["fundingRate"])) for x in lote]
            if len(lote) < 1000:
                break
            inicio = int(lote[-1]["fundingTime"]) + 1
    except Exception:
        return None
    if not linhas:
        return None
    t = pd.DatetimeIndex(
        pd.to_datetime([x[0] for x in linhas], unit="ms", utc=True)
    ).astype("datetime64[ns, UTC]")
    serie = pd.Series([x[1] for x in linhas], index=t).sort_index()
    return serie.rolling(3).mean().dropna()


def baixar_1h(ticker):
    antigo = cfg.BARRAS_CRIPTO.get("1h")
    cfg.BARRAS_CRIPTO["1h"] = BARRAS_1H_BACKTEST
    try:
        return dados.baixar_dados(ticker, "1h")
    finally:
        cfg.BARRAS_CRIPTO["1h"] = antigo


def main():
    print("BACKTEST: 1ª HORA OBSERVA, DEPOIS OPERA A FAVOR DO DIA")
    print(
        "Exemplos: BTC | ETH | SOL | BTC 13 (abertura às 13h UTC) | AAPL | TESTE | 'sair' encerra"
    )
    while True:
        entrada = input("\nAtivo: ").strip()
        if entrada.lower() in ("sair", "exit", "q"):
            break
        partes = entrada.split()
        if not partes:
            continue
        hora_utc = 0
        if len(partes) > 1 and partes[1].isdigit() and 0 <= int(partes[1]) <= 23:
            hora_utc = int(partes[1])
        escolha = ativos.resolver(partes[0])
        if not escolha:
            print("Ativo não encontrado.")
            continue
        ticker, nome = escolha[0].ticker, escolha[0].nome or None
        if ticker.endswith("=F"):
            print(
                "Futuros ainda não são suportados neste teste (o pregão de futuros é quase 24 h). Use cripto ou ações."
            )
            continue
        print(f"Baixando {ativos.rotulo(ticker, nome)} (barras de 1 h)...")
        h = baixar_1h(ticker)
        if h is None or len(h) < 24 * 200:
            print(
                "Dados insuficientes (preciso de pelo menos ~200 dias de barras de 1 h)."
            )
            continue
        fng = funding = None
        if ticker == "TESTE":
            pass
        elif e_cripto(ticker):
            print("Baixando sentimento (Medo e Ganância e funding)...")
            fng = baixar_fng()
            funding = baixar_funding(
                ticker,
                int(h.index[0].tz_convert("UTC").timestamp() * 1000) - 5 * 86_400_000,
            )
        executar(ticker, h, fng, funding, nome, hora_utc)


if __name__ == "__main__":
    main()
