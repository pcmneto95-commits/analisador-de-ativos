"""
backtest.py - Mede se o placar do analisador_v2.py realmente acerta

O que faz:
  1. Volta no passado e, em CADA barra, pergunta: "o que o placar dizia?"
  2. Olha o que o preço fez depois e conta os acertos.
  3. Simula operar o sinal (comprado em ALTA, vendido em BAIXA) com custo.
  4. Calibra: descobre quais indicadores ajudam e sugere novos pesos.

Para evitar autoengano, os dados são divididos em:
  - TREINO (primeiros 60%): usado para ajustar os pesos
  - TESTE  (últimos 40%): usado só para conferir o resultado

Precisa estar na MESMA pasta dos outros arquivos do analisador.
Uso:  python backtest.py      (exemplos: BTC | NQ 1h | AAPL | TESTE)
"""

import math

import numpy as np
import pandas as pd

import ativos
import config as cfg
import dados
import indicadores
import placar as pl

# ----------------------------------------------------------------------
# CONFIGURAÇÕES (pode mudar)
# ----------------------------------------------------------------------
HORIZONTES = (1, 5, 10)  # quantas barras o trade dura / o que medimos à frente
H_CALIBRACAO = 5  # horizonte usado para calibrar pesos e dar o veredito
FRACAO_TREINO = 0.6  # 60% treino, 40% teste
CUSTO_PCT = 0.02  # custo de ida e volta por operação, em % (corretagem + spread)
AQUECIMENTO = 250  # barras iniciais ignoradas (indicadores ainda "esquentando")
MIN_AMOSTRA = 30


# ----------------------------------------------------------------------
# 1) SINAIS E RETORNOS
# ----------------------------------------------------------------------
def sinal_do_placar(placar):
    """+1 = ALTA, -1 = BAIXA, 0 = NEUTRO (mesma regra do rotulo_tendencia)."""
    alta, baixa, neutra = placar["alta"], placar["baixa"], placar["neutra"]
    lider = np.maximum(alta, baixa)
    vice = np.minimum(alta, baixa)
    forte = (lider >= 0.40) & ((lider - vice) >= 0.15) & (lider > neutra)
    sinal = pd.Series(0.0, index=placar.index)
    sinal[forte & (alta > baixa)] = 1.0
    sinal[forte & (baixa > alta)] = -1.0
    sinal[alta.isna()] = np.nan
    return sinal


def retorno_futuro(d, h):
    """
    Retorno de entrar na ABERTURA da próxima barra e sair no FECHAMENTO h barras depois.
    O sinal só é conhecido no fechamento da barra atual, então não há 'olhar o futuro'.
    """
    return d["Close"].shift(-h) / d["Open"].shift(-1) - 1


def dividir_treino_teste(d):
    idx = np.arange(len(d))
    maior_h = max(HORIZONTES)
    corte = AQUECIMENTO + int((len(d) - AQUECIMENTO) * FRACAO_TREINO)
    treino = pd.Series((idx >= AQUECIMENTO) & (idx < corte - maior_h), index=d.index)
    teste = pd.Series(idx >= corte, index=d.index)
    return treino, teste, d.index[corte]


# ----------------------------------------------------------------------
# 2) ESTATÍSTICA DOS SINAIS
# ----------------------------------------------------------------------
def estatistica_classe(sinal, fwd, mascara, valor):
    m = mascara & fwd.notna() & (sinal == valor)
    r = fwd[m]
    n = len(r)
    if n == 0:
        return None
    if valor == 1:
        acerto = float((r > 0).mean())
    elif valor == -1:
        acerto = float((r < 0).mean())
    else:
        acerto = float((r > 0).mean())  # na neutra, % de vezes que subiu
    return {"n": n, "acerto": acerto, "media": float(r.mean() * 100)}


def simular(d, sinal, mascara, h, custo_pct=CUSTO_PCT):
    """
    Opera o sinal sem sobreposição: entra, segura h barras, sai, e só então olha o próximo.
    Retorna lista de (data, lado, retorno_bruto, retorno_liquido).
    """
    abre = d["Open"].to_numpy()
    fecha = d["Close"].to_numpy()
    s = sinal.to_numpy()
    m = mascara.to_numpy()
    n = len(d)
    custo = custo_pct / 100
    trades = []
    i = 0
    while i < n - h:
        if m[i] and (s[i] == 1 or s[i] == -1):
            entrada, saida = abre[i + 1], fecha[i + h]
            if entrada > 0 and not np.isnan(entrada) and not np.isnan(saida):
                bruto = s[i] * (saida / entrada - 1)
                trades.append((d.index[i], s[i], bruto, bruto - custo))
            i += h
        else:
            i += 1
    return trades


