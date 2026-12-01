"""
relatorio.py - Junta todas as análises num relatório estruturado.

montar_relatorio() devolve um objeto Relatorio com seções (título + linhas de texto),
que pode ser impresso no terminal, salvo em arquivo ou mostrado na interface.
"""

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

import analises as an
import ativos
import config as cfg
import contexto
import dados
import graficos
import indicadores as ind
import leitura as lt
import multitempo
import parecer
import pesquisa
import placar as pl
import risco as rk
import tendencia
import visao_binance
import zonas

fmt = an.fmt


@dataclass
class Relatorio:
    pedido: object
    cabecalho: list
    secoes: list = field(default_factory=list)  # [(titulo, [linhas])]
    resumo: dict = field(default_factory=dict)
    d: object = None  # dados até o momento analisado
    d_full: object = None  # dados completos
    placar_full: object = None
    caminhos: dict = field(default_factory=dict)  # arquivos salvos

    def texto(self):
        saida = list(self.cabecalho)
        for n, (titulo, linhas) in enumerate(self.secoes, 1):
            nome = f"{n}. {titulo}"
            saida += ["", nome, "-" * len(nome)] + list(linhas)
        return "\n".join(saida)


# ----------------------------------------------------------------------
# Seções "simples"
# ----------------------------------------------------------------------
def _variacao(d):
    c, u = d["Close"], d.iloc[-1]
    linhas = []
    for n in (1, 5, 20, 60):
        if len(c) > n:
            linhas.append(
                f"  Últimas {n:>2} barras: {(c.iloc[-1] / c.iloc[-1 - n] - 1) * 100:+.2f}%"
            )
    janela = c.tail(252)
    pos = (u["Close"] - janela.min()) / (janela.max() - janela.min()) * 100
    linhas.append(
        f"  Máxima / mínima (252 barras): {fmt(janela.max())} / {fmt(janela.min())}"
    )
    linhas.append(f"  Posição na faixa: {pos:.0f}% (0% = na mínima, 100% = na máxima)")
    return linhas


def _tendencia(d, ultimos_votos):
    u = d.iloc[-1]
    linhas = []
    for nome, (_, cat) in cfg.VOTOS.items():
        if cat == "tendência":
            linhas.append(f"  {lt.marca(ultimos_votos[nome])} {nome}")
    linhas.append(
        f"  Médias: 9 = {fmt(u['ema9'])} | 20 = {fmt(u['sma20'])} | 50 = {fmt(u['sma50'])}"
        + (f" | 200 = {fmt(u['sma200'])}" if pd.notna(u["sma200"]) else "")
    )
    if pd.notna(u["adx"]):
        if u["adx"] < cfg.ADX_LATERAL:
            forca = "sem tendência (lateral)"
        elif u["adx"] < 25:
            forca = "tendência fraca / em formação"
        elif u["adx"] < 40:
            forca = "tendência definida"
        else:
            forca = "tendência muito forte (atenção a exaustão)"
        linhas.append(f"  ADX (14): {u['adx']:.1f} -> {forca}")
        linhas.append(f"  DI+ = {u['di_mais']:.1f} | DI- = {u['di_menos']:.1f}")
    return linhas


def _momento(d):
    u = d.iloc[-1]
    linhas = []
    if pd.notna(u["macd_hist"]):
        direcao = "positivo" if u["macd_hist"] > 0 else "negativo"
        cresc = (
            "crescendo"
            if d["macd_hist"].iloc[-1] > d["macd_hist"].iloc[-2]
            else "diminuindo"
        )
        linhas.append(f"  MACD: histograma {direcao} e {cresc}")
    if pd.notna(u["roc"]):
        linhas.append(f"  ROC (12): {u['roc']:+.2f}% (variação nas últimas 12 barras)")
    itens = lt.classificar_osciladores(u)
    for nome, valor, z, _ in itens:
        linhas.append(f"  {nome:<16} {valor:>8.1f}   {z}")
    n_sc = sum(1 for i in itens if i[3] == 1)
    n_sv = sum(1 for i in itens if i[3] == -1)
    if n_sc >= 3:
        linhas.append(
            f"  -> {n_sc} de {len(itens)} osciladores em SOBRECOMPRA: risco de pausa ou correção."
        )
    elif n_sv >= 3:
        linhas.append(
            f"  -> {n_sv} de {len(itens)} osciladores em SOBREVENDA: possível repique."
        )
    else:
        linhas.append(
            "  -> osciladores sem extremo claro (sem sinal forte de reversão)."
        )
    if pd.notna(u["bb_pos"]):
        linhas.append(
            f"  Bollinger: preço a {u['bb_pos'] * 100:.0f}% da faixa "
            "(0% = banda inferior, 100% = superior)"
        )
    return linhas, n_sc, n_sv


