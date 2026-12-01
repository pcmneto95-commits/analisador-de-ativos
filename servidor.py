"""
servidor.py - Site local do analisador.   Uso:  python servidor.py   e abra  http://127.0.0.1:8000

Usa SÓ a biblioteca padrão do Python (nada novo para instalar). Reaproveita todo o código existente
(dados, relatorio, parecer...) e entrega o resultado em JSON para a página em web/.
Só aceita conexões deste computador (config.SERVIDOR_HOST).
"""

import json
import math
import sys
import threading
import webbrowser
from datetime import date
from datetime import time as hora_t
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd

import ativos
import config as cfg
import dados
import diario
import frescor
import indicadores
import relatorio
import visao_binance

PASTA_WEB = Path(__file__).resolve().parent / "web"
TIPOS = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
_trava = (
    threading.Lock()
)  # uma análise de cada vez (o histórico em CSV não é simultâneo)


# ----------------------------------------------------------------------
# Conversão para JSON (numpy, NaN, datas)
# ----------------------------------------------------------------------
def limpar(x):
    if isinstance(x, dict):
        return {str(k): limpar(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [limpar(v) for v in x]
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return None if (math.isnan(x) or math.isinf(x)) else float(x)
    if isinstance(x, (pd.Timestamp,)):
        return x.isoformat()
    if x is None or isinstance(x, (int, str)):
        return x
    return str(x)


def _serie(d, col, n):
    return [None if pd.isna(v) else float(v) for v in d[col].tail(n)]


def graficos_para_site(rel, n):
    """Candles, médias da Binance (7/25/99), volume e linhas de referência para o gráfico do site."""
    d = rel.d
    t = d.tail(n)
    # a biblioteca do gráfico mostra horário UTC; passamos o horário de Brasília "como se fosse UTC"
    # para o eixo bater com o relógio de Brasília (igual à tela da Binance).
    ts = [
        int(i.tz_localize(None).timestamp())
        if i.tzinfo is not None
        else int(i.timestamp())
        for i in t.index
    ]
    velas = []
    for k, (idx, r) in enumerate(t.iterrows()):
        velas.append(
            {
                "time": ts[k],
                "open": float(r["Open"]),
                "high": float(r["High"]),
                "low": float(r["Low"]),
                "close": float(r["Close"]),
                "volume": float(r["Volume"]),
            }
        )
    mas = {}
    for per in (7, 25, 99):
        s = d["Close"].rolling(per).mean().tail(n)
        mas[f"ma{per}"] = [
            {"time": ts[k], "value": float(v)} for k, v in enumerate(s) if pd.notna(v)
        ]
    vma = d["Volume"].rolling(10).mean().tail(n)
    mas["vma10"] = [
        {"time": ts[k], "value": float(v)} for k, v in enumerate(vma) if pd.notna(v)
    ]
    out = {"velas": velas, "medias": mas}
    try:
        out.update(_series_mini(d, ts, n))
    except Exception:
        out.update(
            {"ifr7": [], "ifr14": [], "gatilhos": [], "gatilhos_resumo": None}
        )  # mini-gráficos são opcionais
    return out


def _ifr(close, n):
    """IFR/RSI de Wilder com período n (mesma conta do Profit)."""
    delta = close.diff()
    ganho = indicadores.wilder(delta.clip(lower=0), n)
    perda = indicadores.wilder(-delta.clip(upper=0), n)
    rs = ganho / perda.replace(0, np.nan)
    ifr = (100 - 100 / (1 + rs)).where(perda != 0, 100.0)
    ifr[ganho.isna()] = np.nan
    return ifr


def _series_mini(d, ts, n, depois=5):
    """Dados dos mini-gráficos: IFR 7 e 14, e gatilhos barra a barra.
    Gatilho de compra = fechar acima da máxima das 20 barras anteriores; de venda = fechar abaixo da mínima
    (a mesma regra do 'gatilho' do site). Para cada um, mede o que o preço fez `depois` barras à frente."""
    ifr = {p: _ifr(d["Close"], p).tail(n) for p in (7, 14)}
    topo = d["High"].shift(1).rolling(visao_binance.ROMPIMENTO).max()
    fundo = d["Low"].shift(1).rolling(visao_binance.ROMPIMENTO).min()
    c = d["Close"]
    lado = pd.Series(0, index=d.index)
    lado[c > topo] = 1
    lado[c < fundo] = -1
    fut = c.shift(-depois)
    mov = ((fut / c - 1) * 100 * lado).where(
        lado != 0
    )  # % a favor do sinal (positivo = acertou)
    lado, mov = lado.tail(n), mov.tail(n)
    gat = []
    for k in range(len(lado)):
        v = int(lado.iloc[k])
        m = mov.iloc[k]
        gat.append(
            {"time": ts[k], "lado": v, "depois_pct": float(m) if pd.notna(m) else None}
        )
    com = [g for g in gat if g["lado"] != 0]
    medidos = [g for g in com if g["depois_pct"] is not None]
    acertos = sum(1 for g in medidos if g["depois_pct"] > 0)
    resumo = {
        "barras_depois": depois,
        "compras": sum(1 for g in com if g["lado"] == 1),
        "vendas": sum(1 for g in com if g["lado"] == -1),
        "medidos": len(medidos),
        "acertos": acertos,
        "janela": visao_binance.ROMPIMENTO,
    }
    return {
        "ifr7": [
            {"time": ts[k], "value": float(v)}
            for k, v in enumerate(ifr[7])
            if pd.notna(v)
        ],
        "ifr14": [
            {"time": ts[k], "value": float(v)}
            for k, v in enumerate(ifr[14])
            if pd.notna(v)
        ],
        "gatilhos": gat,
        "gatilhos_resumo": resumo,
    }


def montar_resposta(rel):
    r = rel.resumo
    vb = r.get("visao_binance") or {}
    plano = r.get("plano") or {}
    out = {
        "ativo": r["ativo"],
        "ticker": r["ticker"],
        "nome": r["nome"],
        "intervalo": r["intervalo"],
        "intervalo_nome": cfg.INTERVALOS[r["intervalo"]][1],
        "momento": r["momento"],
        "preco": r["preco"],
        "rotulo": r["rotulo"],
        "alta": r["alta"],
        "baixa": r["baixa"],
        "neutra": r["neutra"],
        "regime": r["regime"],
        "mtf": r["mtf"],
        "checklist": r["checklist"],
        "alerta24": r["alerta24"],
        "indice": r["indice"],
        "indice_rotulo": r["indice_rotulo"],
        "parecer": r["parecer"],
        "plano": plano,
        "itens_tendencia": r["itens_tendencia"],
        "detalhe_mtf": r["detalhe_mtf"],
        "visao": {
            k: vb.get(k)
            for k in (
                "gatilhos",
                "contexto",
                "gatilhos_alta",
                "gatilhos_baixa",
                "pressao",
                "desequilibrio_livro",
                "fluxo_atual",
                "fluxo_trades",
                "fluxo_barra",
                "nivel_compra",
                "nivel_venda",
                "preco_vivo",
            )
        },
        "tem_ao_vivo": "pressao" in vb,
        "zonas": (r.get("zonas") or {}).get("zonas", []),
        "paredes": (r.get("zonas") or {}).get("paredes"),
        "alertas_zonas": (r.get("zonas") or {}).get("alertas", []),
        "pesquisa": r.get("pesquisa") or {"disponivel": False},
        "zonas_geral": (r.get("zonas") or {}).get("geral", {}),
        "secoes": [{"titulo": t, "linhas": list(l)} for t, l in rel.secoes],
        "cabecalho": list(rel.cabecalho),
        "fonte": getattr(rel.d_full, "attrs", {}).get("fonte", ""),
        "grafico": graficos_para_site(rel, cfg.SITE_BARRAS),
    }
    return limpar(out)


# ----------------------------------------------------------------------
# Lógica das rotas
# ----------------------------------------------------------------------
def buscar(texto):
    texto = (texto or "").strip()[:60]
    if len(texto) < 2:
        return []
    return [
        {
            "ticker": c.ticker,
            "nome": c.nome,
            "tipo": c.tipo,
            "bolsa": c.bolsa,
            "rotulo": ativos.descrever(c),
        }
        for c in ativos.resolver(texto)
    ]


def analisar(corpo):
    """corpo: dict com ticker, nome, data (YYYY-MM-DD ou vazio), hora (HH:MM ou vazio), intervalo,
    capital, risco, rapido. Retorna (status, dict)."""
    ticker = str(corpo.get("ticker", "")).strip().upper()
    if not cfg.PADRAO_TICKER.match(ticker) and ticker != "TESTE":
        return 400, {"erro": "Ativo inválido."}
    intervalo = str(corpo.get("intervalo", "1h")).lower()
    if intervalo not in cfg.INTERVALOS:
        return 400, {"erro": f"Intervalo inválido. Use: {', '.join(cfg.INTERVALOS)}."}
    try:
        capital = float(corpo.get("capital") or cfg.CAPITAL_PADRAO)
        risco = float(corpo.get("risco") or cfg.RISCO_PADRAO_PCT)
    except (TypeError, ValueError):
        return 400, {"erro": "Capital ou risco inválido."}
    if not (1 <= capital <= 1e9) or not (0.1 <= risco <= 10):
        return 400, {
            "erro": "Capital (1 a 1 bilhão) ou risco (0,1% a 10%) fora do limite."
        }

    agora = pd.Timestamp.now(tz=dados.FUSO)
    data_txt, hora_txt = (
        str(corpo.get("data") or "").strip(),
        str(corpo.get("hora") or "").strip(),
    )
    try:
        data = date.fromisoformat(data_txt) if data_txt else agora.date()
        hora = hora_t.fromisoformat(hora_txt) if hora_txt else None
    except ValueError:
        return 400, {"erro": "Data ou horário inválido."}
    if data > agora.date():
        return 400, {"erro": "A data não pode ser no futuro."}
    if data < date(2000, 1, 1):
        return 400, {
            "erro": "Data muito antiga: não há dados de mercado confiáveis antes de 2000."
        }

    pedido = dados.Pedido(
        ticker=ticker, nome=(str(corpo.get("nome") or "").strip()[:80] or None)
    )
    pedido.intervalo, pedido.capital, pedido.risco_pct = intervalo, capital, risco
    pedido.rapido = bool(corpo.get("rapido"))
    momento, aviso = dados.montar_momento(data, hora, agora)
    pedido.momento = momento
    if momento is None and intervalo != "1d":
        pedido.minutos_atras = 0

    with _trava:
        df = dados.baixar_dados(pedido.ticker, pedido.intervalo, silencioso=True)
        if df is None:
            return 502, {
                "erro": "Não consegui baixar dados desse ativo agora (sem internet ou símbolo errado)."
            }
        erro = dados.resolver_momento(pedido, df)
        if erro:
            return 422, {"erro": erro}
        if len(df) - pedido.barras_atras < cfg.MIN_BARRAS:
            return 422, {
                "erro": f"Dados insuficientes (mínimo de {cfg.MIN_BARRAS} barras). "
                "Confira o ativo, o intervalo ou a data."
            }
        rel = relatorio.montar_relatorio(pedido, df)
        try:
            relatorio.salvar(rel, gerar_grafico=False)
        except Exception:
            pass  # salvar é opcional; o site continua
    resp = montar_resposta(rel)
    resp["aviso"] = aviso
    resp["frescor"] = frescor.montar(
        ticker, df.index[-1], intervalo, passado=momento is not None
    )
    return 200, resp


def rota_diario(rota, corpo):
    """Operações do diário. Erros de validação voltam como 400 com a mensagem para o usuário."""
    try:
        if rota == "/api/diario/nova":
            op = diario.nova(corpo)
        elif rota == "/api/diario/fechar":
            op = diario.fechar(
                corpo.get("id"),
                corpo.get("saida"),
                corpo.get("data_saida"),
                corpo.get("motivo"),
            )
        else:
            diario.apagar(corpo.get("id"))
            op = {"ok": True}
    except ValueError as erro:
        return 400, {"erro": str(erro)}
    ops = diario.carregar()
    return 200, limpar(
        {
            "operacao": op,
            "operacoes": list(reversed(ops)),
            "estatisticas": diario.estatisticas(ops),
        }
    )


# ----------------------------------------------------------------------
# HTTP
# ----------------------------------------------------------------------
class Manipulador(BaseHTTPRequestHandler):
    server_version = "Analisador/1.0"

    def log_message(self, formato, *args):  # silencioso (o terminal fica limpo)
        pass

    def _enviar(self, status, corpo, tipo="application/json; charset=utf-8"):
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo, ensure_ascii=False, allow_nan=False).encode(
                "utf-8"
            )
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:",
        )
        self.end_headers()
        self.wfile.write(corpo)

    def _host_ok(self):
        """Só aceita pedidos feitos para o endereço local (barra DNS rebinding)."""
        host = (self.headers.get("Host") or "").lower()
        porta = self.server.server_address[1]
        return host in (
            f"127.0.0.1:{porta}",
            f"localhost:{porta}",
            "127.0.0.1",
            "localhost",
        )

    def do_GET(self):
        if not self._host_ok():
            return self._enviar(403, {"erro": "host não permitido"})
        url = urlparse(self.path)
        if url.path == "/api/diario":
            ops = diario.carregar()
            return self._enviar(
                200,
                limpar(
                    {
                        "operacoes": list(reversed(ops)),
                        "estatisticas": diario.estatisticas(ops),
                    }
                ),
            )
        if url.path == "/api/buscar":
            try:
                return self._enviar(
                    200, limpar(buscar(parse_qs(url.query).get("q", [""])[0]))
                )
            except Exception:
                return self._enviar(200, [])
        caminho = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
        alvo = (PASTA_WEB / caminho).resolve()
        if PASTA_WEB.resolve() not in alvo.parents or not alvo.is_file():
            return self._enviar(404, {"erro": "não encontrado"})
        self._enviar(
            200,
            alvo.read_bytes(),
            TIPOS.get(alvo.suffix.lower(), "application/octet-stream"),
        )

    def do_POST(self):
        if not self._host_ok():
            return self._enviar(403, {"erro": "host não permitido"})
        # application/json obriga o navegador a pedir permissão (CORS) a outros sites: barra CSRF
        if (
            not (self.headers.get("Content-Type") or "")
            .lower()
            .startswith("application/json")
        ):
            return self._enviar(415, {"erro": "use Content-Type: application/json"})
        rota = urlparse(self.path).path
        if rota not in (
            "/api/analisar",
            "/api/diario/nova",
            "/api/diario/fechar",
            "/api/diario/apagar",
        ):
            return self._enviar(404, {"erro": "não encontrado"})
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            if not 0 < tamanho <= 10_000:
                return self._enviar(400, {"erro": "pedido inválido"})
            corpo = json.loads(self.rfile.read(tamanho).decode("utf-8"))
            if not isinstance(corpo, dict):
                raise TypeError
        except (ValueError, TypeError, UnicodeDecodeError):
            return self._enviar(400, {"erro": "pedido inválido"})
        try:
            if rota == "/api/analisar":
                status, resp = analisar(corpo)
            else:
                status, resp = rota_diario(rota, corpo)
        except Exception as erro:
            status, resp = (
                500,
                {"erro": f"Erro ao analisar ({type(erro).__name__}): {erro}"},
            )
        self._enviar(status, resp)

    def _metodo_nao_suportado(self):
        self._enviar(405, {"erro": "método não permitido"})

    do_PUT = do_DELETE = do_PATCH = _metodo_nao_suportado


