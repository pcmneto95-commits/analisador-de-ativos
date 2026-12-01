"""
visao_binance.py - "VISÃO DO GRÁFICO (estilo Binance)": os mesmos números que aparecem na tela da
Binance (médias MA 7/25/99, volume com MA 5/10, abertura/máxima/mínima/fechamento, VARIAÇÃO e
AMPLITUDE, 24h, livro de ordens, trades) e os GATILHOS que você acompanha olhando o gráfico.

- Tudo aqui é INFORMATIVO: não altera o placar, o parecer nem os backtests.
- Partes que usam só os candles (médias, volume, gatilhos) funcionam para qualquer ativo e para
  qualquer momento do passado (sem olhar o futuro).
- Partes "ao vivo" (barra em formação, 24h, livro de ordens, trades) só existem em tempo real e só
  para cripto na Binance; em análise de data passada elas não aparecem.
- O fluxo da barra (compradores x vendedores agressivos) vem dos próprios candles da Binance e
  funciona também no passado.
"""

import time

import numpy as np
import pandas as pd

import config as cfg

MAS = (7, 25, 99)  # médias padrão do gráfico da Binance
MAS_VOL = (5, 10)  # médias padrão do volume na Binance
JANELA_GATILHO = 3  # um gatilho vale se aconteceu nas últimas 3 barras fechadas
ROMPIMENTO = 20  # rompimento da máxima/mínima das 20 barras anteriores
VOLUME_FORTE = 2.0  # volume >= 2x a média de 10 barras
HOSTS = ("api.binance.com", "data-api.binance.vision")


# ----------------------------------------------------------------------
# Formatação no estilo da tela da Binance em português (2.534,50 / 317,983K)
# ----------------------------------------------------------------------
def br(x, casas=None):
    if x is None or pd.isna(x):
        return "n/d"
    if casas is None:
        casas = 2 if abs(x) >= 100 else 4 if abs(x) >= 1 else 6
    s = f"{x:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def br_vol(x):
    """Volume abreviado como a Binance: 125,486 | 317,983K | 1,234M."""
    if x is None or pd.isna(x):
        return "n/d"
    for lim, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= lim:
            return br(x / lim, 3) + suf
    return br(x, 3)


def dec(x, casas=1):
    return f"{x:.{casas}f}".replace(".", ",")


def pct(x, casas=2):
    return f"{x:+.{casas}f}%".replace(".", ",")


def pct_s(x, casas=1):
    return f"{x:.{casas}f}%".replace(".", ",")


# ----------------------------------------------------------------------
# Rede (só Binance, hosts já permitidos em config.HOSTS_DADOS)
# ----------------------------------------------------------------------
def par_binance(ticker):
    try:
        import fontes

        return fontes.par_cripto(ticker)
    except Exception:
        return None


def _api(caminho):
    import fontes

    for host in HOSTS:
        try:
            return fontes._get_json(f"https://{host}{caminho}", tentativas=1)
        except Exception:
            continue
    return None


def _klines(par, intervalo, **extra):
    """Candles completos da Binance (com volume em USDT e compras agressivas). None se falhar."""
    q = "&".join(f"{k}={v}" for k, v in extra.items())
    bruto = _api(f"/api/v3/klines?symbol={par}&interval={intervalo}&{q}")
    if not isinstance(bruto, list) or not bruto:
        return None
    linhas = [(k[0], k[1], k[2], k[3], k[4], k[5], k[6], k[7], k[9]) for k in bruto]
    df = pd.DataFrame(
        linhas,
        columns=[
            "t",
            "Open",
            "High",
            "Low",
            "Close",
            "Volume",
            "t_fim",
            "VolUSDT",
            "CompraAgr",
        ],
    )
    df["abertura"] = pd.to_datetime(
        df["t"].astype("int64"), unit="ms", utc=True
    ).dt.tz_convert("America/Sao_Paulo")
    for c in ("Open", "High", "Low", "Close", "Volume", "VolUSDT", "CompraAgr"):
        df[c] = df[c].astype(float)
    df["t_fim"] = df["t_fim"].astype("int64")
    return df