def _oscilacao(d, osc):
    u = d.iloc[-1]
    linhas = [f"  Diagnóstico: {osc['regime']}"]
    if pd.notna(u["eficiencia"]):
        leit = (
            "movimento direcional"
            if u["eficiencia"] > 0.5
            else "muito vai e volta"
            if u["eficiencia"] < 0.25
            else "misto"
        )
        linhas.append(
            f"  Eficiência do movimento (20 barras): {u['eficiencia']:.2f} -> {leit}"
        )
        linhas.append(
            "    (perto de 0 = anda muito e não sai do lugar; perto de 1 = vai em linha reta)"
        )
    linhas.append(
        f"  Cruzamentos da média 20 nas últimas 30 barras: {osc['cruzamentos']}"
        + ("  -> oscila muito em torno da média" if osc["cruzamentos"] >= 6 else "")
    )
    rl = osc["rank_largura"]
    if pd.notna(rl):
        if rl <= 0.2:
            linhas.append(
                f"  Bandas de Bollinger comprimidas (menor {rl * 100:.0f}% do último ano): calmaria que "
                "costuma anteceder movimento forte, sem indicar a direção."
            )
        elif rl >= 0.8:
            linhas.append(
                f"  Bandas de Bollinger abertas (maior {rl * 100:.0f}% do último ano): volatilidade alta."
            )
        else:
            linhas.append("  Bandas de Bollinger em largura normal.")
    amp = (u["res20"] - u["sup20"]) / u["Close"] * 100
    linhas.append(
        f"  Faixa de oscilação das últimas 20 barras: {fmt(u['sup20'])} a {fmt(u['res20'])} "
        f"({amp:.1f}% do preço)"
    )
    return linhas


def _suportes(d, linhas_vwap):
    u = d.iloc[-1]
    linhas = [
        f"  Resistência 20 barras: {fmt(u['res20'])}   |   Resistência 50 barras: {fmt(u['res50'])}",
        f"  Suporte 20 barras:     {fmt(u['sup20'])}   |   Suporte 50 barras:     {fmt(u['sup50'])}",
        (
            f"  Distância até a resistência de 20: {(u['res20'] / u['Close'] - 1) * 100:.2f}% "
            f"| até o suporte de 20: {(u['Close'] / u['sup20'] - 1) * 100:.2f}%"
        ),
    ]
    return linhas + [""] + linhas_vwap


def _volatilidade_volume(d, ultimos_votos, nome_barra):
    u, c = d.iloc[-1], d["Close"]
    linhas = []
    if pd.notna(u["atr"]):
        linhas.append(
            f"  ATR (14): {fmt(u['atr'])} ({u['atr'] / u['Close'] * 100:.2f}% do preço por barra)"
        )
        linhas.append(
            "    -> movimento médio por barra; base do stop e do tamanho de posição."
        )
    if pd.notna(u["vol20"]):
        media_longa = c.pct_change().std() * 100
        cmp_ = "acima" if u["vol20"] > media_longa else "abaixo"
        linhas.append(
            f"  Volatilidade (20 barras): {u['vol20']:.2f}% ({cmp_} da média histórica de {media_longa:.2f}%)"
        )
    if u["Volume"] > 0 and pd.notna(u["vol_rel"]):
        linhas.append(f"  Volume atual: {u['vol_rel']:.2f}x a média de 20 barras")
        if pd.notna(u["obv_media"]):
            linhas.append(
                f"  {lt.marca(ultimos_votos['OBV vs sua média'])} OBV vs sua média "
                "(fluxo de volume acompanhando o preço)"
            )
        if pd.notna(u["mfi"]):
            linhas.append(
                f"  {lt.marca(ultimos_votos['MFI (14)'])} MFI (14): {u['mfi']:.1f}"
            )
    else:
        linhas.append("  Sem dados de volume confiáveis para este ativo.")
    return linhas