def resumo_trades(trades):
    if not trades:
        return None
    bruto = np.array([t[2] for t in trades])
    liq = np.array([t[3] for t in trades])
    equity = np.cumprod(1 + liq)
    pico = np.maximum.accumulate(equity)
    ganhos = liq[liq > 0].sum()
    perdas = -liq[liq < 0].sum()
    return {
        "n": len(trades),
        "acerto_bruto": float((bruto > 0).mean()),
        "acertos": int((bruto > 0).sum()),
        "media_liq": float(liq.mean() * 100),
        "total": float((equity[-1] - 1) * 100),
        "max_dd": float((equity / pico - 1).min() * 100),
        "fator_lucro": float(ganhos / perdas) if perdas > 0 else float("inf"),
        "pct_comprado": float(np.mean([t[1] == 1 for t in trades])),
    }


# ----------------------------------------------------------------------
# 3) CALIBRAÇÃO DOS PESOS
# ----------------------------------------------------------------------
def t_welch(a, b):
    na, nb = len(a), len(b)
    if na < MIN_AMOSTRA or nb < MIN_AMOSTRA:
        return np.nan
    den = math.sqrt(a.var(ddof=1) / na + b.var(ddof=1) / nb)
    return (a.mean() - b.mean()) / den if den > 0 else np.nan


def forca_indicador(voto, fwd, mascara, h):
    """
    Compara o retorno médio quando o indicador votou ALTA com quando votou BAIXA.
    Devolve um 't' (quanto maior e positivo, mais o indicador separa alta de baixa).
    Dividido por raiz de h porque barras vizinhas se sobrepõem e inflam o número.
    """
    m = mascara & fwd.notna() & voto.notna()
    sobe = fwd[m & (voto > 0)]
    desce = fwd[m & (voto < 0)]
    t = t_welch(sobe, desce)
    return t / math.sqrt(h) if pd.notna(t) else np.nan


def sugerir_pesos(t_treino):
    """Mistura 50% do peso atual com 50% de um peso proporcional à força no TREINO."""
    positivo = t_treino.clip(lower=0).fillna(0)
    if (positivo > 0).sum() == 0:
        return {k: v[0] for k, v in cfg.VOTOS.items()}
    proporcional = (positivo / positivo[positivo > 0].mean()).clip(upper=3.0)
    return {
        nome: round(0.5 * cfg.VOTOS[nome][0] + 0.5 * float(proporcional[nome]), 2)
        for nome in cfg.VOTOS
    }


def avaliar_config(d, votos, pesos, mascara, h):
    placar = pl.calcular_placar(d, votos, pesos_custom=pesos)
    sinal = sinal_do_placar(placar)
    return resumo_trades(simular(d, sinal, mascara, h)), sinal


# ----------------------------------------------------------------------
# 4) RELATÓRIO
# ----------------------------------------------------------------------
def pct(x):
    return f"{x * 100:.1f}%"


def titulo(texto):
    print(f"\n{texto}")
    print("-" * len(texto))


def imprimir_resumo(rotulo, r):
    if r is None:
        print(f"  {rotulo}: sem operações.")
        return
    fl = "n/d" if math.isinf(r["fator_lucro"]) else f"{r['fator_lucro']:.2f}"
    print(
        f"  {rotulo}: {r['n']} operações | acerto da direção {pct(r['acerto_bruto'])} "
        f"| retorno líquido médio {r['media_liq']:+.3f}% por operação"
    )
    print(
        f"      acumulado {r['total']:+.1f}% | maior queda {r['max_dd']:.1f}% "
        f"| fator de lucro {fl} | {pct(r['pct_comprado'])} compradas"
    )