# ----------------------------------------------------------------------
# Cálculos com os candles (sem rede)
# ----------------------------------------------------------------------
def medias(d):
    """Médias simples do fechamento (MA 7/25/99) e do volume (MA 5/10), como no gráfico da Binance."""
    out = pd.DataFrame(index=d.index)
    for n in MAS:
        out[f"ma{n}"] = d["Close"].rolling(n).mean()
    for n in MAS_VOL:
        out[f"vma{n}"] = d["Volume"].rolling(n).mean()
    return out


def _cruzamento(serie_a, serie_b):
    """Sinal do cruzamento mais recente: (direção +1/-1, há quantas barras) ou (0, None)."""
    s = np.sign((serie_a - serie_b).to_numpy())
    ultimo_valido = None
    for i in range(len(s) - 1, 0, -1):
        if np.isnan(s[i]) or np.isnan(s[i - 1]):
            break
        if s[i] != s[i - 1] and s[i] != 0:
            ultimo_valido = i
            break
    if ultimo_valido is None:
        return 0, None
    return int(s[ultimo_valido]), len(s) - 1 - ultimo_valido


def _quando(n):
    return "na barra analisada" if n == 0 else f"há {n} barra(s)"


def gatilhos(d, m):
    """
    Eventos recentes do gráfico. Retorna lista de dicts {nome, texto, voto, ativo}.
    ativo=True quando aconteceu nas últimas JANELA_GATILHO barras fechadas.
    """
    itens = []
    c, h, lo, v = d["Close"], d["High"], d["Low"], d["Volume"]
    n = len(d)

    def add(nome, texto, voto, ativo):
        itens.append(
            {"nome": nome, "texto": texto, "voto": int(voto), "ativo": bool(ativo)}
        )

    # 1) cruzamento MA7 x MA25
    if m["ma25"].notna().iloc[-1]:
        dir_, quando = _cruzamento(m["ma7"], m["ma25"])
        if dir_ == 0:
            add(
                "Cruzamento MA(7) x MA(25)",
                "sem cruzamento no histórico recente",
                0,
                False,
            )
        else:
            lado = (
                "MA(7) cruzou PARA CIMA da MA(25)"
                if dir_ > 0
                else "MA(7) cruzou PARA BAIXO da MA(25)"
            )
            add(
                "Cruzamento MA(7) x MA(25)",
                f"{lado} {_quando(quando)}",
                dir_,
                quando < JANELA_GATILHO,
            )

    # 2) fechamento cruzando MA25 e MA99
    for n_ma in (25, 99):
        col = f"ma{n_ma}"
        if m[col].notna().iloc[-1]:
            dir_, quando = _cruzamento(c, m[col])
            if dir_ == 0:
                add(
                    f"Preço x MA({n_ma})",
                    "sem cruzamento no histórico recente",
                    0,
                    False,
                )
            else:
                lado = "fechou ACIMA" if dir_ > 0 else "fechou ABAIXO"
                add(
                    f"Preço x MA({n_ma})",
                    f"preço {lado} da MA({n_ma}) {_quando(quando)}",
                    dir_,
                    quando < JANELA_GATILHO,
                )

    # 3) rompimento da máxima/mínima das 20 barras anteriores
    if n > ROMPIMENTO + JANELA_GATILHO:
        topo = h.rolling(ROMPIMENTO).max().shift(1)
        fundo = lo.rolling(ROMPIMENTO).min().shift(1)
        rompe_alta = (c > topo).to_numpy()
        rompe_baixa = (c < fundo).to_numpy()
        rec = slice(n - JANELA_GATILHO, n)
        if rompe_alta[rec].any() and not rompe_baixa[rec].any():
            q = n - 1 - (n - JANELA_GATILHO + int(np.where(rompe_alta[rec])[0][-1]))
            add(
                "Rompimento de 20 barras",
                f"fechou ACIMA da máxima das {ROMPIMENTO} barras anteriores "
                f"({br(topo.iloc[n - 1 - q])}) {_quando(q)}",
                1,
                True,
            )
        elif rompe_baixa[rec].any() and not rompe_alta[rec].any():
            q = n - 1 - (n - JANELA_GATILHO + int(np.where(rompe_baixa[rec])[0][-1]))
            add(
                "Rompimento de 20 barras",
                f"fechou ABAIXO da mínima das {ROMPIMENTO} barras anteriores "
                f"({br(fundo.iloc[n - 1 - q])}) {_quando(q)}",
                -1,
                True,
            )
        else:
            add(
                "Rompimento de 20 barras",
                "nenhum rompimento nas últimas barras",
                0,
                False,
            )

    # 4) volume forte (>= 2x a MA 10) com a cor da barra
    if m["vma10"].notna().iloc[-1] and (v.iloc[-1] > 0 or v.tail(10).sum() > 0):
        achou = None
        for q in range(JANELA_GATILHO):
            i = n - 1 - q
            vma = m["vma10"].iloc[i - 1] if i > 0 else np.nan  # média ANTES da barra
            if pd.notna(vma) and vma > 0 and v.iloc[i] >= VOLUME_FORTE * vma:
                achou = (
                    q,
                    v.iloc[i] / vma,
                    1
                    if c.iloc[i] > d["Open"].iloc[i]
                    else -1
                    if c.iloc[i] < d["Open"].iloc[i]
                    else 0,
                )
                break
        if achou:
            q, vezes, cor = achou
            tipo = (
                "barra de ALTA"
                if cor > 0
                else "barra de BAIXA"
                if cor < 0
                else "barra neutra"
            )
            add(
                "Volume forte",
                f"volume {dec(vezes)}x a média de 10 barras, {tipo} {_quando(q)}",
                cor,
                True,
            )
        else:
            add(
                "Volume forte",
                f"sem volume 2x acima da média nas últimas {JANELA_GATILHO} barras",
                0,
                False,
            )
    return itens