def _probabilidade(d, placar):
    """Retorna (linhas, confirma_historico)."""
    visoes = [
        ("Pelo placar de tendência", pl.faixa_placar(placar)),
        ("Pelo estado clássico (média 50 + RSI + MACD)", pl.assinatura_classica(d)),
    ]
    linhas, principais = [], []
    for nome_visao, sig in visoes:
        linhas.append(f"  {nome_visao}:")
        for h in cfg.HORIZONTES:
            r = pl.prob_historica(d, h, sig)
            if r is None:
                linhas.append(f"    Em {h} barra(s): sem histórico suficiente.")
                continue
            if h == cfg.HORIZONTES[-1]:
                principais.append(r)
            dif = (r["p"] - r["p_base"]) * 100
            aviso = "  [!] amostra pequena" if r["n"] < cfg.MIN_AMOSTRA else ""
            linhas.append(
                f"    Em {h} barra(s): subiu em {r['p'] * 100:.1f}% dos casos "
                f"(IC 95%: {r['ic'][0] * 100:.0f}% a {r['ic'][1] * 100:.0f}%) "
                f"| média geral {r['p_base'] * 100:.1f}% ({dif:+.1f} pts) | n = {r['n']}{aviso}"
            )
            linhas.append(
                f"      retorno médio {r['media']:+.2f}% | mediana {r['mediana']:+.2f}% "
                f"| pior {r['pior']:+.2f}% | melhor {r['melhor']:+.2f}%"
            )
        linhas.append("")
    linhas.pop()
    return linhas, principais


