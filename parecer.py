"""
parecer.py - PARECER FINAL: junta todo o estudo e diz qual lado é o mais favorecido (compra, venda
ou aguardar), com que confiança, o que está a favor e contra, onde a leitura deixa de valer e como sair.

Duas partes bem separadas:
  1) DIREÇÃO: cada fator vota (+1 alta, -1 baixa, 0 neutro). O lado é o da maioria.
  2) CONFIANÇA: depende da concordância entre os fatores E de uma conferência no histórico deste
     mesmo ativo/intervalo: o placar realmente separou subidas de quedas? Se não separou, a confiança
     é limitada a BAIXA, por mais fatores que concordem.
Não é recomendação de investimento: é um resumo organizado para você decidir.
"""

import pandas as pd

import config as cfg
from analises import fmt

LIMITE_LADO = 0.25  # |score| mínimo para indicar um lado
NIVEIS = ["BAIXA", "MÉDIA", "ALTA"]
HORIZONTE_CALIBRACAO = 5


def _sinal(x):
    return 0 if x is None or pd.isna(x) or x == 0 else (1 if x > 0 else -1)


# ----------------------------------------------------------------------
# Conferência no histórico deste ativo
# ----------------------------------------------------------------------
def calibracao_do_ativo(d, placar):
    """
    O placar separou subidas de quedas NESTE ativo e intervalo (dados até o momento analisado)?
    Retorna (codigo, texto): codigo em {"separa", "nao_separa", "poucos"}.
    """
    import conferir_mercado as cm

    saldo = (placar["alta"] - placar["baixa"]).iloc[250:]
    if len(saldo) < 600:
        return "poucos", "poucos dados no histórico para conferir o placar neste ativo"
    h = HORIZONTE_CALIBRACAO
    fwd = (d["Close"].shift(-h) / d["Open"].shift(-1) - 1).iloc[250:]
    texto = cm.veredito_calibracao(cm.calibrar(saldo, fwd))
    if texto.startswith("SEPARA"):
        return "separa", texto
    if texto.startswith("NÃO SEPARA"):
        return "nao_separa", texto
    return "poucos", texto


# ----------------------------------------------------------------------
# Fatores
# ----------------------------------------------------------------------
def _voto_sentimento(sent):
    """+1/-1/0, ou None sem dado. Usa Medo e Ganância (tendência de 1 dia) e tom das manchetes."""
    if not sent:
        return None, None
    partes, textos = [], []
    if "fng_hoje" in sent:
        dif = sent["fng_hoje"] - sent["fng_ontem"]
        partes.append(_sinal(dif) if abs(dif) >= 2 else 0)
        textos.append(f"Medo e Ganância {sent['fng_hoje']} (ontem {sent['fng_ontem']})")
    if "tom" in sent:
        partes.append(_sinal(sent["tom"]))
        textos.append(
            "manchetes "
            + (
                "positivas"
                if sent["tom"] > 0
                else "negativas"
                if sent["tom"] < 0
                else "neutras"
            )
        )
    if not partes:
        return None, None
    return _sinal(sum(partes)), "; ".join(textos)