def contexto_grafico(d, m):
    """Estado atual do gráfico. Retorna lista de dicts {nome, texto, voto}."""
    u, c = d.iloc[-1], d["Close"].iloc[-1]
    itens = []

    def add(nome, texto, voto):
        itens.append({"nome": nome, "texto": texto, "voto": int(voto)})

    ma = {n: m[f"ma{n}"].iloc[-1] for n in MAS}
    if all(pd.notna(x) for x in ma.values()):
        if ma[7] > ma[25] > ma[99]:
            add("Alinhamento das médias", "MA(7) > MA(25) > MA(99): alta alinhada", 1)
        elif ma[7] < ma[25] < ma[99]:
            add("Alinhamento das médias", "MA(7) < MA(25) < MA(99): baixa alinhada", -1)
        else:
            add(
                "Alinhamento das médias", "médias misturadas: sem tendência alinhada", 0
            )
    for n in MAS:
        if pd.notna(ma[n]):
            dist = (c / ma[n] - 1) * 100
            add(
                f"Preço vs MA({n})",
                f"preço {'acima' if c > ma[n] else 'abaixo'} da MA({n}) "
                f"({br(ma[n])}), distância {pct(dist)}",
                1 if c > ma[n] else -1,
            )
    if m["ma25"].notna().sum() > 6:
        incl = (m["ma25"].iloc[-1] / m["ma25"].iloc[-6] - 1) * 100
        add(
            "Inclinação da MA(25)",
            f"{pct(incl)} nas últimas 5 barras ({'subindo' if incl > 0 else 'caindo'})",
            1 if incl > 0.05 else -1 if incl < -0.05 else 0,
        )
    if pd.notna(ma[25]) and "atr" in d and pd.notna(u.get("atr")) and u["atr"] > 0:
        esticado = abs(c - ma[25]) / u["atr"]
        if esticado >= 2:
            add(
                "Esticado da MA(25)",
                f"preço a {dec(esticado)} ATR da MA(25): risco de retorno à média "
                f"({'após alta' if c > ma[25] else 'após queda'})",
                -1 if c > ma[25] else 1,
            )
        else:
            add(
                "Esticado da MA(25)",
                f"preço a {dec(esticado)} ATR da MA(25): distância normal",
                0,
            )
    amp = u["High"] - u["Low"]
    if amp > 0:
        corpo = abs(u["Close"] - u["Open"]) / amp
        pos = (u["Close"] - u["Low"]) / amp
        cor = 1 if u["Close"] > u["Open"] else -1 if u["Close"] < u["Open"] else 0
        forma = (
            "corpo grande"
            if corpo >= 0.6
            else "corpo pequeno (indecisão)"
            if corpo <= 0.25
            else "corpo médio"
        )
        fecha = (
            "fechou perto da máxima"
            if pos >= 0.75
            else "fechou perto da mínima"
            if pos <= 0.25
            else "fechou no meio"
        )
        add(
            "Última barra",
            f"{'verde' if cor > 0 else 'vermelha' if cor < 0 else 'neutra'}, {forma}, {fecha}",
            cor if corpo >= 0.5 else 0,
        )
    if pd.notna(m["vma10"].iloc[-1]) and m["vma10"].iloc[-1] > 0:
        vezes = u["Volume"] / m["vma10"].iloc[-1]
        add(
            "Volume vs MA(10)",
            f"{dec(vezes, 2)}x a média de 10 barras "
            f"({'forte' if vezes >= 1.5 else 'fraco' if vezes <= 0.6 else 'normal'})",
            0,
        )
    return itens


