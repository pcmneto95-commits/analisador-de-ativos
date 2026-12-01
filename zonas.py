"""
zonas.py - ZONAS DE PREÇO que já importaram no passado e PAREDES DE ORDENS ao vivo.

O que é calculado (tudo com candles diários fechados, sem olhar o futuro):
  - Zonas de suporte/resistência: preços onde o mercado virou (topos e fundos) várias vezes.
  - Para cada zona: quantos toques teve, o que o preço fez nos 5 dias seguintes a cada toque
    (subiu, caiu ou ficou lateral; rejeitou a zona ou a rompeu), mês/ano da última reação e
    quanto dinheiro foi NEGOCIADO naquela faixa (volume x preço, e % do total do período).
  - Paredes ao vivo (só cripto, só em tempo real): onde há mais ordens abertas AGORA no livro da Binance.

O que NÃO existe em dado público: histórico de ordens abertas de meses atrás e mapa de liquidações.
Por isso o "valor" mostrado é o volume NEGOCIADO na faixa (uma pista de onde houve interesse), e não
ordens abertas. Informativo: não altera placar, parecer nem backtests.
"""

import time

import numpy as np
import pandas as pd

import config as cfg
from visao_binance import br, br_vol, dec

K_PIVO = 5  # um topo/fundo precisa ser o maior/menor de 5 barras para cada lado
INTERVALO_EVENTO = 5  # toques separados por pelo menos 5 barras são eventos diferentes
HORIZONTE = 5  # o que o preço fez nos 5 dias seguintes ao toque
MIN_TOQUES = 2
MAX_POR_LADO = 4
DIST_MAX_PCT = 40.0
_cache = {}


# ----------------------------------------------------------------------
# Dados diários (mais longos que o diário da análise)
# ----------------------------------------------------------------------
def carregar_diario(ticker, rede=True):
    """Candles diários longos. Retorna DataFrame (índice com fuso de Brasília quando existe) ou None."""
    n = getattr(cfg, "BARRAS_ZONAS", 2500)
    chave = ticker
    agora = time.time()
    if chave in _cache and agora - _cache[chave][0] < 3600:
        return _cache[chave][1]
    df = None
    try:
        if ticker == "TESTE":
            import dados

            df = dados.ajustar_fuso(dados.gerar_dados_teste("1d"))
        elif rede:
            import dados
            import fontes

            par = fontes.par_cripto(ticker) if cfg.FONTES_RAPIDAS is not False else None
            if par:
                for host in ("api.binance.com", "data-api.binance.vision"):
                    try:
                        df = fontes._binance(host, par, "1d", n)
                    except Exception:
                        df = None
                    if df is not None and len(df) >= 100:
                        break
                if df is not None:
                    df = dados.ajustar_fuso(df)
            if df is None or len(df) < 100:
                df = dados.baixar_dados(ticker, "1d", silencioso=True)
    except Exception:
        df = None
    if df is not None and len(df) >= 100:
        df = df.tail(n)
        _cache[chave] = (agora, df)
        return df
    return None


def _ingenuo(indice):
    """Índice como horário de Brasília sem fuso (para comparar índices de origens diferentes)."""
    if getattr(indice, "tz", None) is not None:
        return indice.tz_convert("America/Sao_Paulo").tz_localize(None)
    return indice


def fechados_ate(diario, fim):
    """Só as barras diárias que já tinham FECHADO em 'fim' (Timestamp com ou sem fuso)."""
    fim = pd.Timestamp(fim)
    if fim.tzinfo is not None:
        fim = fim.tz_convert("America/Sao_Paulo").tz_localize(None)
    ini = _ingenuo(diario.index)
    return diario[(ini + pd.Timedelta(days=1)) <= fim]


# ----------------------------------------------------------------------
# Zonas históricas
# ----------------------------------------------------------------------
LARGURA_MAX_PCT = (
    2.0  # largura máxima de uma zona, em % do preço (ex.: 2% de 2.450 = ~49 USDT)
)


