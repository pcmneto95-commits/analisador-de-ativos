"""
graficos.py - Gráfico do ativo: candles, médias, Bollinger, VWAP, suportes/resistências,
RSI e placar ao longo do tempo. Precisa de matplotlib (pip install matplotlib).
"""

import numpy as np

import config as cfg


def gerar_grafico(rel, caminho):
    """Salva um PNG e devolve o caminho. Devolve None se o matplotlib não estiver instalado."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None

    d, placar_full = rel.d, rel.placar_full
    n = min(cfg.BARRAS_NO_GRAFICO, len(d))
    t = d.tail(n)
    saldo = (placar_full["alta"] - placar_full["baixa"]).reindex(d.index).tail(n)
    x = np.arange(n)
    r = rel.resumo
    u = d.iloc[-1]

    fig, (ax, ax2, ax3) = plt.subplots(
        3, 1, figsize=(12, 9), sharex=True, gridspec_kw={"height_ratios": [3.2, 1, 1.2]}
    )

    # candles
    subiu = (t["Close"] >= t["Open"]).to_numpy()
    cor = np.where(subiu, "#26a69a", "#ef5350")
    ax.vlines(x, t["Low"], t["High"], color=cor, linewidth=0.8)
    corpo = (t["Close"] - t["Open"]).abs().to_numpy()
    base = np.minimum(t["Open"], t["Close"]).to_numpy()
    ax.bar(
        x,
        np.maximum(corpo, (t["High"] - t["Low"]).to_numpy() * 0.01),
        bottom=base,
        color=cor,
        width=0.7,
    )

    for col, rotulo, estilo in (
        ("sma20", "Média 20", "-"),
        ("sma50", "Média 50", "-"),
        ("sma200", "Média 200", "-"),
    ):
        if t[col].notna().any():
            ax.plot(x, t[col], estilo, linewidth=1.2, label=rotulo)
    # médias da Binance (MA 7/25/99), com as mesmas cores da tela
    for n_ma, cor_ma in ((7, "#f0b90b"), (25, "#e754a8"), (99, "#a56cf0")):
        serie = d["Close"].rolling(n_ma).mean().tail(n)
        if serie.notna().any():
            ax.plot(x, serie, "-", linewidth=0.9, color=cor_ma, label=f"MA({n_ma})")
    ax.fill_between(x, t["bb_inf"], t["bb_sup"], alpha=0.08, label="Bollinger")
    if t["vwap"].notna().any():
        ax.plot(x, t["vwap"], "--", linewidth=1.2, label="VWAP")
    ax.axhline(
        u["res20"],
        linestyle=":",
        linewidth=1,
        label=f"Resistência 20 ({u['res20']:.4g})",
    )
    ax.axhline(
        u["sup20"], linestyle=":", linewidth=1, label=f"Suporte 20 ({u['sup20']:.4g})"
    )
    plano = r.get("plano") or {}
    if plano.get("qtd", 0) and r["direcao"] != 0:
        ax.axhline(
            plano["stop"],
            color="red",
            linestyle="-.",
            linewidth=0.9,
            label="Stop (ref.)",
        )
        ax.axhline(
            plano["alvo"],
            color="green",
            linestyle="-.",
            linewidth=0.9,
            label="Alvo (ref.)",
        )
    ax.set_title(
        f"{r.get('ativo', r['ticker'])} | {cfg.INTERVALOS[r['intervalo']][1]} | {r['rotulo']} "
        f"(alta {r['alta'] * 100:.0f}% / baixa {r['baixa'] * 100:.0f}% / neutra {r['neutra'] * 100:.0f}%)",
        fontsize=11,
    )
    ax.legend(loc="upper left", fontsize=7, ncol=3)
    ax.grid(alpha=0.2)

    # RSI
    ax2.plot(x, t["rsi"], linewidth=1.2)
    ax2.axhline(70, linestyle="--", linewidth=0.8)
    ax2.axhline(30, linestyle="--", linewidth=0.8)
    ax2.set_ylim(0, 100)
    ax2.set_ylabel("RSI", fontsize=8)
    ax2.grid(alpha=0.2)

    # placar
    s = saldo.to_numpy() * 100
    ax3.fill_between(
        x, 0, s, where=s >= 0, alpha=0.5, color="#26a69a", label="Saldo alta - baixa"
    )
    ax3.fill_between(x, 0, s, where=s < 0, alpha=0.5, color="#ef5350")
    ax3.axhline(15, linestyle="--", linewidth=0.7)
    ax3.axhline(-15, linestyle="--", linewidth=0.7)
    ax3.axhline(0, linewidth=0.7)
    ax3.set_ylim(-100, 100)
    ax3.set_ylabel("Placar (pts)", fontsize=8)
    ax3.grid(alpha=0.2)

    # rótulos do eixo x
    passo = max(1, n // 8)
    ticks = list(range(0, n, passo))
    formato = "%d/%m/%y" if r["intervalo"] == "1d" else "%d/%m %H:%M"
    ax3.set_xticks(ticks)
    ax3.set_xticklabels(
        [f"{t.index[i]:{formato}}" for i in ticks], rotation=30, fontsize=8
    )

    fig.tight_layout()
    fig.savefig(caminho, dpi=110)
    plt.close(fig)
    return caminho


# ----------------------------------------------------------------------
# PAINEL FINAL: para onde o mercado pende + parecer em uma imagem
# ----------------------------------------------------------------------
# Cores por função (paleta de referência validada): polaridade azul x laranja + cinza neutro.
# O significado nunca depende só da cor: sempre há glifo (▲ ▼ ●) e texto.
COR_ALTA, COR_BAIXA, COR_NEUTRO = "#2a78d6", "#eb6834", "#8d8c87"
COR_TEXTO, COR_TEXTO2, COR_FUNDO, COR_GRADE = "#0b0b0b", "#52514e", "#fcfcfb", "#e5e4e0"


def _cor_voto(v):
    return COR_ALTA if v and v > 0 else COR_BAIXA if v and v < 0 else COR_NEUTRO


def _glifo(v):
    return "▲" if v and v > 0 else "▼" if v and v < 0 else "●" if v == 0 else "–"


def _corta(txt, n):
    return txt if len(txt) <= n else txt[: n - 1].rstrip() + "…"


def gerar_painel(rel, caminho):
    """Imagem única com: veredito, termômetro alta x baixa, placar, ferramentas de tendência,
    intervalos e fatores do parecer. Devolve o caminho (ou None sem matplotlib)."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import textwrap

        import matplotlib.pyplot as plt
        from matplotlib.gridspec import GridSpec
    except ImportError:
        return None

    r = rel.resumo
    par = r.get("parecer") or {}
    itens = r.get("itens_tendencia") or []
    idx = float(r.get("indice", 0.0))
    fig = plt.figure(figsize=(13, 10), facecolor=COR_FUNDO)
    gs = GridSpec(
        4,
        2,
        figure=fig,
        height_ratios=[0.9, 1.15, 2.4, 2.4],
        hspace=0.55,
        wspace=0.14,
        left=0.04,
        right=0.97,
        top=0.97,
        bottom=0.075,
    )

    def painel(spec, titulo):
        ax = fig.add_subplot(spec)
        ax.set_facecolor(COR_FUNDO)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_title(
            titulo, loc="left", fontsize=10.5, color=COR_TEXTO, fontweight="bold", pad=8
        )
        return ax

    # ---- veredito
    ax = fig.add_subplot(gs[0, :])
    ax.axis("off")
    lado_n = par.get("lado_n", 0)
    cor = _cor_voto(lado_n)
    lado = par.get("lado", "AGUARDAR")
    ax.text(
        0,
        0.95,
        f"{r.get('ativo', r['ticker'])}  |  {cfg.INTERVALOS[r['intervalo']][1]}  |  {r['momento']}",
        fontsize=12,
        color=COR_TEXTO2,
        va="top",
    )
    ax.text(
        0,
        0.45,
        f"{_glifo(lado_n if lado_n else 0)} {lado}",
        fontsize=26,
        fontweight="bold",
        color=cor,
        va="center",
    )
    ax.text(
        0.30,
        0.55,
        f"Confiança: {par.get('confianca', 'BAIXA')}",
        fontsize=14,
        color=COR_TEXTO,
        va="center",
    )
    if lado_n:
        resumo_fat = (
            f"{par.get('n_favor', 0)} de {par.get('n_avaliados', 0)} fatores a favor  |  "
            f"{par.get('n_contra', 0)} contra  |  {par.get('n_neutros', 0)} neutros"
        )
    else:
        resumo_fat = (
            f"Fatores: {par.get('n_alta', 0)} apontam alta  |  {par.get('n_baixa', 0)} baixa  |  "
            f"{par.get('n_zero', 0)} neutros (sem maioria)"
        )
    ax.text(0.30, 0.15, resumo_fat, fontsize=10.5, color=COR_TEXTO2, va="center")
    ax.text(
        1.0,
        0.55,
        f"Preço: {r['preco']:.6g}",
        fontsize=14,
        color=COR_TEXTO,
        va="center",
        ha="right",
    )

    # ---- termômetro
    ax = painel(gs[1, 0], "Para onde o mercado pende")
    zonas = [
        (-100, -50, COR_BAIXA, 0.45),
        (-50, -20, COR_BAIXA, 0.2),
        (-20, 20, COR_NEUTRO, 0.2),
        (20, 50, COR_ALTA, 0.2),
        (50, 100, COR_ALTA, 0.45),
    ]
    for a, b, c, al in zonas:
        ax.barh(
            0,
            b - a,
            left=a,
            height=0.5,
            color=c,
            alpha=al,
            edgecolor=COR_FUNDO,
            linewidth=2,
        )
    ax.axvline(0, color=COR_TEXTO2, linewidth=0.8)
    pont = float(par.get("score", 0.0)) * 100
    ax.plot([idx], [0.0], marker="v", markersize=14, color=COR_TEXTO, zorder=5)
    ax.text(
        idx,
        0.52,
        f"Ferramentas {idx:+.0f}",
        ha="center",
        fontsize=9,
        color=COR_TEXTO,
        bbox={"facecolor": COR_FUNDO, "edgecolor": "none", "pad": 1.5},
        zorder=6,
    )
    ax.plot(
        [pont],
        [0.0],
        marker="D",
        markersize=9,
        color=COR_TEXTO,
        zorder=5,
        markerfacecolor=COR_FUNDO,
    )
    ax.text(
        pont,
        -0.55,
        f"Fatores {pont:+.0f}",
        ha="center",
        fontsize=9,
        color=COR_TEXTO,
        bbox={"facecolor": COR_FUNDO, "edgecolor": "none", "pad": 1.5},
        zorder=6,
    )
    ax.set_xlim(-100, 100)
    ax.set_ylim(-0.9, 0.9)
    ax.set_yticks([])
    ax.set_xticks([-75, -35, 0, 35, 75])
    ax.set_xticklabels(
        ["BAIXA\nFORTE", "BAIXA", "LATERAL", "ALTA", "ALTA\nFORTE"],
        fontsize=8,
        color=COR_TEXTO2,
    )
    ax.tick_params(length=0)

    # ---- placar
    ax = painel(gs[1, 1], "Placar de 14 indicadores")
    nomes = ["ALTA", "BAIXA", "NEUTRA"]
    vals = [r["alta"] * 100, r["baixa"] * 100, r["neutra"] * 100]
    cores = [COR_ALTA, COR_BAIXA, COR_NEUTRO]
    y = np.arange(3)[::-1]
    ax.barh(y, vals, color=cores, height=0.55)
    for yi, v, n in zip(y, vals, nomes):
        ax.text(v + 1.5, yi, f"{v:.0f}%", va="center", fontsize=10, color=COR_TEXTO)
    ax.set_yticks(y)
    ax.set_yticklabels(
        [f"{g} {n}" for g, n in zip(("▲", "▼", "●"), nomes)],
        fontsize=9.5,
        color=COR_TEXTO,
    )
    ax.set_xlim(0, 100)
    ax.set_xticks([])
    ax.tick_params(length=0)

    # ---- ferramentas de tendência
    ax = painel(
        gs[2:, 0],
        f"Ferramentas de medição de tendência   (índice {idx:+.0f}: {r.get('indice_rotulo', '')})",
    )
    ax.set_xlim(0, 1)
    ax.axis("off")
    ax.set_title(
        f"Ferramentas de medição de tendência   (índice {idx:+.0f}: {r.get('indice_rotulo', '')})",
        loc="left",
        fontsize=10.5,
        color=COR_TEXTO,
        fontweight="bold",
        pad=8,
    )
    n_lin = len(itens) + len({i["grupo"] for i in itens})
    passo = 1.0 / max(n_lin + 1, 1)
    y, grupo = 1.0 - passo * 0.6, None
    for i in itens:
        if i["grupo"] != grupo:
            grupo = i["grupo"]
            ax.text(
                0.0,
                y,
                grupo.upper(),
                fontsize=8,
                color=COR_TEXTO2,
                fontweight="bold",
                va="center",
            )
            y -= passo
        ax.text(
            0.01,
            y,
            _glifo(i["voto"]),
            fontsize=11,
            color=_cor_voto(i["voto"]),
            va="center",
        )
        ax.text(
            0.06, y, _corta(i["nome"], 30), fontsize=8.8, color=COR_TEXTO, va="center"
        )
        ax.text(
            0.40,
            y,
            _corta(i["leitura"], 46),
            fontsize=7.6,
            color=COR_TEXTO2,
            va="center",
        )
        y -= passo

    # ---- intervalos
    ax = painel(gs[2, 1], "Alinhamento dos intervalos (saldo alta - baixa)")
    det = r.get("detalhe_mtf") or []
    if det:
        y = np.arange(len(det))[::-1]
        saldo = [x["saldo"] * 100 for x in det]
        ax.barh(
            y,
            saldo,
            color=[COR_ALTA if s > 0 else COR_BAIXA for s in saldo],
            height=0.55,
        )
        ax.axvline(0, color=COR_TEXTO2, linewidth=0.8)
        for yi, s, x in zip(y, saldo, det):
            ax.text(
                s + (3 if s >= 0 else -3),
                yi,
                f"{_glifo(x['dir'])} {s:+.0f}",
                va="center",
                ha="left" if s >= 0 else "right",
                fontsize=9,
                color=COR_TEXTO,
            )
        ax.set_yticks(y)
        ax.set_yticklabels([x["itv"] for x in det], fontsize=9.5, color=COR_TEXTO)
        ax.set_xlim(-110, 110)
        ax.set_xticks([])
        ax.tick_params(length=0)
    else:
        ax.axis("off")
        ax.text(
            0,
            0.5,
            "Outros intervalos não consultados (modo rápido ou sem dados).",
            fontsize=9,
            color=COR_TEXTO2,
        )

    # ---- fatores do parecer
    ax = painel(gs[3, 1], "Fatores do parecer final")
    ax.axis("off")
    ax.set_title(
        "Fatores do parecer final",
        loc="left",
        fontsize=10.5,
        color=COR_TEXTO,
        fontweight="bold",
        pad=8,
    )
    fat = par.get("fatores") or []
    passo = 1.0 / max(len(fat) + 1, 1)
    y = 1.0 - passo * 0.6
    for nome, v in fat:
        ax.text(0.01, y, _glifo(v), fontsize=11, color=_cor_voto(v), va="center")
        ax.text(
            0.07,
            y,
            nome + ("  (sem dado)" if v is None else ""),
            fontsize=9,
            color=COR_TEXTO,
            va="center",
        )
        y -= passo

    # ---- rodapé
    frase = par.get("frase", "")
    fig.text(
        0.04,
        0.045,
        "\n".join(textwrap.wrap("Conclusão: " + frase, 150)),
        fontsize=9.5,
        color=COR_TEXTO,
        va="top",
    )
    fig.text(
        0.04,
        0.012,
        "▲ alta   ▼ baixa   ● neutro   – sem dado   |   Material educativo, não é recomendação de "
        "investimento.",
        fontsize=8,
        color=COR_TEXTO2,
    )
    fig.savefig(caminho, dpi=110, facecolor=COR_FUNDO)
    plt.close(fig)
    return caminho