def fluxo_barra(par, intervalo, abertura):
    """Volume em USDT e % de compras agressivas de UMA barra (Binance). None se não der."""
    ms = int(pd.Timestamp(abertura).tz_convert("UTC").value // 1_000_000)
    df = _klines(par, intervalo, startTime=ms, limit=1)
    if df is None or df["t"].iloc[0] != ms or df["Volume"].iloc[0] <= 0:
        return None
    r = df.iloc[0]
    return {
        "vol_usdt": float(r["VolUSDT"]),
        "vol_base": float(r["Volume"]),
        "compra_pct": float(r["CompraAgr"] / r["Volume"] * 100),
    }


# ----------------------------------------------------------------------
# Ao vivo (Binance): barra em formação, 24h, livro de ordens, trades
# ----------------------------------------------------------------------
def ao_vivo(par, intervalo, base):
    """Retorna (linhas, info). info['pressao'] = -1/0/+1 (livro + fluxo)."""
    linhas, info, votos = [], {}, []
    agora = time.time() * 1000
    hora = pd.Timestamp.now(tz="America/Sao_Paulo")
    linhas.append(
        f"  AO VIVO (consulta às {hora:%d/%m/%Y %H:%M:%S}, horário de Brasília):"
    )

    # barra em formação + médias como a tela mostra
    k = _klines(par, intervalo, limit=120)
    if k is not None and len(k) >= 2:
        forma = k.iloc[-1]
        aberta = forma["t_fim"] > agora
        rot = "BARRA EM FORMAÇÃO" if aberta else "Última barra"
        var = (forma["Close"] / forma["Open"] - 1) * 100
        amp = (forma["High"] - forma["Low"]) / forma["Low"] * 100
        linhas.append(f"  {rot} (abertura {forma['abertura']:%Y/%m/%d %H:%M}):")
        linhas.append(
            f"    Abertura {br(forma['Open'])} | Máximo {br(forma['High'])} | "
            f"Mínimo {br(forma['Low'])} | Fechamento/preço {br(forma['Close'])}"
        )
        linhas.append(f"    VARIAÇÃO {pct(var)} | AMPLITUDE {pct_s(amp)}")
        if aberta:
            falta = max(0, (forma["t_fim"] - agora) / 1000)
            linhas.append(
                f"    Fecha em {int(falta // 60)} min {int(falta % 60):02d} s "
                "(só decida pelos gatilhos acima depois que a barra fechar)"
            )
        ma_txt = " | ".join(
            f"MA({n}) {br(k['Close'].tail(n).mean())}" for n in MAS if len(k) >= n
        )
        linhas.append(f"    {ma_txt}   (inclui a barra em formação, igual à tela)")
        vma = " | ".join(
            f"MA({n}) {br_vol(k['Volume'].tail(n).mean())}" for n in MAS_VOL
        )
        linhas.append(
            f"    Vol({base}) {br_vol(forma['Volume'])} | Vol(USDT) {br_vol(forma['VolUSDT'])} | {vma}"
        )
        if forma["Volume"] > 0:
            cp = forma["CompraAgr"] / forma["Volume"] * 100
            linhas.append(
                f"    Fluxo da barra: {pct_s(cp, 0)} compras agressivas | {pct_s(100 - cp, 0)} vendas agressivas"
            )
            info["fluxo_atual"] = cp
            votos.append(1 if cp >= 55 else -1 if cp <= 45 else 0)
        info["preco_vivo"] = float(forma["Close"])
    else:
        linhas.append("  Barra em formação: indisponível (sem resposta da Binance).")

    # 24h
    t = _api(f"/api/v3/ticker/24hr?symbol={par}")
    if isinstance(t, dict) and "lastPrice" in t:
        linhas.append(
            f"  24h: preço {br(float(t['lastPrice']))} | variação {pct(float(t['priceChangePercent']))} "
            f"({br(float(t['priceChange']))}) | máximo {br(float(t['highPrice']))} | "
            f"mínimo {br(float(t['lowPrice']))}"
        )
        linhas.append(
            f"       Volume 24h: {br(float(t['volume']), 2)} {base} | {br_vol(float(t['quoteVolume']))} USDT"
        )
    else:
        linhas.append("  24h: indisponível.")

    # livro de ordens
    liv = _api(f"/api/v3/depth?symbol={par}&limit=20")
    if isinstance(liv, dict) and liv.get("bids") and liv.get("asks"):
        bids = [(float(p), float(q)) for p, q in liv["bids"]]
        asks = [(float(p), float(q)) for p, q in liv["asks"]]
        spread = asks[0][0] - bids[0][0]
        linhas.append(
            f"  Livro de ordens: melhor compra {br(bids[0][0])} | melhor venda {br(asks[0][0])} | "
            f"spread {br(spread, 4 if spread < 1 else 2)} ({pct_s(spread / bids[0][0] * 100, 4)})"
        )
        for niv in (5, 20):
            b, a = sum(q for _, q in bids[:niv]), sum(q for _, q in asks[:niv])
            desb = (b - a) / (b + a) * 100 if (b + a) > 0 else 0.0
            lado = (
                "pressão COMPRADORA"
                if desb >= 20
                else "pressão VENDEDORA"
                if desb <= -20
                else "equilibrado"
            )
            linhas.append(
                f"    {niv:>2} níveis: compra {br(b, 2)} {base} x venda {br(a, 2)} {base} "
                f"-> {desb:+.0f}% ({lado})".replace(".", ",")
            )
            if niv == 20:
                info["desequilibrio_livro"] = desb
                votos.append(1 if desb >= 20 else -1 if desb <= -20 else 0)
        pb, qb = max(bids, key=lambda x: x[1])
        pa, qa = max(asks, key=lambda x: x[1])
        linhas.append(
            f"    Maior ordem de compra: {br(qb, 2)} {base} em {br(pb)} | "
            f"maior de venda: {br(qa, 2)} {base} em {br(pa)}"
        )
        linhas.append(
            "    (ordens do livro podem ser retiradas a qualquer momento: use como pista, não como certeza)"
        )
    else:
        linhas.append("  Livro de ordens: indisponível.")

    # trades recentes
    tr = _api(f"/api/v3/trades?symbol={par}&limit=500")
    if isinstance(tr, list) and tr:
        compra = sum(float(x["qty"]) for x in tr if not x["isBuyerMaker"])
        venda = sum(float(x["qty"]) for x in tr if x["isBuyerMaker"])
        tot = compra + venda
        if tot > 0:
            seg = (tr[-1]["time"] - tr[0]["time"]) / 1000
            pc = compra / tot * 100
            linhas.append(
                f"  Últimos {len(tr)} trades (~{seg / 60:.1f} min): "
                f"{pct_s(pc, 0)} a mercado COMPRANDO | {pct_s(100 - pc, 0)} VENDENDO "
                f"({br(compra, 2)} x {br(venda, 2)} {base})"
            )
            info["fluxo_trades"] = pc
            votos.append(1 if pc >= 55 else -1 if pc <= 45 else 0)
    else:
        linhas.append("  Trades recentes: indisponível.")

    pressao = int(np.sign(sum(votos))) if votos else 0
    info["pressao"] = pressao
    if votos:
        linhas.append(
            "  >>> Pressão do momento (livro + fluxo): "
            + (
                "COMPRADORA"
                if pressao > 0
                else "VENDEDORA"
                if pressao < 0
                else "EQUILIBRADA"
            )
        )
    return linhas, info


# ----------------------------------------------------------------------
# Seção completa
# ----------------------------------------------------------------------
def montar(ticker, d, intervalo, passado=False, rede=True):
    """Retorna (linhas da seção, info). Nunca levanta erro: a falha vira uma linha de aviso."""
    try:
        return _montar(ticker, d, intervalo, passado, rede)
    except Exception as erro:
        return [
            f"  Seção indisponível ({type(erro).__name__}). O restante da análise não foi afetado."
        ], {}


def _montar(ticker, d, intervalo, passado, rede):
    nome_barra = cfg.INTERVALOS[intervalo][1]
    par = par_binance(ticker) if (rede and ticker != "TESTE") else None
    base = (par or ticker)[:-4] if par else "unid."
    m = medias(d)
    u, _c = d.iloc[-1], d["Close"].iloc[-1]
    ab = d.index[-1]
    fmt_ab = "%Y/%m/%d" if intervalo == "1d" else "%Y/%m/%d %H:%M"
    L = []

    # ---- 1) a barra analisada, como a tela mostra
    var = (u["Close"] / u["Open"] - 1) * 100
    amp = (u["High"] - u["Low"]) / u["Low"] * 100 if u["Low"] else 0.0
    L.append(
        f"  BARRA ANALISADA (fechada; abertura {ab:{fmt_ab}}, horário de Brasília, barras de {nome_barra}):"
    )
    L.append(
        f"    Abertura {br(u['Open'])} | Máximo {br(u['High'])} | Mínimo {br(u['Low'])} | "
        f"Fechamento {br(u['Close'])}"
    )
    L.append(f"    VARIAÇÃO {pct(var)} | AMPLITUDE {pct_s(amp)}")
    ma_txt = " | ".join(f"MA({n}) {br(m[f'ma{n}'].iloc[-1])}" for n in MAS)
    L.append(f"    {ma_txt}")
    fluxo = fluxo_barra(par, intervalo, ab) if par else None
    vma_txt = " | ".join(f"MA({n}) {br_vol(m[f'vma{n}'].iloc[-1])}" for n in MAS_VOL)
    if fluxo:
        L.append(
            f"    Vol({base}) {br_vol(u['Volume'])} | Vol(USDT) {br_vol(fluxo['vol_usdt'])} | {vma_txt}"
        )
        cp = fluxo["compra_pct"]
        L.append(
            f"    Fluxo da barra: {pct_s(cp, 0)} compras agressivas | {pct_s(100 - cp, 0)} vendas agressivas"
        )
    else:
        L.append(f"    Volume {br_vol(u['Volume'])} | {vma_txt}")
    L.append(
        "    Aqui o cálculo usa só barras FECHADAS. A tela da Binance inclui a barra em formação, então"
    )
    L.append(
        "    MA e volume na tela podem diferir um pouco até a barra fechar (a seção ao vivo mostra os dois)."
    )

    # ---- 2) gatilhos e contexto
    gat = gatilhos(d, m)
    ctx = contexto_grafico(d, m)
    L += ["", f"  GATILHOS (eventos nas últimas {JANELA_GATILHO} barras fechadas):"]
    for g in gat:
        marca = (
            "[+]"
            if g["ativo"] and g["voto"] > 0
            else "[-]"
            if g["ativo"] and g["voto"] < 0
            else "[*]"
            if g["ativo"]
            else "[ ]"
        )
        L.append(f"    {marca} {g['nome']:<26} {g['texto']}")
    n_alta = sum(1 for g in gat if g["ativo"] and g["voto"] > 0)
    n_baixa = sum(1 for g in gat if g["ativo"] and g["voto"] < 0)
    L.append(f"    Gatilhos ativos: {n_alta} de ALTA | {n_baixa} de BAIXA")
    L.append(
        "    [+] gatilho de alta | [-] gatilho de baixa | [*] ativo sem direção | [ ] não aconteceu"
    )

    L += ["", "  CONTEXTO DO GRÁFICO (estado atual):"]
    for i in ctx:
        marca = "[+]" if i["voto"] > 0 else "[-]" if i["voto"] < 0 else "[=]"
        L.append(f"    {marca} {i['nome']:<24} {i['texto']}")
    v_ctx = [i["voto"] for i in ctx if i["voto"] != 0]
    saldo_ctx = sum(v_ctx)

    # ---- 3) níveis para ficar de olho
    topo, fundo = d["High"].tail(ROMPIMENTO).max(), d["Low"].tail(ROMPIMENTO).min()
    L += [
        "",
        "  NÍVEIS PARA FICAR DE OLHO (confirme sempre com o FECHAMENTO da barra):",
    ]
    L.append(
        f"    Gatilho de COMPRA: fechar acima de {br(topo)} (máxima das últimas {ROMPIMENTO} barras)"
    )
    L.append(
        f"    Gatilho de VENDA:  fechar abaixo de {br(fundo)} (mínima das últimas {ROMPIMENTO} barras)"
    )
    ma25, ma99 = m["ma25"].iloc[-1], m["ma99"].iloc[-1]
    if pd.notna(ma25):
        L.append(
            f"    Médias como suporte/resistência: MA(25) em {br(ma25)}"
            + (f" | MA(99) em {br(ma99)}" if pd.notna(ma99) else "")
        )
        L.append(
            f"    Perder a MA(25) ({br(ma25)}) enfraquece a alta; recuperá-la enfraquece a baixa."
        )

    # ---- 4) ao vivo
    info = {
        "gatilhos_alta": n_alta,
        "gatilhos_baixa": n_baixa,
        "saldo_contexto": saldo_ctx,
        "gatilhos": gat,
        "contexto": ctx,
        "fluxo_barra": fluxo,
        "nivel_compra": float(topo),
        "nivel_venda": float(fundo),
        "ma25": None if pd.isna(ma25) else float(ma25),
        "ma99": None if pd.isna(ma99) else float(ma99),
    }
    L.append("")
    if par and not passado:
        vivo, info_v = ao_vivo(par, intervalo, base)
        L += vivo
        info.update(info_v)
        info["linhas_vivo"] = vivo
    elif passado:
        L.append(
            "  Dados ao vivo (barra em formação, 24h, livro de ordens, trades) só existem em tempo real:"
        )
        L.append(
            "  não são mostrados em análise de data passada, para não misturar o presente com o passado."
        )
    elif ticker == "TESTE":
        L.append("  Dados ao vivo não se aplicam a dados de teste.")
    else:
        L.append(
            "  Dados ao vivo (livro de ordens, trades, 24h) existem aqui só para cripto na Binance."
        )
        L.append("  Médias, volume e gatilhos acima valem para qualquer ativo.")
    return L, info