def fatores(ctx):
    """Lista de (nome, voto ou None, texto)."""
    f = []
    d_placar = ctx["dir_placar"]
    p = ctx["placar"]
    f.append(
        (
            "Placar de 14 indicadores",
            d_placar,
            f"alta {p['alta'] * 100:.0f}% | baixa {p['baixa'] * 100:.0f}% | neutra {p['neutra'] * 100:.0f}%",
        )
    )
    idx = ctx["indice"]
    f.append(
        (
            "Ferramentas de tendência (índice)",
            _sinal(idx) if abs(idx) >= 20 else 0,
            f"índice {idx:+.0f} ({ctx['indice_rotulo']})",
        )
    )
    if ctx["mtf_ok"]:
        s = ctx["mtf_saldo"]
        f.append(
            (
                "Alinhamento de intervalos",
                _sinal(s) if abs(s) > 0.15 else 0,
                ctx["mtf_rotulo"],
            )
        )
    else:
        f.append(("Alinhamento de intervalos", None, "não consultado"))
    f.append(
        (
            "Estrutura de topos e fundos",
            ctx["v_estr"],
            {
                1: "topos e fundos ascendentes",
                -1: "topos e fundos descendentes",
                0: "mista",
            }[_sinal(ctx["v_estr"])],
        )
    )
    if ctx["v_vwap"] in (1, -1):
        f.append(
            (
                "Preço vs VWAP",
                ctx["v_vwap"],
                "acima da VWAP" if ctx["v_vwap"] > 0 else "abaixo da VWAP",
            )
        )
    else:
        f.append(("Preço vs VWAP", None, "sem VWAP confiável"))
    u = ctx["ultimos_votos"]
    if ctx["tem_volume"]:
        v = _sinal(_sinal(u.get("OBV vs sua média")) + _sinal(u.get("MFI (14)")))
        f.append(
            (
                "Fluxo de volume (OBV e MFI)",
                v,
                "volume acompanha a alta"
                if v > 0
                else "volume acompanha a baixa"
                if v < 0
                else "volume sem direção",
            )
        )
    else:
        f.append(("Fluxo de volume (OBV e MFI)", None, "sem volume confiável"))
    vs, txt = _voto_sentimento(ctx.get("sent"))
    f.append(
        ("Sentimento", vs, txt or "indisponível (só tempo real, cripto e manchetes)")
    )
    pq = ctx.get("pesquisa") or {}
    if cfg.PESQUISA_NO_PARECER and pq.get(
        "disponivel"
    ):  # opcional: desligado por padrão (ainda não medido)
        vn = pq.get("vies_noticias")
        f.append(
            (
                "Notícias (leitura automática)",
                vn,
                "tom positivo"
                if vn and vn > 0
                else "tom negativo"
                if vn and vn < 0
                else ("tom misto" if vn == 0 else "poucas manchetes"),
            )
        )
        vm = pq.get("voto_macro")
        mac = pq.get("macro") or {}
        f.append(
            (
                "Ambiente macro de risco",
                vm,
                mac.get("rotulo", "indisponível").lower()
                if vm is not None
                else "não se aplica ou indisponível",
            )
        )
    if d_placar != 0:
        f.append(
            (
                "Histórico de situações parecidas",
                d_placar if ctx["confirma"] else 0,
                "confirma o placar"
                if ctx["confirma"]
                else "não confirma claramente (ou amostra pequena)",
            )
        )
    else:
        f.append(("Histórico de situações parecidas", None, "placar sem direção clara"))
    f.append(
        (
            "Divergências entre preço e osciladores",
            ctx["v_div"],
            "divergência de alta"
            if ctx["v_div"] > 0
            else "divergência de baixa"
            if ctx["v_div"] < 0
            else "nenhuma relevante",
        )
    )
    return f


