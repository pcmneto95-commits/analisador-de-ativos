"""
interface.py - Tela interativa do analisador (Streamlit + Plotly Dark Mode).
Instalar:  pip install -r requirements.txt
Abrir:     streamlit run interface.py
"""

import pandas as pd
import streamlit as st

import ativos
import config as cfg
import dados
import graficos_interativos
import relatorio

st.set_page_config(page_title="Analisador de Ativos", layout="wide")
st.title("Analisador de Ativos")
st.caption("Material educativo. Não é recomendação de investimento.")

# Inicializa estado para botões rápidos e atualização fluida
if "busca_ativo" not in st.session_state:
    st.session_state["busca_ativo"] = "Bitcoin"
if "rodar_agora" not in st.session_state:
    st.session_state["rodar_agora"] = False


@st.cache_data(ttl=3600, show_spinner="Procurando o ativo...")
def buscar_ativos(texto):
    return ativos.resolver(texto)


ATALHOS_RAPIDOS = ("BTC", "ETH", "PETR4", "AAPL", "NQ", "TESTE")

aba_analise, aba_historico = st.tabs(["Análise", "Histórico"])

with st.sidebar:
    st.header("Perguntas")
    agora = pd.Timestamp.now(tz=dados.FUSO)
    busca = st.text_input(
        "1) Ativo (nome ou sigla)",
        key="busca_ativo",
        help="Exemplos: Bitcoin, BTC, Apple, Petrobras, PETR4, ouro, TESTE (dados de mentira)",
    )
    candidatos = buscar_ativos(busca) if busca.strip() else []
    escolhido = None
    if candidatos:
        escolhido = st.selectbox(
            "Confirme o ativo",
            candidatos,
            format_func=ativos.descrever,
            help="Nome e sigla juntos, para ter certeza de que é o ativo certo.",
        )
    elif busca.strip():
        st.warning("Não encontrei esse ativo. Tente o nome completo ou a sigla.")
    data = st.date_input(
        "2) Dia e mês", value=agora.date(), max_value=agora.date(), format="DD/MM/YYYY"
    )
    usar_hora = st.checkbox(
        "3) Escolher um horário",
        value=False,
        help="Desmarcado = fim do dia (ou agora, se for hoje).",
    )
    hora = st.time_input(
        "Horário (Brasília)", value=pd.Timestamp("14:00").time(), disabled=not usar_hora
    )
    padrao_itv = "1h" if (usar_hora or data == agora.date()) else "1d"
    intervalo = st.selectbox(
        "4) Intervalo das barras",
        list(cfg.INTERVALOS),
        index=list(cfg.INTERVALOS).index(padrao_itv),
        format_func=lambda k: f"{k} ({cfg.INTERVALOS[k][1]})",
    )
    with st.expander("Opções de risco"):
        capital = st.number_input(
            "Capital (moeda do ativo)",
            min_value=1.0,
            value=float(cfg.CAPITAL_PADRAO),
            step=500.0,
        )
        risco = st.number_input(
            "Risco por operação (%)",
            min_value=0.1,
            max_value=10.0,
            value=float(cfg.RISCO_PADRAO_PCT),
            step=0.1,
        )
    rapido = st.checkbox(
        "Modo rápido (sem internet extra)",
        value=False,
        help="Pula outros intervalos, correlações e sentimento.",
    )
    botao = st.button("Analisar", type="primary", use_container_width=True)

with aba_analise:
    # Barra de botões rápidos para trocar de ativo ou atualizar com 1 clique
    cols_rapidas = st.columns([1, 1, 1, 1, 1, 1, 1.4])
    for idx, sigla in enumerate(ATALHOS_RAPIDOS):
        if cols_rapidas[idx].button(sigla, use_container_width=True):
            st.session_state["busca_ativo"] = sigla
            st.session_state["rodar_agora"] = True
            st.rerun()
    if cols_rapidas[-1].button("Atualizar agora", use_container_width=True):
        st.session_state["rodar_agora"] = True

    executar = botao or st.session_state.pop("rodar_agora", False)

    if executar:
        pedido = (
            dados.Pedido(ticker=escolhido.ticker, nome=escolhido.nome or None)
            if escolhido
            else None
        )
        if pedido is None:
            st.error("Escolha um ativo válido na barra lateral.")
        else:
            pedido.intervalo = intervalo
            pedido.capital, pedido.risco_pct, pedido.rapido = capital, risco, rapido
            momento, aviso = dados.montar_momento(
                data, hora if usar_hora else None, agora
            )
            if aviso:
                st.info(aviso)
            pedido.momento = momento
            if momento is None and intervalo == "1d":
                pedido.minutos_atras = 0
            with st.spinner("Baixando e analisando..."):
                df = dados.baixar_dados(pedido.ticker, pedido.intervalo)
                rel, erro = None, None
                if df is None:
                    erro = "Dados insuficientes. Confira o símbolo e o intervalo."
                else:
                    erro = dados.resolver_momento(pedido, df)
                if not erro and len(df) - pedido.barras_atras < cfg.MIN_BARRAS:
                    erro = (
                        "Dados insuficientes. Confira o símbolo, o intervalo ou a data."
                    )
                if erro:
                    st.error(erro)
                else:
                    rel = relatorio.montar_relatorio(pedido, df)
                    relatorio.salvar(rel)
            if rel:
                r = rel.resumo
                st.markdown(f"### {r['ativo']}")
                st.caption(
                    f"Mercado como estava em: {r['momento']} (só dados anteriores a esse momento)"
                )
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Preço", f"{r['preco']:.6g}")
                c2.metric("Alta", f"{r['alta'] * 100:.0f}%")
                c3.metric("Baixa", f"{r['baixa'] * 100:.0f}%")
                c4.metric("Neutra", f"{r['neutra'] * 100:.0f}%")
                par = r["parecer"]
                st.subheader(
                    f"Parecer final: {par['lado']} (confiança {par['confianca']})"
                )
                st.write(par["frase"])
                st.caption(
                    f"Índice de tendência (ferramentas): {r['indice']:+.0f} -> {r['indice_rotulo']}"
                )

                # Gráfico interativo de velas/candlesticks com Plotly (substitui o PNG estático)
                fig = graficos_interativos.criar_grafico_candlestick(rel.d, r)
                st.plotly_chart(fig, use_container_width=True)

                st.subheader(r["rotulo"])
                st.write(
                    f"**Regime:** {r['regime']}  |  **Intervalos:** {r['mtf']}  |  **Checklist:** {r['checklist']}"
                )
                if r["alerta24"]:
                    st.warning(
                        "Evento econômico de alto impacto nas 24h seguintes a esse momento."
                    )
                st.download_button(
                    "Baixar relatório (.txt)",
                    rel.texto(),
                    file_name=f"{r['ticker']}_{r['intervalo']}.txt",
                )
                for n, (titulo, linhas) in enumerate(rel.secoes, 1):
                    with st.expander(
                        f"{n}. {titulo}",
                        expanded=titulo.startswith(("RESUMO", "PARECER FINAL")),
                    ):
                        st.code("\n".join(linhas), language=None)
    else:
        st.info(
            "Use os botões rápidos acima ou preencha a barra lateral e clique em Analisar."
        )

with aba_historico:
    csv = cfg.PASTA_SAIDA + "/historico.csv"
    try:
        st.dataframe(pd.read_csv(csv).iloc[::-1], use_container_width=True)
    except FileNotFoundError:
        st.info("Ainda não há análises salvas.")