def executar_backtest(ticker, df, intervalo, nome=None):
    nome_txt = ativos.rotulo(ticker, nome or ativos.nome_do_ativo(ticker, rede=False))
    d = indicadores.calcular_indicadores(df, intervalo)
    votos = pl.calcular_votos(d)
    placar = pl.calcular_placar(d, votos)
    sinal = sinal_do_placar(placar)
    treino, teste, data_corte = dividir_treino_teste(d)
    nome_barra = cfg.INTERVALOS[intervalo][1]
    h0 = H_CALIBRACAO

    print("\n" + "=" * 70)
    print(f" BACKTEST: {nome_txt} | barras de {nome_barra} | {len(d)} barras")
    print(f" Período: {d.index[0]:%d/%m/%Y} a {d.index[-1]:%d/%m/%Y}")
    print(
        f" TREINO até {data_corte:%d/%m/%Y} ({int(treino.sum())} barras) "
        f"| TESTE depois disso ({int(teste.sum())} barras)"
    )
    print(f" Custo considerado por operação: {CUSTO_PCT}% (ida e volta)")
    print("=" * 70)

    # ---- 1. O que o placar disse e o que aconteceu
    titulo("1. O PLACAR ACERTA A DIREÇÃO? (todas as barras, só o TESTE)")
    print("  Acerto: ALTA = % de vezes que subiu | BAIXA = % de vezes que caiu")
    for h in HORIZONTES:
        fwd = retorno_futuro(d, h)
        base_sobe = float((fwd[teste & fwd.notna()] > 0).mean())
        print(
            f"\n  Horizonte de {h} barra(s) (preço subiu em {pct(base_sobe)} de todas as barras)"
        )
        for rotulo_classe, valor in (("ALTA", 1), ("BAIXA", -1), ("NEUTRA", 0)):
            e = estatistica_classe(sinal, fwd, teste, valor)
            if e is None:
                print(f"    {rotulo_classe:<7} sem casos")
                continue
            aviso = "  [!] amostra pequena" if e["n"] < MIN_AMOSTRA else ""
            rotulo_acerto = "subiu em" if valor >= 0 else "caiu em"
            print(
                f"    {rotulo_classe:<7} n = {e['n']:>5} | {rotulo_acerto} {pct(e['acerto'])} "
                f"| variação média do preço {e['media']:+.3f}%{aviso}"
            )

    # ---- 2. Simulação
    titulo(f"2. SIMULAÇÃO: comprar em ALTA e vender em BAIXA, segurando {h0} barras")
    print(
        "  (sem sobreposição; entra na abertura da barra seguinte; já desconta o custo)"
    )
    seg = {}
    for rotulo_seg, mascara in (("TREINO", treino), ("TESTE ", teste)):
        seg[rotulo_seg] = resumo_trades(simular(d, sinal, mascara, h0))
        imprimir_resumo(rotulo_seg, seg[rotulo_seg])
    c = d["Close"]
    var_teste = c[teste].iloc[-1] / c[teste].iloc[0] - 1
    print(
        f"  Para comparar, o preço no período de TESTE variou {var_teste * 100:+.1f}% no total."
    )

    # ---- 3. Calibração
    titulo("3. CALIBRAÇÃO: QUAIS INDICADORES AJUDAM?")
    fwd_cal = retorno_futuro(d, h0)
    t_tr = pd.Series(
        {n: forca_indicador(votos[n], fwd_cal, treino, h0) for n in cfg.VOTOS}
    )
    t_te = pd.Series(
        {n: forca_indicador(votos[n], fwd_cal, teste, h0) for n in cfg.VOTOS}
    )
    novos = sugerir_pesos(t_tr)
    print(
        "  t > 2 = diferença claramente real | t entre -1 e 1 = ruído | t negativo = invertido"
    )
    print(
        f"  {'Indicador':<27}{'Peso':>5}{'t treino':>10}{'t teste':>9}{'Sugerido':>10}  Leitura"
    )
    for ind in cfg.VOTOS:
        a, b = t_tr[ind], t_te[ind]
        if pd.isna(a) or pd.isna(b):
            leitura = "sem dados"
        elif a >= 1.5 and b > 0:
            leitura = "consistente"
        elif a >= 1.5 and b <= 0:
            leitura = "funcionou só no treino"
        elif a <= -1.5 and b < 0:
            leitura = "invertido nos dois"
        else:
            leitura = "ruído"
        a_txt = "n/d" if pd.isna(a) else f"{a:+.2f}"
        b_txt = "n/d" if pd.isna(b) else f"{b:+.2f}"
        print(
            f"  {ind:<27}{cfg.VOTOS[ind][0]:>5.1f}{a_txt:>10}{b_txt:>9}{novos[ind]:>10.2f}  {leitura}"
        )

    # ---- 4. Pesos atuais x sugeridos no TESTE
    titulo("4. PESOS ATUAIS vs SUGERIDOS (conferidos só no TESTE)")
    r_atual, _ = avaliar_config(d, votos, None, teste, h0)
    r_novo, _ = avaliar_config(d, votos, novos, teste, h0)
    imprimir_resumo("Pesos atuais   ", r_atual)
    imprimir_resumo("Pesos sugeridos", r_novo)
    if r_atual and r_novo:
        melhorou = (
            r_novo["acerto_bruto"] > r_atual["acerto_bruto"] + 0.01
            and r_novo["media_liq"] > r_atual["media_liq"]
        )
        if melhorou:
            print(
                "  -> Os pesos sugeridos foram melhores fora da amostra. Pode valer testá-los,"
            )
            print(
                "     mas confirme em outro ativo e em outro período antes de adotar."
            )
        else:
            print(
                "  -> Os pesos sugeridos NÃO melhoraram fora da amostra. Mantenha os atuais:"
            )
            print(
                "     ajustar pesos nos dados do passado costuma só decorar o passado."
            )

    # ---- 5. Veredito
    titulo("5. VEREDITO")
    trades_teste = simular(d, sinal, teste, h0)
    rt = resumo_trades(trades_teste)
    if rt is None or rt["n"] < MIN_AMOSTRA:
        n_ = 0 if rt is None else rt["n"]
        print(
            f"  Operações no teste: {n_}. Amostra pequena demais para concluir qualquer coisa."
        )
        print("  Use um intervalo menor ou um ativo com mais histórico.")
    else:
        p_sobe = float((fwd_cal[teste & fwd_cal.notna()] > 0).mean())
        base = rt["pct_comprado"] * p_sobe + (1 - rt["pct_comprado"]) * (1 - p_sobe)
        lo, hi = pl.intervalo_wilson(rt["acertos"], rt["n"])
        print(
            f"  Acerto da direção no teste: {pct(rt['acerto_bruto'])} "
            f"(IC 95%: {pct(lo)} a {pct(hi)}) em {rt['n']} operações"
        )
        print(
            f"  Acerto esperado ao acaso, com a mesma mistura de compras e vendas: {pct(base)}"
        )
        if lo > base:
            print(
                "  -> Há indício de que o placar acerta mais que o acaso NESTE ativo e período."
            )
        elif hi < base:
            print(
                "  -> O placar acertou MENOS que o acaso neste teste. Não use como está."
            )
        else:
            print(
                "  -> NÃO há evidência de que o placar acerta mais que o acaso neste teste."
            )
        if rt["media_liq"] > 0:
            print(
                f"  Retorno líquido médio positivo ({rt['media_liq']:+.3f}% por operação), "
                "mas confirme se supera o custo de forma estável."
            )
        else:
            print(
                f"  Retorno líquido médio negativo ({rt['media_liq']:+.3f}% por operação): "
                "depois dos custos, a simulação perderia dinheiro."
            )

    titulo("AVISOS")
    print(
        "  - Resultado do passado não garante o futuro, e vale só para este ativo e intervalo."
    )
    print(
        "  - Testar muitos ativos e escolher o que deu certo é autoengano: cuidado com isso."
    )
    print(
        "  - A simulação é simples: ignora derrapagem (slippage), horários sem negociação e margem."
    )
    print(
        "  - Repita em outros ativos e períodos. Só confie em resultados que se repetem."
    )
    print("  - Não é recomendação de investimento.")
    print("=" * 70)