def _atr_pct(df, n=14):
    c = df["Close"]
    tr = pd.concat(
        [
            df["High"] - df["Low"],
            (df["High"] - c.shift()).abs(),
            (df["Low"] - c.shift()).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(n).mean() / c


def _pivos(df, k=K_PIVO):
    """Preços dos topos e fundos confirmados (precisam de k barras depois deles, já fechadas)."""
    jan = 2 * k + 1
    alto = df["High"].rolling(jan, center=True).max()
    baixo = df["Low"].rolling(jan, center=True).min()
    topos = df.loc[(df["High"] == alto) & alto.notna(), "High"]
    fundos = df.loc[(df["Low"] == baixo) & baixo.notna(), "Low"]
    return list(topos.to_numpy()) + list(fundos.to_numpy())


def _agrupar(precos, largura_pct):
    """Junta preços próximos (encadeados) em grupos. Retorna lista de listas."""
    if not precos:
        return []
    ordenados = sorted(precos)
    grupos, atual = [], [ordenados[0]]
    for p in ordenados[1:]:
        # encadeia preços próximos, mas limita a largura total do grupo (senão vira uma faixa enorme)
        if (
            p - atual[-1] <= largura_pct * atual[-1]
            and p - atual[0] <= largura_pct * atual[0]
        ):
            atual.append(p)
        else:
            grupos.append(atual)
            atual = [p]
    grupos.append(atual)
    return grupos


def _eventos(df, baixo, alto, atr_pct, mediana_atr):
    """Toques na zona e o que aconteceu depois. Só usa barras presentes em df (fechadas)."""
    h, lo, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    toca = (h >= baixo) & (lo <= alto)
    centro = (baixo + alto) / 2
    idx = np.flatnonzero(toca)
    eventos, ultimo = [], -(10**9)
    for i in idx:
        if i - ultimo < INTERVALO_EVENTO:
            ultimo = i
            continue
        ultimo = i
        ev = {"i": int(i), "data": df.index[i], "ret": None, "dir": None, "tipo": None}
        if i >= 1 and i + HORIZONTE < len(df):
            ret = c[i + HORIZONTE] / c[i] - 1
            lim = atr_pct[i] if np.isfinite(atr_pct[i]) else mediana_atr
            lim = max(lim, 0.003)
            d = 1 if ret >= lim else -1 if ret <= -lim else 0
            veio_de_baixo = c[i - 1] < centro
            if d == 0:
                tipo = "lateral"
            elif (veio_de_baixo and d < 0) or (not veio_de_baixo and d > 0):
                tipo = "rejeição"
            else:
                tipo = "rompimento"
            ev.update(ret=float(ret), dir=d, tipo=tipo)
        eventos.append(ev)
    return eventos


def _dinheiro_na_faixa(df, baixo, alto):
    """Volume x preço negociado dentro da faixa (barras que cruzam a faixa contam só a parte dentro)."""
    h, lo = df["High"].to_numpy(), df["Low"].to_numpy()
    c, v = df["Close"].to_numpy(), df["Volume"].to_numpy()
    tipico = (h + lo + c) / 3
    amp = h - lo
    sobre = np.clip(np.minimum(h, alto) - np.maximum(lo, baixo), 0, None)
    frac = np.where(
        amp > 0,
        sobre / np.where(amp > 0, amp, 1),
        ((c >= baixo) & (c <= alto)).astype(float),
    )
    total = float(np.sum(v * tipico))
    na_faixa = float(np.sum(frac * v * tipico))
    return na_faixa, (na_faixa / total if total > 0 else None)


def calcular(diario, preco):
    """
    diario: candles diários JÁ FECHADOS até o momento analisado. preco: preço no momento.
    Retorna (zonas, info_geral). Cada zona: dict (ver chaves abaixo).
    """
    if diario is None or len(diario) < 120:
        return [], {"motivo": "histórico diário curto demais (mínimo 120 dias)"}
    df = (
        diario[["Open", "High", "Low", "Close", "Volume"]]
        .astype(float)
        .dropna(subset=["Close"])
    )
    atr = _atr_pct(df)
    med_atr = float(atr.tail(90).median()) if atr.tail(90).notna().any() else 0.03
    med_atr = max(med_atr, 0.004)
    arr_atr = atr.to_numpy()
    grupos = _agrupar(_pivos(df), 0.7 * med_atr)
    zonas = []
    for g in grupos:
        if len(g) < 2:
            continue
        centro = float(np.median(g))
        meia = 0.25 * med_atr * centro
        baixo, alto = min(min(g), centro - meia), max(max(g), centro + meia)
        # zona útil é estreita: limita a largura total a LARGURA_MAX_PCT do preço (senão cobre o gráfico todo)
        baixo, alto = (
            max(baixo, centro * (1 - LARGURA_MAX_PCT / 200)),
            min(alto, centro * (1 + LARGURA_MAX_PCT / 200)),
        )
        ev = _eventos(df, baixo, alto, arr_atr, med_atr)
        if len(ev) < MIN_TOQUES:
            continue
        res = [e for e in ev if e["dir"] is not None]
        altas = sum(1 for e in res if e["dir"] > 0)
        quedas = sum(1 for e in res if e["dir"] < 0)
        lat = len(res) - altas - quedas
        rej = sum(1 for e in res if e["tipo"] == "rejeição")
        romp = sum(1 for e in res if e["tipo"] == "rompimento")
        ultimo = res[-1] if res else None
        din, frac = _dinheiro_na_faixa(df, baixo, alto)
        if preco < baixo:
            tipo, dist = "resistência", (baixo / preco - 1) * 100
        elif preco > alto:
            tipo, dist = "suporte", (alto / preco - 1) * 100
        else:
            tipo, dist = "dentro", 0.0
        forca = "FORTE" if len(ev) >= 5 else "MÉDIA" if len(ev) >= 3 else "FRACA"
        zonas.append(
            {
                "preco": centro,
                "baixo": float(baixo),
                "alto": float(alto),
                "tipo": tipo,
                "toques": len(ev),
                "resolvidos": len(res),
                "altas": altas,
                "quedas": quedas,
                "laterais": lat,
                "rejeicoes": rej,
                "rompimentos": romp,
                "forca": forca,
                "ultimo_data": None
                if ultimo is None
                else ultimo["data"].strftime("%m/%Y"),
                "ultimo_dir": None if ultimo is None else ultimo["dir"],
                "ultimo_ret": None if ultimo is None else ultimo["ret"],
                "ultimo_tipo": None if ultimo is None else ultimo["tipo"],
                "ultimo_toque": ev[-1]["data"].strftime("%m/%Y"),
                "primeiro_toque": ev[0]["data"].strftime("%m/%Y"),
                "dinheiro": din,
                "dinheiro_pct": frac,
                "distancia_pct": float(dist),
            }
        )
    acima = sorted(
        [
            z
            for z in zonas
            if z["tipo"] == "resistência" and z["distancia_pct"] <= DIST_MAX_PCT
        ],
        key=lambda z: z["distancia_pct"],
    )[:MAX_POR_LADO]
    abaixo = sorted(
        [
            z
            for z in zonas
            if z["tipo"] == "suporte" and -z["distancia_pct"] <= DIST_MAX_PCT
        ],
        key=lambda z: -z["distancia_pct"],
    )[:MAX_POR_LADO]
    dentro = [z for z in zonas if z["tipo"] == "dentro"]
    escolhidas = sorted(acima + abaixo + dentro, key=lambda z: -z["preco"])
    info = {
        "atr_pct": med_atr,
        "barras": len(df),
        "inicio": df.index[0].strftime("%m/%Y"),
        "fim": df.index[-1].strftime("%m/%Y"),
        "n_total": len(zonas),
    }
    return escolhidas, info


def descrever_zona(z):
    """Frase curta (usada no relatório e no site)."""
    rot = {"resistência": "RESISTÊNCIA", "suporte": "SUPORTE", "dentro": "ZONA"}[
        z["tipo"]
    ]
    base = f"{rot} {br(z['baixo'])} a {br(z['alto'])}: {z['toques']} toques ({z['primeiro_toque']} a {z['ultimo_toque']})"
    if z["resolvidos"]:
        base += f"; depois dos toques o preço subiu {z['altas']}x, caiu {z['quedas']}x e ficou lateral {z['laterais']}x"
        if z["ultimo_data"]:
            sent = (
                "subiu"
                if z["ultimo_dir"] > 0
                else "caiu"
                if z["ultimo_dir"] < 0
                else "ficou lateral"
            )
            base += f"; última reação {z['ultimo_data']}: {sent} {abs(z['ultimo_ret']) * 100:.1f}%".replace(
                ".", ","
            )
    return base


# ----------------------------------------------------------------------
# Paredes de ordens ao vivo (livro da Binance)
# ----------------------------------------------------------------------
def paredes(par, preco, largura_pct=0.1, alcance_pct=5.0, topo=2):
    """Onde há mais dinheiro em ORDENS ABERTAS agora (até 5% do preço). Retorna lista ou None."""
    import visao_binance as vb

    liv = vb._api(f"/api/v3/depth?symbol={par}&limit=1000")
    if not isinstance(liv, dict) or not liv.get("bids") or not liv.get("asks"):
        return None
    meio = (float(liv["bids"][0][0]) + float(liv["asks"][0][0])) / 2
    larg = meio * largura_pct / 100
    out = []
    for lado, chave, sinal in (("compra", "bids", -1), ("venda", "asks", 1)):
        faixas = {}
        for p, q in liv[chave]:
            p, q = float(p), float(q)
            if abs(p / meio - 1) * 100 > alcance_pct:
                continue
            b = int(p // larg)
            f = faixas.setdefault(b, [0.0, 0.0])
            f[0] += q
            f[1] += p * q
        ranque = []
        for b, v in sorted(faixas.items(), key=lambda kv: -kv[1][1]):
            if all(abs(b - o[0]) > 4 for o in ranque):  # não repete faixas coladas
                ranque.append((b, v))
            if len(ranque) >= topo:
                break
        for b, (qtd, valor) in ranque:
            centro = (b + 0.5) * larg
            out.append(
                {
                    "lado": lado,
                    "preco": centro,
                    "baixo": b * larg,
                    "alto": (b + 1) * larg,
                    "qtd": qtd,
                    "valor": valor,
                    "distancia_pct": (centro / preco - 1) * 100,
                }
            )
    return sorted(out, key=lambda x: -x["preco"])


# ----------------------------------------------------------------------
# Seção do relatório
# ----------------------------------------------------------------------
def montar(ticker, d, intervalo, preco, passado=False, rede=True, diario_pronto=None):
    """Retorna (linhas, info). Nunca levanta erro."""
    try:
        return _montar(ticker, d, intervalo, preco, passado, rede, diario_pronto)
    except Exception as erro:
        return [
            f"  Seção indisponível ({type(erro).__name__}). O restante da análise não foi afetado."
        ], {"zonas": [], "paredes": None, "alertas": []}


def _montar(ticker, d, intervalo, preco, passado, rede, diario_pronto):
    import visao_binance as vb

    diario = (
        diario_pronto if diario_pronto is not None else carregar_diario(ticker, rede)
    )
    if diario is None and intervalo == "1d":
        diario = d
    L, alertas = [], []
    if diario is None:
        return (
            [
                "  Não foi possível obter o histórico diário deste ativo agora (sem internet ou ativo sem dados).",
                "  As zonas de preço ficam indisponíveis; o restante da análise não foi afetado.",
            ],
            {"zonas": [], "paredes": None, "alertas": []},
        )
    fim = d.index[-1] + pd.Timedelta(minutes=cfg.MIN_POR_BARRA[intervalo])
    fechado = fechados_ate(diario, fim)
    zonas, geral = calcular(fechado, preco)
    L.append(
        "  ZONAS DE PREÇO QUE JÁ IMPORTARAM (histórico diário, só barras fechadas até o momento analisado):"
    )
    if not zonas:
        L.append(
            f"  Nenhuma zona com {MIN_TOQUES}+ toques perto do preço ({geral.get('motivo', 'nada relevante nesta faixa')})."
        )
    else:
        L.append(
            f"  Base: {geral['barras']} dias ({geral['inicio']} a {geral['fim']}). "
            f"Toque = o preço entrou na faixa; resultado = o que fez nos {HORIZONTE} dias seguintes."
        )
        for z in zonas:
            marca = (
                "[R]"
                if z["tipo"] == "resistência"
                else "[S]"
                if z["tipo"] == "suporte"
                else "[*]"
            )
            pos = (
                "preço DENTRO da zona"
                if z["tipo"] == "dentro"
                else f"{z['distancia_pct']:+.1f}% do preço".replace(".", ",")
            )
            L.append(f"    {marca} {descrever_zona(z)}")
            din = (
                (
                    f"volume negociado na faixa ≈ {br_vol(z['dinheiro'])} "
                    f"({dec(z['dinheiro_pct'] * 100, 1)}% do total do período)"
                )
                if z["dinheiro_pct"] is not None
                else "sem volume neste ativo"
            )
            amostra = " | amostra pequena" if z["resolvidos"] < 3 else ""
            L.append(f"        força {z['forca']} | {pos} | {din}{amostra}")
            if z["resolvidos"]:
                L.append(
                    f"        rejeitou a zona {z['rejeicoes']}x e a rompeu {z['rompimentos']}x"
                )
        L.append(
            "  [R] resistência (acima do preço) | [S] suporte (abaixo) | [*] preço dentro da zona"
        )
        # alertas de proximidade (meio ATR diário)
        lim = 0.5 * geral["atr_pct"] * 100
        for z in zonas:
            if z["tipo"] == "dentro":
                alertas.append(
                    f"Preço DENTRO de uma zona ({br(z['baixo'])} a {br(z['alto'])}) com {z['toques']} toques."
                )
            elif abs(z["distancia_pct"]) <= lim:
                nome = "resistência" if z["tipo"] == "resistência" else "suporte"
                alertas.append(
                    f"Preço a {dec(abs(z['distancia_pct']), 1)}% de {('uma ' if nome == 'resistência' else 'um ') + nome}"
                    f" ({br(z['baixo'])} a {br(z['alto'])}) com {z['toques']} toques"
                    f"{'; amostra pequena' if z['resolvidos'] < 3 else ''}."
                )
        if alertas:
            L += ["", "  ALERTAS DE PROXIMIDADE:"] + [f"    ! {a}" for a in alertas]
    L.append(
        "  O valor mostrado é o dinheiro NEGOCIADO na faixa (volume x preço), não ordens abertas nem valor de mercado."
    )

    # ---- paredes ao vivo
    par = vb.par_binance(ticker) if (rede and ticker != "TESTE") else None
    walls = None
    L.append("")
    if par and not passado:
        walls = paredes(par, preco)
        L.append(
            "  ONDE HÁ MAIS ORDENS ABERTAS AGORA (livro da Binance, até 5% do preço, faixas de 0,1%):"
        )
        if walls:
            for w in walls:
                marca = "[C]" if w["lado"] == "compra" else "[V]"
                L.append(
                    f"    {marca} {w['lado'].upper():<6} {br(w['baixo'])} a {br(w['alto'])}: "
                    f"{br_vol(w['valor'])} USDT em ordens ({br(w['qtd'], 2)} {par[:-4]}), "
                    f"{dec(w['distancia_pct'], 2)}% do preço"
                )
                if abs(w["distancia_pct"]) <= 0.3:
                    alertas.append(
                        f"Parede de {w['lado']} muito perto: {br(w['baixo'])} a {br(w['alto'])} "
                        f"({br_vol(w['valor'])} USDT)."
                    )
            L.append(
                "  [C] ordens de compra (suporte provisório) | [V] ordens de venda (resistência provisória)."
            )
            L.append(
                "  Ordens do livro podem ser canceladas a qualquer momento: são uma pista de agora, não uma garantia."
            )
        else:
            L.append("    Livro de ordens indisponível agora.")
    elif passado:
        L.append(
            "  Ordens abertas só existem ao vivo: não aparecem em análise de data passada."
        )
    else:
        L.append(
            "  Ordens abertas ao vivo existem aqui só para cripto na Binance. Não há histórico público de ordens abertas."
        )
    L.append(
        "  Aviso: reação passada num preço não garante reação futura. Poucos toques = pouca confiança."
    )
    return L, {"zonas": zonas, "paredes": walls, "alertas": alertas, "geral": geral}
