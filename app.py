"""
app.py - Programa principal (terminal).   Uso:  python app.py

FLUXO GUIADO (padrão): digite o NOME ou a SIGLA do ativo e o programa pergunta, em ordem:
  1) Ativo        (ex.: Bitcoin, BTC, Apple, AAPL, Petrobras, PETR4, ouro)
                  O programa mostra 'Nome (SIGLA)' para você confirmar que é o ativo certo.
  2) Dia e mês    (ex.: 08/10 ou 08/10/2025; Enter = hoje)
  3) Horário      (ex.: 14:30; Enter = fim do dia / agora)
  4) Intervalo    (1d, 1h, 15m ou 5m; Enter = sugestão do programa)
A análise usa SÓ o que existia até esse momento (tudo anterior a ele, nada depois).

Atalho de uma linha (para quem já sabe os comandos):
  BTC                      análise diária de Bitcoin
  NQ 1h                    Nasdaq futuro, barras de 1 hora, 1 hora atrás (padrão)
  NQ 1h -0h                o mesmo, no momento atual
  AAPL 15m -2h             como estava 2 horas atrás
  PETR4 capital=5000 risco=1   define capital e % de risco do plano
  BTC 1h rapido            só preços (sem correlação, sentimento e vários intervalos)
  monitorar BTC 1h cada=5  reanalisa a cada 5 min e avisa quando algo muda
  TESTE 1h                 dados de mentira, para testar sem internet
"""

import re

import pandas as pd

import alertas
import ativos
import config as cfg
import dados
import relatorio

AJUDA = __doc__