# ----------------------------------------------------------------------
# Parecer
# ----------------------------------------------------------------------
def montar_parecer(ctx):
    """Retorna (linhas, resumo)."""
    fs = fatores(ctx)
    aval = [(n, v, t) for n, v, t in fs if v is not None]
    n_av = len(aval)
    score = sum(v for _, v, _ in aval) / n_av if n_av else 0.0
    # só indica um lado se a pontuação passa do limite E a maioria dos fatores concorda E há poucos contra
    lado_n, vies = 0, 0
    if abs(score) >= LIMITE_LADO:
        cand = 1 if score > 0 else -1
        a_fav = sum(1 for _, v, _ in aval if v == cand)
        contra_n = sum(1 for _, v, _ in aval if v == -cand)
        if a_fav >= n_av / 2 and a_fav > 2 * contra_n:
            lado_n = cand
        else:
            vies = cand
    lado = {1: "COMPRA", -1: "VENDA", 0: "AGUARDAR"}[lado_n]
    favor = [(n, t) for n, v, t in aval if lado_n != 0 and v == lado_n]
    contra = [(n, t) for n, v, t in aval if lado_n != 0 and v == -lado_n]
    neutros = (
        [(n, t) for n, v, t in aval if v == 0]
        if lado_n != 0
        else [(n, t) for n, v, t in aval]
    )
    sem_dado = [n for n, v, _ in fs if v is None]

    # --- confiança: concordância, limitada pela conferência no histórico e por riscos
    forca = abs(score)
    nivel = 2 if forca >= 0.55 else 1 if forca >= 0.35 else 0
    motivos = []
    cod, texto_cal = ctx["calibracao"]
    if cod == "nao_separa":
        nivel = 0
        motivos.append(
            "no histórico deste ativo o placar NÃO separou subidas de quedas"
        )
    elif cod == "poucos":
        nivel = min(nivel, 1)
        motivos.append("histórico insuficiente para conferir o placar neste ativo")
    if ctx["alerta24"]:
        nivel = max(0, nivel - 1)
        motivos.append("evento econômico de alto impacto nas próximas 24h")
    adx = ctx["adx"]
    if pd.notna(adx) and adx < cfg.ADX_LATERAL:
        nivel = max(0, nivel - 1)
        motivos.append("mercado lateral (ADX baixo)")
    if lado_n == 0:
        nivel = 0
    confianca = NIVEIS[nivel]

    L = []
    if lado_n == 0:
        L.append("  >>> LADO MAIS FAVORECIDO: AGUARDAR (sem lado claro)")
        L.append(
            "  >>> Os fatores se dividem: nenhuma tendência se destaca o bastante para ser seguida."
        )
        if vies:
            n_v = sum(1 for _, v, _ in aval if v == vies)
            L.append(
                f"  Há um viés leve de {'ALTA' if vies > 0 else 'BAIXA'} ({n_v} de {n_av} fatores), "
                "mas é insuficiente para seguir: faltam fatores concordando."
            )
    else:
        tend = "ALTA" if lado_n > 0 else "BAIXA"
        L.append(f"  >>> LADO MAIS FAVORECIDO: {lado} (seguir a tendência de {tend})")
        L.append(
            f"  >>> Confiança: {confianca}   |   {len(favor)} de {n_av} fatores a favor, {len(contra)} contra, "
            f"{len(neutros)} neutros"
        )
    L.append(f"  Pontuação dos fatores: {score * 100:+.0f} (de -100 a +100)")
    L += ["", "  FATORES A FAVOR:" if lado_n != 0 else "  FATORES AVALIADOS:"]
    if lado_n != 0:
        L += [f"    [OK] {n}: {t}" for n, t in favor] or ["    (nenhum)"]
        L += ["", "  FATORES CONTRA:"]
        L += [f"    [--] {n}: {t}" for n, t in contra] or ["    (nenhum)"]
        L += ["", "  NEUTROS / SEM FORÇA:"]
        L += [f"    [=] {n}: {t}" for n, t in neutros] or ["    (nenhum)"]
    else:
        L += [
            f"    {'[+]' if v > 0 else '[-]' if v < 0 else '[=]'} {n}: {t}"
            for n, v, t in aval
        ]
    if sem_dado:
        L.append(f"    [ ] Sem dado: {', '.join(sem_dado)}")

    # --- validação
    L += ["", "  VALIDAÇÃO NESTE ATIVO E INTERVALO (histórico):", f"    {texto_cal}"]
    if cod == "nao_separa":
        L.append(
            "    -> As porcentagens do placar não são probabilidades reais aqui. Use este parecer como leitura "
            "de contexto, não como previsão."
        )
    if motivos:
        L += ["", "  O QUE REDUZ A CONFIANÇA:"] + [f"    - {m}" for m in motivos]

    # --- cuidados
    cuid = []
    if ctx["n_sc"] >= 3 and lado_n > 0:
        cuid.append(
            "osciladores esticados (sobrecomprado): a alta pode pausar; prefira esperar um recuo"
        )
    if ctx["n_sv"] >= 3 and lado_n < 0:
        cuid.append(
            "osciladores esticados (sobrevendido): a queda pode pausar; cuidado com repiques"
        )
    sent = ctx.get("sent") or {}
    if lado_n > 0 and sent.get("funding_pct", 0) > 0.03:
        cuid.append(
            "funding alto: muita gente comprada com alavancagem (risco de liquidação em cascata)"
        )
    if lado_n < 0 and sent.get("funding_pct", 0) < -0.01:
        cuid.append("funding negativo: muitos vendidos (risco de repique forçado)")
    if sent.get("fng_hoje", 50) >= 80 and lado_n > 0:
        cuid.append("ganância extrema no mercado cripto")
    if sent.get("fng_hoje", 50) <= 20 and lado_n < 0:
        cuid.append("medo extremo no mercado cripto")
    mtf = ctx.get("detalhe_mtf") or []
    if (
        len(mtf) >= 2
        and mtf[0]["dir"]
        and mtf[-1]["dir"]
        and mtf[0]["dir"] != mtf[-1]["dir"]
    ):
        maior = "ALTA" if mtf[-1]["dir"] > 0 else "BAIXA"
        cuid.append(
            f"o intervalo menor vai contra o maior ({maior}): operar a favor do maior costuma ser mais seguro"
        )
    if cuid:
        L += ["", "  CUIDADOS:"] + [f"    - {c}" for c in cuid]

    # --- referências práticas
    u = ctx["u"]
    atr = u["atr"]
    if lado_n != 0 and pd.notna(atr) and atr > 0:
        preco = u["Close"]
        stop = preco - lado_n * cfg.ATR_STOP * atr
        alvo = preco + lado_n * cfg.ATR_ALVO * atr
        L += [
            "",
            f"  REFERÊNCIAS PARA {lado}:",
            (
                f"    Entrada de referência: {fmt(preco)} | stop: {fmt(stop)} ({cfg.ATR_STOP:g} ATR) | "
                f"alvo: {fmt(alvo)} ({cfg.ATR_ALVO:g} ATR)"
            ),
        ]
        nivel_st = (
            u["st_nivel"]
            if pd.notna(u.get("st_dir")) and u["st_dir"] == lado_n
            else None
        )
        inval = f"fechamento {'abaixo' if lado_n > 0 else 'acima'} de {fmt(stop)}"
        if nivel_st is not None:
            inval += f" ou da linha do Supertrend ({fmt(nivel_st)})"
        L.append(f"    A leitura perde a validade com: {inval}.")
        vr = u.get("vol_rel")
        vol_txt = f" (volume atual: {vr:.1f}x a média)" if pd.notna(vr) else ""
        L.append(
            f"    Saída por volume contrário: sair se aparecer uma barra com volume de 2x a média ou mais "
            f"fechando contra a posição ({'vermelha' if lado_n > 0 else 'verde'}){vol_txt}."
        )
        L.append(
            "    Tamanho da posição e risco em dinheiro: veja a seção PLANO DE RISCO."
        )

    # --- conclusão em uma frase
    if lado_n == 0:
        frase = "Sem tendência clara para seguir agora. O mais prudente é esperar o mercado definir um lado."
    else:
        frase = (
            f"A maioria dos fatores ({len(favor)} de {n_av}) aponta {'ALTA' if lado_n > 0 else 'BAIXA'}; "
            f"a tendência mais recomendada a seguir é a de {'alta (compra)' if lado_n > 0 else 'baixa (venda)'}, "
            f"com confiança {confianca}"
        )
        frase += f", limitada porque {motivos[0]}." if motivos else "."
    L += [
        "",
        f"  CONCLUSÃO: {frase}",
        "  Material educativo, não é recomendação de investimento. Quem decide e assume o risco é você.",
    ]

    resumo = {
        "lado": lado,
        "lado_n": lado_n,
        "confianca": confianca,
        "score": float(score),
        "n_favor": len(favor),
        "n_contra": len(contra),
        "n_neutros": len(neutros),
        "n_avaliados": n_av,
        "n_alta": sum(1 for _, v, _ in aval if v > 0),
        "n_baixa": sum(1 for _, v, _ in aval if v < 0),
        "n_zero": sum(1 for _, v, _ in aval if v == 0),
        "vies": vies,
        "calibracao": cod,
        "frase": frase,
        "fatores": [(n, v) for n, v, _ in fs],
    }
    return L, resumo