# ----------------------------------------------------------------------
# 5) PROGRAMA PRINCIPAL
# ----------------------------------------------------------------------
def main():
    print("BACKTEST DO ANALISADOR")
    print("Exemplos: BTC | NQ 1h | AAPL | OURO | TESTE | 'sair' encerra")
    print(
        "Dica: o intervalo diário (1d) tem muito mais histórico e dá resultados mais confiáveis."
    )
    while True:
        entrada = input("\nAtivo: ").strip()
        if entrada.lower() in ("sair", "exit", "q"):
            break
        pedido = dados.interpretar_entrada(entrada)
        if pedido is None:
            print("Entrada inválida. Exemplo: BTC, NQ 1h, AAPL")
            continue
        escolha = ativos.resolver(entrada.split()[0])
        if len(escolha) >= 1:
            pedido.ticker, pedido.nome = escolha[0].ticker, escolha[0].nome or None
        ticker, intervalo = pedido.ticker, pedido.intervalo
        print(f"Ativo: {ativos.rotulo(ticker, pedido.nome)}")
        print(f"Baixando dados de {ticker} ({cfg.INTERVALOS[intervalo][1]})...")
        df = dados.baixar_dados(ticker, intervalo)
        if df is None or len(df) < AQUECIMENTO + 400:
            print(
                "Dados insuficientes para um backtest confiável (preciso de pelo menos ~650 barras)."
            )
            continue
        executar_backtest(ticker, df, intervalo, pedido.nome)


if __name__ == "__main__":
    main()