def _evolucao(d_full, placar_full, intervalo, barras_atras):
    n = len(d_full)
    fmt_data = "%d/%m/%Y" if intervalo == "1d" else "%d/%m %H:%M"
    if intervalo == "1d":
        passos = [("agora", 0)] + [(f"-{k}d", k) for k in (1, 2, 3, 5)]
    else:
        passos = [("agora", 0)] + [
            (f"-{k}h", k * 60 // cfg.MIN_POR_BARRA[intervalo]) for k in (1, 2, 3, 4, 6)
        ]
    linhas = []
    for rotulo, barras in passos:
        idx = n - 1 - barras
        if idx < 0 or placar_full.iloc[idx].isna().any():
            continue
        linha = placar_full.iloc[idx]
        marca_ = "  <- momento analisado" if barras == barras_atras else ""
        linhas.append(
            f"  {rotulo:<6} {d_full.index[idx]:{fmt_data}}  preço {fmt(d_full['Close'].iloc[idx]):>11}  "
            f"alta {linha['alta'] * 100:3.0f}% | baixa {linha['baixa'] * 100:3.0f}% "
            f"| neutra {linha['neutra'] * 100:3.0f}%{marca_}"
        )
    if barras_atras > 0 and all(b != barras_atras for _, b in passos):
        idx = n - 1 - barras_atras
        if idx >= 0 and not placar_full.iloc[idx].isna().any():
            linha = placar_full.iloc[idx]
            linhas.append(
                f"  {'análise':<6} {d_full.index[idx]:{fmt_data}}  preço {fmt(d_full['Close'].iloc[idx]):>11}  "
                f"alta {linha['alta'] * 100:3.0f}% | baixa {linha['baixa'] * 100:3.0f}% "
                f"| neutra {linha['neutra'] * 100:3.0f}%  <- momento analisado"
            )
    if barras_atras <= 0:
        return linhas
    atual, antes = placar_full.iloc[-1], placar_full.iloc[n - 1 - barras_atras]
    saldo_antes = antes["alta"] - antes["baixa"]
    mudanca = (atual["alta"] - atual["baixa"]) - saldo_antes
    txt = (
        "praticamente igual ao do momento analisado"
        if abs(mudanca) < 0.10
        else "mais altista do que no momento analisado"
        if mudanca > 0
        else "mais baixista do que no momento analisado"
    )
    linhas.append("")
    linhas.append(
        f"  Placar de agora: {txt} ({mudanca * 100:+.0f} pts no saldo alta-baixa)."
    )
    seg = d_full["Close"].iloc[n - 1 - barras_atras :]
    var = (seg.iloc[-1] / seg.iloc[0] - 1) * 100
    maxima = d_full["High"].iloc[n - barras_atras :].max()
    minima = d_full["Low"].iloc[n - barras_atras :].min()
    linhas.append(
        f"  Desde então: o preço foi de {fmt(seg.iloc[0])} para {fmt(seg.iloc[-1])} ({var:+.2f}%), "
        f"com máxima de {fmt(maxima)} e mínima de {fmt(minima)}."
    )
    if saldo_antes > 0.15:
        linhas.append(
            f"  O placar da época apontava ALTA e o preço {'subiu' if var > 0 else 'caiu'}: "
            f"{'acertou' if var > 0 else 'errou'} a direção."
        )
    elif saldo_antes < -0.15:
        linhas.append(
            f"  O placar da época apontava BAIXA e o preço {'caiu' if var < 0 else 'subiu'}: "
            f"{'acertou' if var < 0 else 'errou'} a direção."
        )
    else:
        linhas.append("  O placar da época estava neutro (sem direção clara).")
    linhas.append(
        "  Um único caso não prova nada: para medir acerto de verdade, use o backtest.py."
    )
    return linhas


# ----------------------------------------------------------------------
# Checklist de confluência
# ----------------------------------------------------------------------
def montar_checklist(
    dir_, adx, mtf_saldo, mtf_ok, estr, vwap, div, n_sc, n_sv, alerta24, hist_confirma
):
    """Lista de (texto, True/False/None). None = não avaliado."""
    if dir_ == 0:
        return []
    lado = "alta" if dir_ == 1 else "baixa"
    itens = [
        (f"Placar com direção clara de {lado}", True),
        (
            "Intervalos maiores alinhados com a direção",
            (np.sign(mtf_saldo) == dir_ and abs(mtf_saldo) > 0.15) if mtf_ok else None,
        ),
        ("Estrutura de topos e fundos confirma", estr == dir_),
        ("Preço do lado certo da VWAP", vwap == dir_ if vwap != 0 else None),
        ("Sem divergência contra a direção", div != -dir_),
        (
            "Osciladores não esticados contra a direção",
            (n_sc < 3) if dir_ == 1 else (n_sv < 3),
        ),
        (
            "Mercado em tendência (ADX >= 20), não lateral",
            bool(adx >= cfg.ADX_LATERAL) if pd.notna(adx) else None,
        ),
        ("Sem evento de alto impacto nas próximas 24h", not alerta24),
        ("Histórico de situações parecidas confirma", hist_confirma),
    ]
    return [(texto, None if v is None else bool(v)) for texto, v in itens]


# ----------------------------------------------------------------------
# Montagem
# ----------------------------------------------------------------------
def montar_relatorio(pedido, df):
    ticker, intervalo = pedido.ticker, pedido.intervalo
    nome_ativo = pedido.nome or ativos.nome_do_ativo(ticker, rede=not pedido.rapido)
    ativo_txt = ativos.rotulo(ticker, nome_ativo)  # "Bitcoin (BTC-USD)"
    barras_atras = pedido.barras_atras
    nome_barra = cfg.INTERVALOS[intervalo][1]
    fmt_data = "%d/%m/%Y" if intervalo == "1d" else "%d/%m/%Y %H:%M"

    d_full = ind.calcular_indicadores(df, intervalo)
    d = d_full.iloc[: len(d_full) - barras_atras] if barras_atras else d_full
    votos_full = pl.calcular_votos(d_full)
    placar_full = pl.calcular_placar(d_full, votos_full)
    votos, placar = votos_full.iloc[: len(d)], placar_full.iloc[: len(d)]
    p, ultimos_votos = placar.iloc[-1], votos.iloc[-1]
    u = d.iloc[-1]
    osc = lt.analisar_oscilacao(d)
    dir_ = pl.direcao(p)

    # ---- análise de uma data passada: nada de "agora" misturado no contexto
    passado = barras_atras > 0 and (d_full.index[-1] - d.index[-1]) > pd.Timedelta(
        hours=24
    )
    ref = None
    if passado:
        ref = d.index[-1]
        ref = (
            ref.tz_localize("America/Sao_Paulo")
            if ref.tzinfo is None
            else ref.tz_convert("America/Sao_Paulo")
        )
        if intervalo == "1d":
            ref = ref + pd.Timedelta(hours=23, minutes=59)

    # ---- análises do gráfico
    l_vwap, v_vwap = an.vwap_e_pivos(d, intervalo)
    l_estr, v_estr = an.estrutura_mercado(d)
    l_cand, _v_cand = an.padroes_candle(d)
    l_div, v_div = an.divergencias(d)
    l_fib, _ = an.fibonacci(d)
    l_sess, _ = an.sessoes_e_horario(d, intervalo, ticker)
    l_mom, n_sc, n_sv = _momento(d)

    # ---- vários intervalos
    if pedido.rapido:
        l_mtf, mtf_saldo, mtf_rot, mtf_ok = (
            ["Modo rápido: outros intervalos não consultados."],
            0.0,
            "n/d",
            False,
        )
        detalhe_mtf = []
    else:
        corte = None
        if barras_atras:
            corte = d.index[-1] + pd.Timedelta(minutes=cfg.MIN_POR_BARRA[intervalo])
        detalhe_mtf = []
        l_mtf, mtf_saldo, mtf_rot, mtf_ok = multitempo.analisar_mtf(
            ticker, corte, detalhe_mtf
        )

    # ---- contexto externo
    l_cal, alerta24 = contexto.calendario(ticker, pedido.rapido, ref)
    l_corr = (
        ["Modo rápido: correlações não consultadas."]
        if pedido.rapido
        else contexto.correlacoes(ticker, d, intervalo, ate=ref)
    )
    sent_info = {}
    if passado:
        l_sent = [
            "Sentimento (manchetes, Medo e Ganância, funding rate) só existe em tempo real.",
            "Para uma data passada ele não é mostrado, para não misturar o presente com o passado.",
        ]
    else:
        l_sent = contexto.sentimento(ticker, pedido.rapido, sent_info)

    # ---- probabilidade, evolução, risco, cenários, dados
    l_prob, principais = _probabilidade(d, placar)
    saldo = p["alta"] - p["baixa"]
    confirma = any(
        r["n"] >= cfg.MIN_AMOSTRA
        and (
            (saldo > 0.15 and r["p"] > r["p_base"] + 0.03)
            or (saldo < -0.15 and r["p"] < r["p_base"] - 0.03)
        )
        for r in principais
    )
    l_evo = _evolucao(d_full, placar_full, intervalo, barras_atras)
    l_risco, plano = rk.plano_risco(d, p, ticker, pedido.capital, pedido.risco_pct)
    l_cen = rk.cenarios(d)
    avisos_dados = dados.qualidade_dados(df, intervalo, ticker)
    l_dados = [f"  - {a}" for a in avisos_dados] or [
        "  Sem problemas detectados nos dados."
    ]
    fonte = getattr(df, "attrs", {}).get("fonte")
    if fonte and ticker != "TESTE":
        try:
            agora_f = (
                pd.Timestamp.now(tz=df.index.tz)
                if df.index.tz is not None
                else pd.Timestamp.now()
            )
            idade = (agora_f - df.index[-1]).total_seconds() / 60
            idade_txt = (
                f" | início da barra mais recente há {idade:.0f} min"
                if idade < 1440
                else ""
            )
        except Exception:
            idade_txt = ""
        l_dados.insert(0, f"  Fonte dos dados: {fonte}{idade_txt}")
    l_dados.append(
        f"  Barras: {len(df)} | de {df.index[0]:%d/%m/%Y} a {df.index[-1]:%d/%m/%Y}"
    )

    # ---- checklist
    itens = montar_checklist(
        dir_,
        u["adx"],
        mtf_saldo,
        mtf_ok,
        v_estr,
        v_vwap,
        v_div,
        n_sc,
        n_sv,
        alerta24,
        confirma,
    )
    avaliados = [i for i in itens if i[1] is not None]
    ok = sum(1 for _, v in avaliados if v)

    # ---- pesquisa: notícias, eventos, fundamentos e macro (contexto; só tempo real)
    l_pesq, info_pesq = pesquisa.montar(ticker, nome_ativo, passado, pedido.rapido)

    # ---- ferramentas de tendência e parecer final
    itens_t = tendencia.quadro(d, v_estr, mtf_saldo, mtf_ok)
    idx_t, _, _, _, rot_idx = tendencia.indice(itens_t)
    l_quadro = tendencia.linhas_quadro(itens_t)
    ctx = {
        "dir_placar": dir_,
        "placar": p,
        "indice": idx_t,
        "indice_rotulo": rot_idx,
        "mtf_ok": mtf_ok,
        "mtf_saldo": mtf_saldo,
        "mtf_rotulo": mtf_rot,
        "detalhe_mtf": detalhe_mtf,
        "v_estr": v_estr,
        "v_vwap": v_vwap,
        "v_div": v_div,
        "ultimos_votos": ultimos_votos,
        "tem_volume": bool(u["Volume"] > 0 and pd.notna(u["vol_rel"])),
        "sent": sent_info,
        "confirma": confirma,
        "alerta24": alerta24,
        "n_sc": n_sc,
        "n_sv": n_sv,
        "adx": u["adx"],
        "u": u,
        "calibracao": parecer.calibracao_do_ativo(d, placar),
        "pesquisa": info_pesq,
    }
    l_parecer, res_parecer = parecer.montar_parecer(ctx)
    if info_pesq.get("disponivel"):
        rs = info_pesq.get("resumo_noticias") or {}
        mac = info_pesq.get("macro") or {}
        txt = []
        if rs.get("n", 0) >= 5:
            txt.append(
                f"notícias {'positivas' if rs['vies'] > 0 else 'negativas' if rs['vies'] < 0 else 'mistas'}"
            )
        if mac:
            txt.append("macro " + mac["rotulo"].lower())
        l_parecer = list(l_parecer) + [
            "",
            "  PESQUISA (contexto): "
            + (" | ".join(txt) if txt else "sem dados suficientes")
            + (
                ". Entra na pontuação (PESQUISA_NO_PARECER ligado)."
                if cfg.PESQUISA_NO_PARECER
                else ". Fica FORA da pontuação: ainda não existe medição de que melhora o acerto."
            ),
        ]

    # ---- visão do gráfico estilo Binance (MA 7/25/99, gatilhos, livro, trades)
    l_bin, info_bin = visao_binance.montar(
        ticker, d, intervalo, passado, not pedido.rapido
    )

    # ---- zonas de preço históricas e paredes de ordens ao vivo
    l_zonas, info_zonas = zonas.montar(
        ticker, d, intervalo, float(u["Close"]), passado, not pedido.rapido
    )

    # ---- cabeçalho
    cab = [
        "=" * 70,
        f" ANÁLISE: {ativo_txt}  |  barras de {nome_barra}  |  {len(d)} barras de histórico",
    ]
    if barras_atras:
        cab.append(
            f" Mercado como estava em: {d.index[-1]:{fmt_data}} "
            f"({barras_atras} barra(s) antes do último dado)"
        )
    cab += [f" Último dado disponível: {d_full.index[-1]:{fmt_data}}", "=" * 70]

    rotulo = pl.rotulo_tendencia(p)
    resumo_linhas = [
        f"  Ativo: {ativo_txt}",
        f"  Preço no momento analisado: {fmt(u['Close'])}",
        f"  Tendência dominante: {rotulo}",
        f"  Placar: alta {p['alta'] * 100:.0f}% | baixa {p['baixa'] * 100:.0f}% | neutra {p['neutra'] * 100:.0f}%",
        f"  Regime: {osc['regime']}",
        f"  Intervalos: {mtf_rot}",
        f"  Índice de tendência (ferramentas): {idx_t:+.0f} de -100 a +100 -> {rot_idx}",
        (
            f"  Gatilhos do gráfico (MA 7/25/99): {info_bin.get('gatilhos_alta', 0)} de alta | "
            f"{info_bin.get('gatilhos_baixa', 0)} de baixa (veja a seção 'Visão do gráfico')"
        ),
        *(
            [
                (
                    f"  Pesquisa: {info_pesq['resumo_noticias']['positivas']} notícias positivas, "
                    f"{info_pesq['resumo_noticias']['negativas']} negativas (contexto, veja a seção 'Pesquisa')"
                )
            ]
            if info_pesq.get("disponivel") and info_pesq.get("resumo_noticias")
            else []
        ),
        *[f"  ZONA DE PREÇO: {a}" for a in info_zonas.get("alertas", [])[:3]],
        (
            f"  PARECER FINAL: {res_parecer['lado']} | confiança {res_parecer['confianca']} "
            f"({res_parecer['n_favor']} de {res_parecer['n_avaliados']} fatores a favor)"
        ),
    ]
    if avaliados:
        resumo_linhas.append(
            f"  Checklist de confluência: {ok} de {len(avaliados)} itens a favor da direção"
        )
    elif dir_ == 0:
        resumo_linhas.append(
            "  Checklist de confluência: não se aplica (placar sem direção clara)"
        )
    if passado:
        resumo_linhas.append(
            "  Modo histórico: só entram dados até o momento escolhido (sem olhar o futuro)."
        )
    if alerta24:
        resumo_linhas.append(
            "  ATENÇÃO: evento econômico de alto impacto nas próximas 24h."
        )
    if avisos_dados and ticker != "TESTE":
        resumo_linhas.append(
            f"  Dados: {len(avisos_dados)} aviso(s), veja a seção 'Qualidade dos dados'."
        )

    # ---- placar final
    final = [
        f"  ALTA    {pl.barra_ascii(p['alta'])} {p['alta'] * 100:5.1f}%",
        f"  BAIXA   {pl.barra_ascii(p['baixa'])} {p['baixa'] * 100:5.1f}%",
        f"  NEUTRA  {pl.barra_ascii(p['neutra'])} {p['neutra'] * 100:5.1f}%",
        "",
        f"  >>> {rotulo}",
        f"  >>> Regime: {osc['regime']}",
        f"  >>> Intervalos: {mtf_rot}",
    ]
    final.append(
        "  >>> O histórico de situações parecidas aponta para o mesmo lado do placar."
        if confirma
        else "  >>> O histórico NÃO confirma claramente o placar (ou amostra pequena): cautela."
    )
    if n_sc >= 3 and saldo > 0:
        final.append(
            "  >>> Alerta: tendência de alta com osciladores esticados (sobrecomprado)."
        )
    if n_sv >= 3 and saldo < 0:
        final.append(
            "  >>> Alerta: tendência de baixa com osciladores esticados (sobrevendido)."
        )
    if itens:
        final += ["", f"  CHECKLIST DE CONFLUÊNCIA ({ok} de {len(avaliados)} a favor):"]
        for texto, v in itens:
            final.append(
                f"    {'[OK]' if v else '[--]' if v is False else '[??]'} {texto}"
            )
        final.append(
            "    [OK] = a favor | [--] = contra ou ausente | [??] = não avaliado"
        )
    final += [
        "",
        "  Como ler: cada indicador vota em alta, baixa ou neutro com um peso. O % é a fatia do peso",
        "  total de cada lado. Em mercado lateral (ADX baixo), os indicadores de tendência perdem",
        "  metade do peso para a NEUTRA. Placar alto = indicadores concordando, não garantia.",
    ]

    avisos = [
        "  - Frequência histórica não é previsão; o passado pode não se repetir.",
        "  - Não considera notícias de última hora, balanços nem decisões políticas.",
        "  - Amostras vizinhas se sobrepõem: a confiança real é menor que o IC mostra.",
        "  - Indicadores técnicos erram, principalmente em mercado lateral.",
        "  - O placar só vale o que o backtest.py mostrar para o ativo que você opera.",
        "  - Material educativo, não é recomendação de investimento. Teste em conta demo primeiro.",
    ]

    secoes = [
        ("RESUMO", resumo_linhas),
        ("VARIAÇÃO RECENTE", _variacao(d)),
        ("TENDÊNCIA", _tendencia(d, ultimos_votos)),
        ("FERRAMENTAS DE MEDIÇÃO DE TENDÊNCIA", l_quadro),
        (
            "VISÃO DO GRÁFICO (ESTILO BINANCE): MÉDIAS, VOLUME, GATILHOS E AO VIVO",
            l_bin,
        ),
        ("MOMENTO E OSCILADORES", l_mom),
        ("OSCILAÇÃO E REGIME DE MERCADO", _oscilacao(d, osc)),
        ("SUPORTES, RESISTÊNCIAS, VWAP E PIVÔS", _suportes(d, l_vwap)),
        ("ZONAS DE PREÇO QUE JÁ IMPORTARAM E ORDENS ABERTAS", l_zonas),
        (
            "ESTRUTURA, CANDLES, DIVERGÊNCIAS E FIBONACCI",
            l_estr + [""] + l_cand + [""] + l_div + [""] + l_fib,
        ),
        ("VÁRIOS INTERVALOS (ALINHAMENTO)", l_mtf),
        ("VOLATILIDADE E VOLUME", _volatilidade_volume(d, ultimos_votos, nome_barra)),
        ("SESSÃO E HORÁRIO", l_sess),
        ("CALENDÁRIO DE EVENTOS", l_cal),
        ("CORRELAÇÕES E AMBIENTE DE RISCO", l_corr),
        ("SENTIMENTO", l_sent),
        ("PESQUISA: NOTÍCIAS, EVENTOS E O QUE PODE MOVER O MERCADO", l_pesq),
        ("PROBABILIDADE HISTÓRICA (situações parecidas com a atual)", l_prob),
        ("EVOLUÇÃO: COMO O MERCADO ESTAVA ANTES vs AGORA", l_evo),
        ("PLANO DE RISCO (stop, alvo e tamanho da posição)", l_risco),
        ("CENÁRIOS: E SE O PREÇO...", l_cen),
        ("QUALIDADE DOS DADOS", l_dados),
        ("TENDÊNCIA DO MERCADO (PLACAR FINAL)", final),
        ("PARECER FINAL: QUAL LADO SEGUIR", l_parecer),
        ("AVISOS", avisos),
    ]
    resumo = {
        "ticker": ticker,
        "nome": nome_ativo or "",
        "ativo": ativo_txt,
        "intervalo": intervalo,
        "momento": f"{d.index[-1]:{fmt_data}}",
        "preco": float(u["Close"]),
        "rotulo": rotulo,
        "alta": float(p["alta"]),
        "baixa": float(p["baixa"]),
        "neutra": float(p["neutra"]),
        "regime": osc["regime"],
        "mtf": mtf_rot,
        "checklist": f"{ok}/{len(avaliados)}" if avaliados else "n/a",
        "direcao": dir_,
        "plano": plano,
        "alerta24": alerta24,
        "indice": idx_t,
        "indice_rotulo": rot_idx,
        "itens_tendencia": itens_t,
        "detalhe_mtf": detalhe_mtf,
        "parecer": res_parecer,
        "visao_binance": info_bin,
        "zonas": info_zonas,
        "pesquisa": info_pesq,
    }
    return Relatorio(pedido, cab, secoes, resumo, d, d_full, placar_full)


# ----------------------------------------------------------------------
# Salvar em arquivo
# ----------------------------------------------------------------------
def _nome_seguro(txt):
    return re.sub(r"[^A-Za-z0-9_-]", "_", txt)


def salvar(rel, gerar_grafico=None):
    """Salva texto, gráfico (opcional) e uma linha no historico.csv. Retorna os caminhos."""
    pasta = Path(cfg.PASTA_SAIDA)
    pasta.mkdir(parents=True, exist_ok=True)
    agora = pd.Timestamp.now()
    base = f"{_nome_seguro(rel.resumo['ticker'])}_{rel.resumo['intervalo']}_{agora:%Y%m%d_%H%M%S}"

    caminho_txt = pasta / f"{base}.txt"
    caminho_txt.write_text(rel.texto(), encoding="utf-8")
    rel.caminhos["texto"] = str(caminho_txt)

    if gerar_grafico is None:
        gerar_grafico = cfg.GERAR_GRAFICO
    if gerar_grafico:
        try:
            png = graficos.gerar_grafico(rel, str(pasta / f"{base}.png"))
            if png:
                rel.caminhos["grafico"] = png
        except Exception as erro:
            rel.caminhos["grafico_erro"] = str(erro)

    if gerar_grafico:
        try:
            painel = graficos.gerar_painel(rel, str(pasta / f"{base}_painel.png"))
            if painel:
                rel.caminhos["painel"] = painel
        except Exception as erro:
            rel.caminhos["painel_erro"] = str(erro)

    hist = pasta / "historico.csv"
    if (
        hist.exists()
        and "lado_favorecido" not in hist.read_text(encoding="utf-8").splitlines()[0]
    ):
        hist.replace(
            pasta / f"historico_antigo_{agora:%Y%m%d_%H%M%S}.csv"
        )  # formato antigo, sem as colunas novas
    novo = not hist.exists()
    r = rel.resumo
    with open(hist, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(
                [
                    "executado_em",
                    "ticker",
                    "nome",
                    "intervalo",
                    "momento_analisado",
                    "preco",
                    "rotulo",
                    "alta_%",
                    "baixa_%",
                    "neutra_%",
                    "regime",
                    "intervalos",
                    "checklist",
                    "indice_tendencia",
                    "lado_favorecido",
                    "confianca",
                ]
            )
        w.writerow(
            [
                f"{agora:%Y-%m-%d %H:%M:%S}",
                r["ticker"],
                r["nome"],
                r["intervalo"],
                r["momento"],
                f"{r['preco']:.6g}",
                r["rotulo"],
                f"{r['alta'] * 100:.0f}",
                f"{r['baixa'] * 100:.0f}",
                f"{r['neutra'] * 100:.0f}",
                r["regime"],
                r["mtf"],
                r["checklist"],
                f"{r['indice']:.0f}",
                r["parecer"]["lado"],
                r["parecer"]["confianca"],
            ]
        )
    rel.caminhos["historico"] = str(hist)
    return rel.caminhos