def criar_servidor(host=None, porta=None):
    return ThreadingHTTPServer(
        (host or cfg.SERVIDOR_HOST, porta if porta is not None else cfg.SERVIDOR_PORTA),
        Manipulador,
    )


def _criar_com_porta_livre():
    """Se a porta padrão estiver ocupada (ex.: o servidor antigo ainda aberto), tenta as próximas 10."""
    base = cfg.SERVIDOR_PORTA
    for porta in range(base, base + 11):
        try:
            return criar_servidor(porta=porta), porta
        except OSError:
            continue
    raise SystemExit(
        f"Não achei porta livre entre {base} e {base + 10}. Feche outros servidores abertos e tente de novo."
    )


def main():
    for fluxo in (
        sys.stdout,
        sys.stderr,
    ):  # acento ou símbolo nunca derruba o console do Windows
        try:
            fluxo.reconfigure(errors="replace")
        except Exception:
            pass
    srv, porta = _criar_com_porta_livre()
    url = f"http://{cfg.SERVIDOR_HOST}:{srv.server_address[1]}"
    if porta != cfg.SERVIDOR_PORTA:
        print(
            f"Aviso: a porta {cfg.SERVIDOR_PORTA} estava ocupada (talvez o servidor antigo ainda esteja aberto). Usando a {porta}."
        )
    print(f"Analisador no ar: {url}   (Ctrl+C para parar)")
    try:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrado.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