def abrir_arquivo(caminho):
    """Abre a imagem no visualizador do sistema (Windows, Mac ou Linux). Se falhar, só segue."""
    import os
    import subprocess
    import sys

    try:
        if sys.platform.startswith("win"):
            os.startfile(caminho)  # nosec - caminho gerado pelo programa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", caminho])
        else:
            subprocess.Popen(
                ["xdg-open", caminho],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except Exception:
        print("  (não consegui abrir a imagem sozinho; abra o arquivo acima)")


def executar_analise(pedido):
    print(
        f"Baixando dados de {ativos.rotulo(pedido.ticker, pedido.nome)} ({cfg.INTERVALOS[pedido.intervalo][1]})..."
    )
    df = dados.baixar_dados(pedido.ticker, pedido.intervalo)
    if df is not None:
        erro = dados.resolver_momento(pedido, df)
        if erro:
            print(erro)
            return None
    if df is None or len(df) - pedido.barras_atras < cfg.MIN_BARRAS:
        print(
            f"Não encontrei dados suficientes (mínimo de {cfg.MIN_BARRAS} barras). "
            "Confira o símbolo, o intervalo ou reduza o recuo."
        )
        return None
    if pedido.minutos_efetivos > 0 and pedido.barras_atras == 0:
        print(
            "Aviso: o recuo é menor que uma barra deste intervalo. Usando o momento atual (use -Nd para dias)."
        )
    print("Analisando (vários intervalos e contexto podem levar alguns segundos)...")
    rel = relatorio.montar_relatorio(pedido, df)
    print(rel.texto())
    if cfg.SALVAR_AUTOMATICO:
        caminhos = relatorio.salvar(rel)
        print("\nSalvo em:")
        print(f"  Relatório: {caminhos['texto']}")
        if "painel" in caminhos:
            print(f"  Painel final (alta x baixa + parecer): {caminhos['painel']}")
        elif "painel_erro" in caminhos:
            print(f"  Painel final não gerado: {caminhos['painel_erro']}")
        if "grafico" in caminhos:
            print(f"  Gráfico:   {caminhos['grafico']}")
        elif "grafico_erro" in caminhos:
            print(f"  Gráfico não gerado: {caminhos['grafico_erro']}")
        else:
            print("  Gráfico não gerado (instale com: pip install matplotlib)")
        print(f"  Histórico: {caminhos['historico']}")
        if cfg.ABRIR_PAINEL and "painel" in caminhos:
            abrir_arquivo(caminhos["painel"])
    par = rel.resumo["parecer"]
    print("\n" + "=" * 70)
    print(
        f" PARECER FINAL: {par['lado']} | confiança {par['confianca']} | índice de tendência "
        f"{rel.resumo['indice']:+.0f} ({rel.resumo['indice_rotulo']})"
    )
    print(f" {par['frase']}")
    print("=" * 70)
    return rel


def perguntar(texto, validar):
    """Repete a pergunta até a resposta ser válida. 'cancelar' volta ao início. Retorna None se cancelar."""
    while True:
        resp = input(texto).strip()
        if resp.lower() in ("cancelar", "voltar"):
            return None
        valor, msg = validar(resp)
        if msg and valor is None:
            print("  " + msg)
            continue
        if msg:
            print("  " + msg)
        return (valor,)


def escolher_ativo(texto, confirmar=True):
    """
    Resolve nome ou sigla e mostra SEMPRE nome e sigla juntos.
    Retorna (ticker, nome) ou None se o usuário cancelar / não achar.
      - um candidato: mostra e pede confirmação (Enter = é esse)
      - vários: lista numerada para escolher
    """
    texto = texto.strip()
    print(f"Procurando '{texto}'...")
    cands = ativos.resolver(texto)

    if not cands:
        if cfg.PADRAO_TICKER.match(texto.upper()):
            ticker = texto.upper()
            print(
                f"  Não consegui confirmar o nome de {ticker} (sem internet ou ativo desconhecido)."
            )
            if not confirmar:
                return ticker, None
            resp = input("  Usar assim mesmo? (Enter = sim, n = não): ").strip().lower()
            return (ticker, None) if resp in ("", "s", "sim") else None
        print(
            "  Não encontrei esse ativo. Tente o nome completo ou a sigla (ex.: Apple, AAPL, PETR4)."
        )
        return None

    if len(cands) == 1:
        c = cands[0]
        print(f"  Encontrei: {ativos.descrever(c)}")
        if confirmar:
            resp = input("  É esse? (Enter = sim, n = não): ").strip().lower()
            if resp in ("n", "nao", "não"):
                print("  Ok, digite outro nome ou sigla.")
                return None
        return c.ticker, c.nome or None

    print(f"  Encontrei {len(cands)} possibilidades:")
    for i, c in enumerate(cands, 1):
        print(f"    {i}) {ativos.descrever(c)}")
    while True:
        resp = input(
            "  Digite o número do ativo certo (Enter = 1, 0 = cancelar): "
        ).strip()
        if resp == "":
            resp = "1"
        if resp.isdigit() and 0 <= int(resp) <= len(cands):
            break
        print("  Número inválido.")
    if int(resp) == 0:
        return None
    c = cands[int(resp) - 1]
    print(f"  Escolhido: {ativos.descrever(c)}")
    return c.ticker, c.nome or None


def fluxo_guiado(texto_ativo):
    """Pergunta dia/mês, horário e intervalo. Retorna um Pedido pronto, ou None se cancelado."""
    escolha = escolher_ativo(texto_ativo)
    if escolha is None:
        return None
    base = dados.Pedido(ticker=escolha[0], nome=escolha[1])
    agora = pd.Timestamp.now(tz=dados.FUSO)
    print(
        f"\nAtivo: {ativos.rotulo(base.ticker, base.nome)}   |   agora: {agora:%d/%m/%Y %H:%M} (Brasília)"
    )
    print("(digite 'cancelar' em qualquer pergunta para voltar ao início)")

    r = perguntar(
        "2) Qual dia e mês? (ex.: 08/10 ou 08/10/2025; Enter = hoje): ",
        lambda t: dados.interpretar_dia_mes(t, agora),
    )
    if r is None:
        return None
    data = r[0]

    r = perguntar(
        "3) Qual horário? (ex.: 14:30; Enter = "
        + ("agora" if data == agora.date() else "fim do dia")
        + "): ",
        dados.interpretar_horario,
    )
    if r is None:
        return None
    hora = r[0]

    sugestao = "1d" if (hora is None and data != agora.date()) else "1h"

    def validar_intervalo(t):
        t = (t or sugestao).lower()
        if t not in cfg.INTERVALOS:
            return None, f"Intervalo inválido. Opções: {', '.join(cfg.INTERVALOS)}."
        return t, None

    r = perguntar(
        f"4) Qual intervalo das barras? ({', '.join(cfg.INTERVALOS)}; Enter = {sugestao}): ",
        validar_intervalo,
    )
    if r is None:
        return None
    base.intervalo = r[0]

    momento, aviso = dados.montar_momento(data, hora, agora)
    if aviso:
        print("  " + aviso)
    base.momento = momento
    base.minutos_atras = None  # sem momento escolhido, vale o padrão de cada intervalo
    if momento is not None:
        formato = "%d/%m/%Y" if hora is None else "%d/%m/%Y %H:%M"
        print(
            f"\nAnalisando o mercado como estava em {momento:{formato}} "
            "(só dados anteriores a esse momento)."
        )
    return base


def main():
    print("ANALISADOR DE ATIVOS (versão completa)")
    print("Digite 'ajuda' para ver exemplos e 'sair' para encerrar.")
    while True:
        entrada = input("\n1) Ativo (nome ou sigla): ").strip()
        baixa = entrada.lower()
        if baixa in ("sair", "exit", "q"):
            break
        if baixa in ("ajuda", "help", "?"):
            print(AJUDA)
            continue

        if baixa.startswith("monitorar "):
            resto = entrada[len("monitorar ") :]
            m = re.search(r"\bcada=(\d{1,4})\b", resto, re.IGNORECASE)
            cada = int(m.group(1)) if m else 5
            resto = re.sub(r"\bcada=\d{1,4}\b", "", resto, flags=re.IGNORECASE).strip()
            pedido = dados.interpretar_entrada(resto)
            if pedido is None:
                print("Entrada inválida. Exemplo: monitorar BTC 1h cada=5")
                continue
            escolha = escolher_ativo(resto.split()[0], confirmar=False)
            if escolha is None:
                continue
            pedido.ticker, pedido.nome = escolha
            alertas.monitorar(pedido, cada_min=cada)
            continue

        pedido = dados.interpretar_entrada(entrada)
        if pedido is not None and len(entrada.split()) > 1:  # atalho de uma linha
            escolha = escolher_ativo(entrada.split()[0], confirmar=False)
            if escolha is None:
                continue
            pedido.ticker, pedido.nome = escolha
            print(f"Ativo: {ativos.rotulo(pedido.ticker, pedido.nome)}")
        else:  # nome ou sigla: fluxo guiado
            pedido = fluxo_guiado(entrada)
        if pedido is not None:
            executar_analise(pedido)


if __name__ == "__main__":
    main()
