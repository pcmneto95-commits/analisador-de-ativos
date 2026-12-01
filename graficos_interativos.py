"""
graficos_interativos.py - Gráficos interativos de candlesticks (Plotly) em Dark Mode.

Substitui os gráficos estáticos do matplotlib na interface Streamlit por velas
interativas com zoom, hover unificado, médias móveis (MA7/MA25/MA99), volume e
linhas de entrada, stop e alvo.
"""

import plotly.graph_objects as go
from plotly.subplots import make_subplots

import config as cfg


def criar_grafico_candlestick(
    df, resumo: dict, n_barras: int | None = None
) -> go.Figure:
    """Cria um gráfico interativo de candlesticks + volume usando Plotly."""
    n = n_barras or getattr(cfg, "BARRAS_NO_GRAFICO", 120)
    dados = df.tail(n).copy()

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.74, 0.26],
    )

    # Velas (candlesticks)
    fig.add_trace(
        go.Candlestick(
            x=dados.index,
            open=dados["Open"],
            high=dados["High"],
            low=dados["Low"],
            close=dados["Close"],
            name="Preço",
            increasing_line_color="#0ecb81",
            increasing_fillcolor="#0ecb81",
            decreasing_line_color="#f6465d",
            decreasing_fillcolor="#f6465d",
        ),
        row=1,
        col=1,
    )

    # Médias móveis no padrão Binance (7, 25 e 99 períodos)
    medias = ((7, "#f0b90b"), (25, "#ff68b4"), (99, "#a855f7"))
    fechamento = df["Close"]
    for periodo, cor in medias:
        serie_ma = fechamento.rolling(periodo).mean().tail(n)
        if serie_ma.notna().any():
            fig.add_trace(
                go.Scatter(
                    x=dados.index,
                    y=serie_ma,
                    mode="lines",
                    name=f"MA({periodo})",
                    line={"color": cor, "width": 1.4},
                ),
                row=1,
                col=1,
            )

    # Linhas do plano de risco (entrada, stop e alvo)
    plano = (resumo or {}).get("plano") or {}
    for chave, rotulo, cor, traco in (
        ("entrada", "Entrada", "#4c8dff", "dot"),
        ("stop", "Stop", "#f6465d", "dash"),
        ("alvo", "Alvo", "#0ecb81", "dash"),
    ):
        valor = plano.get(chave)
        if isinstance(valor, (int, float)) and valor > 0:
            fig.add_hline(
                y=float(valor),
                line_dash=traco,
                line_color=cor,
                line_width=1.2,
                annotation_text=f"{rotulo}: {valor:.6g}",
                annotation_position="top left",
                annotation_font_color=cor,
                row=1,
                col=1,
            )

    # Volume colorido conforme a direção da vela + média de 10 períodos
    cores_vol = [
        "rgba(14, 203, 129, 0.55)" if c >= o else "rgba(246, 70, 93, 0.55)"
        for o, c in zip(dados["Open"], dados["Close"], strict=False)
    ]
    fig.add_trace(
        go.Bar(
            x=dados.index,
            y=dados["Volume"],
            name="Volume",
            marker_color=cores_vol,
        ),
        row=2,
        col=1,
    )
    vol_ma10 = df["Volume"].rolling(10).mean().tail(n)
    if vol_ma10.notna().any():
        fig.add_trace(
            go.Scatter(
                x=dados.index,
                y=vol_ma10,
                mode="lines",
                name="Vol MA(10)",
                line={"color": "#f0b90b", "width": 1.1},
            ),
            row=2,
            col=1,
        )

    titulo = f"{resumo.get('ativo', '')} — {resumo.get('intervalo', '')}"
    fig.update_layout(
        title={"text": titulo, "font": {"size": 16, "color": "#eaecef"}},
        template="plotly_dark",
        paper_bgcolor="#0b0e11",
        plot_bgcolor="#161a1e",
        font={"color": "#eaecef"},
        height=600,
        margin={"l": 12, "r": 12, "t": 44, "b": 16},
        hovermode="x unified",
        xaxis_rangeslider_visible=False,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1,
        },
    )
    fig.update_xaxes(showgrid=True, gridcolor="#1f252c", zeroline=False)
    fig.update_yaxes(showgrid=True, gridcolor="#1f252c", zeroline=False)
    return fig
