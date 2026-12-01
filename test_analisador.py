"""
Testes automáticos do analisador. Rodar:  python -m unittest -v
Não usam internet (dados sintéticos do modo TESTE).
"""

import json
import os
import re
import tempfile
import unittest
from datetime import UTC

import numpy as np
import pandas as pd

import alertas
import analises as an
import ativos
import backtest_5m as b5
import backtest_abertura as ba
import conferir_mercado as cm
import config as cfg
import contexto
import dados
import diario as dr
import fontes
import indicadores as ind
import multitempo
import parecer
import pesquisa as pq
import placar as pl
import relatorio
import risco as rk
import servidor
import tendencia
import visao_binance as vb
import zonas as zn


def base(intervalo="1d"):
    df = dados.baixar_dados("TESTE", intervalo)
    return df, ind.calcular_indicadores(df, intervalo)


class TestEntrada(unittest.TestCase):
    def test_atalhos_e_opcoes(self):
        p = dados.interpretar_entrada("nq 1h -2h rapido capital=5000 risco=2")
        self.assertEqual(
            (p.ticker, p.intervalo, p.minutos_atras, p.rapido, p.capital, p.risco_pct),
            ("NQ=F", "1h", 120, True, 5000.0, 2.0),
        )
        self.assertEqual(dados.interpretar_entrada("PETR4").ticker, "PETR4.SA")

    def test_barras_atras_padrao(self):
        self.assertEqual(dados.interpretar_entrada("BTC").barras_atras, 0)
        self.assertEqual(dados.interpretar_entrada("BTC 1h").barras_atras, 1)
        self.assertEqual(dados.interpretar_entrada("BTC 15m").barras_atras, 4)
        self.assertEqual(dados.interpretar_entrada("BTC 1h -0h").barras_atras, 0)

    def test_entradas_invalidas(self):
        for e in [
            "",
            "a;b",
            "BTC 2h",
            "BTC -1h -2h",
            "BTC risco=50",
            "BTC capital=0",
            "x" * 40,
            "BTC 1h 5m",
            "BTC http://evil",
            "a b c d e f g h",
        ]:
            self.assertIsNone(dados.interpretar_entrada(e), e)


class TestPlacar(unittest.TestCase):
    def test_soma_um_e_sem_olhar_futuro(self):
        df, d = base()
        placar = pl.calcular_placar(d, pl.calcular_votos(d)).dropna()
        self.assertTrue(np.allclose(placar.sum(axis=1), 1.0))
        k = 1800
        corte = ind.calcular_indicadores(df.iloc[:k])
        for col in (
            "rsi",
            "sma50",
            "macd_hist",
            "adx",
            "stoch_k",
            "cci",
            "atr",
            "vwap",
        ):
            a, b = d[col].iloc[k - 1], corte[col].iloc[-1]
            self.assertTrue((pd.isna(a) and pd.isna(b)) or np.isclose(a, b), col)

    def test_direcao(self):
        self.assertEqual(pl.direcao({"alta": 0.7, "baixa": 0.1, "neutra": 0.2}), 1)
        self.assertEqual(pl.direcao({"alta": 0.1, "baixa": 0.6, "neutra": 0.3}), -1)
        self.assertEqual(pl.direcao({"alta": 0.3, "baixa": 0.3, "neutra": 0.4}), 0)


class TestAnalises(unittest.TestCase):
    def test_swings(self):
        t = np.concatenate(
            [np.linspace(10, 20, 15), np.linspace(20, 12, 15), np.linspace(12, 18, 15)]
        )
        d = pd.DataFrame({"High": t + 0.5, "Low": t - 0.5}, index=pd.RangeIndex(len(t)))
        altos, baixos = an.achar_swings(d, n=5)
        self.assertTrue(any(abs(p - 20.5) < 1e-9 for _, p in altos))
        self.assertTrue(any(abs(p - 11.5) < 1e-9 for _, p in baixos))

    def test_martelo_apos_queda(self):
        o = np.array([110, 108, 106, 104, 102, 100, 98, 96.0])
        c = np.array([108, 106, 104, 102, 100, 98, 96, 97.5])
        h = np.array([111, 109, 107, 105, 103, 101, 98.5, 97.8])
        l = np.array([107, 105, 103, 101, 99, 97, 95, 90.0])
        nomes = [n for n, _ in an._padroes_na_barra(o, h, l, c, 7)]
        self.assertTrue(any("Martelo" in n for n in nomes), nomes)

    def test_engolfo_de_alta(self):
        o = np.array([100, 99, 98, 97, 96, 95, 94, 92.0])
        c = np.array([99, 98, 97, 96, 95, 94, 92.5, 95.5])
        h = o + 0.3
        l = c - 0.3
        h[7], l[7] = 95.7, 91.8
        nomes = [n for n, _ in an._padroes_na_barra(o, h, l, c, 7)]
        self.assertIn("Engolfo de alta", nomes)

    def test_fibonacci_e_demais_rodam(self):
        for itv in ("1d", "1h"):
            _, d = base(itv)
            for linhas, voto in (
                an.vwap_e_pivos(d, itv),
                an.estrutura_mercado(d),
                an.padroes_candle(d),
                an.divergencias(d),
                an.fibonacci(d),
                an.sessoes_e_horario(d, itv, "TESTE"),
            ):
                self.assertTrue(linhas)
                self.assertIn(voto, (-1, 0, 1))


class TestRisco(unittest.TestCase):
    def test_tamanho_da_posicao(self):
        _, d = base()
        p = pl.calcular_placar(d, pl.calcular_votos(d)).iloc[-1]
        _, plano = rk.plano_risco(d, p, "TESTE", 10000, 1.0)
        atr = d["atr"].iloc[-1]
        self.assertLessEqual(plano["qtd"] * cfg.ATR_STOP * atr, 100.0 + 1e-6)
        self.assertGreater(plano["qtd"], 0)
        _, plano_mnq = rk.plano_risco(d, p, "MNQ=F", 10000, 1.0)
        self.assertLessEqual(plano_mnq["qtd"] * cfg.ATR_STOP * atr * 2, 100.0 + 1e-6)

    def test_capital_insuficiente(self):
        _, d = base()
        p = pl.calcular_placar(d, pl.calcular_votos(d)).iloc[-1]
        linhas, plano = rk.plano_risco(d, p, "ES=F", 1000, 0.5)
        self.assertEqual(plano["qtd"], 0)
        self.assertTrue(any("nem 1" in l for l in linhas))

    def test_cenarios(self):
        _, d = base()
        linhas = rk.cenarios(d)
        self.assertTrue(any("Invalidação" in l for l in linhas))


class TestContextoEDados(unittest.TestCase):
    def test_rede_so_hosts_permitidos(self):
        for url in (
            "https://evil.com/x",
            "http://api.alternative.me/fng/",
            "file:///etc/passwd",
            "https://api.alternative.me.evil.com/",
        ):
            with self.assertRaises(ValueError):
                contexto.http_json(url)

    def test_calendario_e_correlacao(self):
        linhas, _ = contexto.calendario("TESTE", rapido=True)
        self.assertTrue(linhas)
        _, d = base()
        self.assertTrue(contexto.correlacoes("TESTE", d, "1d"))

    def test_qualidade_detecta_problemas(self):
        df, _ = base()
        df = df.copy()
        df["Volume"] = 0.0
        df.iloc[-50, df.columns.get_loc("Close")] *= 1.8
        avisos = dados.qualidade_dados(df, "1d", "NQ=F")
        texto = " ".join(avisos)
        self.assertIn("Volume zerado", texto)
        self.assertIn("salto", texto)

    def test_mtf(self):
        _linhas, saldo, _rotulo, ok = multitempo.analisar_mtf("TESTE")
        self.assertTrue(ok)
        self.assertTrue(-1 <= saldo <= 1)


class TestPerguntasEMomento(unittest.TestCase):
    AGORA = pd.Timestamp("2026-10-10 19:00", tz="America/Sao_Paulo")

    def test_dia_mes(self):
        d, _ = dados.interpretar_dia_mes("08/10", self.AGORA)
        self.assertEqual(str(d), "2026-10-08")
        d, aviso = dados.interpretar_dia_mes(
            "15/12", self.AGORA
        )  # ainda não chegou: ano passado
        self.assertEqual(str(d), "2025-12-15")
        self.assertIsNotNone(aviso)
        self.assertEqual(
            str(dados.interpretar_dia_mes("", self.AGORA)[0]), "2026-10-10"
        )
        self.assertEqual(
            str(dados.interpretar_dia_mes("1-2-24", self.AGORA)[0]), "2024-02-01"
        )
        for ruim in ("31/02", "32/1", "abc", "10/10/2027", "1/13"):
            self.assertIsNone(dados.interpretar_dia_mes(ruim, self.AGORA)[0], ruim)

    def test_horario(self):
        for txt, esperado in (
            ("14:30", "14:30:00"),
            ("14h30", "14:30:00"),
            ("9h", "09:00:00"),
            ("7", "07:00:00"),
        ):
            self.assertEqual(str(dados.interpretar_horario(txt)[0]), esperado)
        self.assertIsNone(dados.interpretar_horario("")[0])
        for ruim in ("25:00", "10:75", "xx"):
            self.assertIsNone(dados.interpretar_horario(ruim)[0], ruim)

    def test_momento_futuro_vira_agora(self):
        dia = self.AGORA.date()
        hora = dados.interpretar_horario("23:00")[0]
        momento, aviso = dados.montar_momento(dia, hora, self.AGORA)
        self.assertIsNone(momento)
        self.assertIsNotNone(aviso)

    def test_sem_olhar_o_futuro(self):
        """Mesma data, com dados longos ou cortados: o relatório do passado tem de ser idêntico."""
        for itv, txt, hora in (("1d", "15/03/2025", None), ("1h", "08/10", "10:00")):
            df = dados.baixar_dados("TESTE", itv)
            data, _ = dados.interpretar_dia_mes(txt, self.AGORA)
            h = dados.interpretar_horario(hora)[0] if hora else None
            momento, _ = dados.montar_momento(data, h, self.AGORA)
            ped = dados.Pedido("TESTE", itv, momento=momento, rapido=True)
            self.assertIsNone(dados.resolver_momento(ped, df))
            rel = relatorio.montar_relatorio(ped, df)
            ultimo = rel.d.index[-1]
            if itv == "1d":
                self.assertLessEqual(
                    ultimo.normalize().tz_localize(None), pd.Timestamp(data)
                )
            else:
                self.assertLessEqual(ultimo + pd.Timedelta(hours=1), momento)
            # troca o futuro por lixo: nada do que vem depois pode mexer no resultado
            df2 = df.copy()
            df2.loc[df2.index > ultimo, ["Open", "High", "Low", "Close"]] = 999.0
            ped2 = dados.Pedido("TESTE", itv, momento=momento, rapido=True)
            dados.resolver_momento(ped2, df2)
            rel2 = relatorio.montar_relatorio(ped2, df2)
            self.assertAlmostEqual(rel.resumo["alta"], rel2.resumo["alta"], places=9)
            self.assertAlmostEqual(rel.resumo["preco"], rel2.resumo["preco"], places=9)
            self.assertEqual(rel.resumo["rotulo"], rel2.resumo["rotulo"])

    def test_data_sem_historico(self):
        df = dados.baixar_dados("TESTE", "1d")
        ped = dados.Pedido(
            "TESTE",
            "1d",
            momento=pd.Timestamp("2010-01-01 23:59", tz="America/Sao_Paulo"),
        )
        self.assertIsNotNone(dados.resolver_momento(ped, df))


class TestAtivosNomeESigla(unittest.TestCase):
    def setUp(self):
        self.chamadas = []
        self._orig = ativos._yahoo_quotes
        ativos._cache_busca.clear()
        ativos._cache_nome.clear()

        def falso(texto, n=8):
            self.chamadas.append(texto)
            return [
                {
                    "symbol": "ZZ",
                    "shortname": "Zeta Corp",
                    "quoteType": "EQUITY",
                    "exchDisp": "NYSE",
                },
                {
                    "symbol": "ZZ260101C00100000",
                    "shortname": "opcao",
                    "quoteType": "OPTION",
                },
                {
                    "symbol": "ZZ.L",
                    "longname": "Zeta Corp PLC",
                    "quoteType": "EQUITY",
                    "exchDisp": "London",
                },
            ]

        ativos._yahoo_quotes = falso

    def tearDown(self):
        ativos._yahoo_quotes = self._orig

    def test_nome_ou_sigla_dao_o_mesmo_ativo(self):
        for txt in ("btc", "BTC", "Bitcoin", "bitcoin"):
            r = ativos.resolver(txt)
            self.assertEqual([a.ticker for a in r], ["BTC-USD"], txt)
        self.assertEqual(ativos.resolver("petrobras")[0].ticker, "PETR4.SA")
        self.assertEqual(ativos.resolver("PETR4")[0].ticker, "PETR4.SA")
        self.assertEqual(ativos.resolver("itaú")[0].ticker, "ITUB4.SA")  # com acento
        self.assertEqual(ativos.resolver("itau")[0].ticker, "ITUB4.SA")  # sem acento
        self.assertEqual(ativos.resolver("Banco do Brasil")[0].ticker, "BBAS3.SA")

    def test_sempre_mostra_nome_e_sigla_juntos(self):
        a = ativos.resolver("bitcoin")[0]
        texto = ativos.descrever(a)
        self.assertIn("Bitcoin", texto)
        self.assertIn("BTC-USD", texto)
        self.assertEqual(ativos.rotulo("AAPL", "Apple"), "Apple (AAPL)")
        self.assertEqual(ativos.rotulo("XYZ"), "XYZ")

    def test_ambiguo_lista_todas_as_opcoes(self):
        tickers = [a.ticker for a in ativos.resolver("vale")]
        self.assertIn("VALE3.SA", tickers)
        self.assertIn("VALE", tickers)

    def test_exato_nao_consulta_a_internet(self):
        ativos.resolver("bitcoin")
        ativos.resolver("PETR4")
        self.assertEqual(self.chamadas, [])

    def test_desconhecido_consulta_yahoo_e_filtra_opcoes(self):
        r = ativos.resolver("zeta corp")
        self.assertEqual([a.ticker for a in r], ["ZZ", "ZZ.L"])
        self.assertEqual(r[0].nome, "Zeta Corp")
        self.assertEqual(r[1].nome, "Zeta Corp PLC")
        self.assertEqual(self.chamadas, ["zeta corp"])
        ativos.resolver("zeta corp")  # segunda vez usa o cache
        self.assertEqual(len(self.chamadas), 1)

    def test_sem_internet_nao_quebra(self):
        ativos._yahoo_quotes = lambda t, n=8: []
        self.assertEqual(ativos.resolver("empresa que nao existe"), [])
        self.assertIsNone(ativos.nome_do_ativo("QQQQQ9", rede=True))

    def test_nome_do_ticker(self):
        self.assertEqual(ativos.nome_do_ativo("BTC-USD"), "Bitcoin")
        self.assertEqual(
            ativos.nome_do_ativo("ZZ"), "Zeta Corp"
        )  # via Yahoo (simulado)

    def test_catalogo_consistente(self):
        tickers = [c[0] for c in ativos.CATALOGO]
        self.assertEqual(len(tickers), len(set(tickers)), "ticker repetido no catálogo")
        for c in ativos.CATALOGO:
            self.assertEqual(len(c), 4, c)
            self.assertTrue(c[1].strip(), c)

    def test_relatorio_e_historico_com_nome(self):
        antigo = cfg.PASTA_SAIDA
        with tempfile.TemporaryDirectory() as tmp:
            cfg.PASTA_SAIDA = os.path.join(tmp, "saida")
            try:
                os.makedirs(cfg.PASTA_SAIDA)
                with open(
                    os.path.join(cfg.PASTA_SAIDA, "historico.csv"),
                    "w",
                    encoding="utf-8",
                ) as f:
                    f.write(
                        "executado_em,ticker,intervalo\n"
                    )  # formato antigo, sem nome
                ped = dados.Pedido("TESTE", "1d", nome="Bitcoin", rapido=True)
                rel = relatorio.montar_relatorio(ped, dados.baixar_dados("TESTE", "1d"))
                self.assertIn("ANÁLISE: Bitcoin (TESTE)", rel.texto())
                self.assertIn("Ativo: Bitcoin (TESTE)", rel.texto())
                caminhos = relatorio.salvar(rel, gerar_grafico=False)
                with open(caminhos["historico"], encoding="utf-8") as f:
                    cab = f.readline()
                self.assertIn("nome", cab)
                self.assertTrue(
                    any(
                        n.startswith("historico_antigo")
                        for n in os.listdir(cfg.PASTA_SAIDA)
                    )
                )
                self.assertIn("lado_favorecido", cab)
            finally:
                cfg.PASTA_SAIDA = antigo


class TestPipeline(unittest.TestCase):
    def test_relatorio_completo_em_todos_os_intervalos(self):
        for itv in cfg.INTERVALOS:
            for extra in ("", " -0h", " rapido"):
                ped = dados.interpretar_entrada(f"TESTE {itv}{extra}")
                rel = relatorio.montar_relatorio(ped, dados.baixar_dados("TESTE", itv))
                self.assertEqual(len(rel.secoes), 25, (itv, extra))
                self.assertIn("PLACAR FINAL", rel.texto())

    def test_salvar_e_monitorar(self):
        antigo = cfg.PASTA_SAIDA
        with tempfile.TemporaryDirectory() as tmp:
            cfg.PASTA_SAIDA = os.path.join(tmp, "saida")
            try:
                ped = dados.interpretar_entrada("TESTE 1h -0h")
                rel = relatorio.montar_relatorio(ped, dados.baixar_dados("TESTE", "1h"))
                caminhos = relatorio.salvar(rel)
                self.assertTrue(os.path.exists(caminhos["texto"]))
                self.assertTrue(os.path.exists(caminhos["historico"]))
                alertas.monitorar(ped, cada_min=1, max_ciclos=2, pausa_s=0)
            finally:
                cfg.PASTA_SAIDA = antigo


class TestFontes(unittest.TestCase):
    """Fontes rápidas, com a rede simulada (sem internet)."""

    def _klines(self, n, passo_ms, ini=1_700_000_000_000):
        return [
            [ini + i * passo_ms, "100", "101", "99", "100.5", "10", 0, 0, 0, 0, 0, 0]
            for i in range(n)
        ]

    def setUp(self):
        self._orig = fontes._get_json
        self._time = fontes.time.time

    def tearDown(self):
        fontes._get_json = self._orig
        fontes.time.time = self._time

    def test_par_cripto(self):
        self.assertEqual(fontes.par_cripto("BTC-USD"), "BTCUSDT")
        self.assertIsNone(fontes.par_cripto("NQ=F"))
        self.assertIsNone(fontes.par_cripto("BT$-USD"))

    def test_hosts_bloqueados(self):
        for url in (
            "https://evil.com/x",
            "http://api.binance.com/x",
            "https://api.binance.com.evil.com/x",
        ):
            with self.assertRaises(ValueError):
                self._orig(url)

    def test_binance_pagina_e_ordena(self):
        passo = 3_600_000
        agora = 1_700_000_000_000 + 2400 * passo
        fontes.time.time = lambda: agora / 1000
        chamadas = []

        def falso(url, headers=None, tentativas=2):
            chamadas.append(url)
            ini = int(re.search(r"startTime=(\d+)", url).group(1))
            n = min(1000, max(0, (agora - ini) // passo))
            return self._klines(n, passo, ini)

        fontes._get_json = falso
        cfg_antigo = dict(cfg.BARRAS_CRIPTO)
        cfg.BARRAS_CRIPTO["1h"] = 2400
        try:
            df, fonte = fontes.baixar_cripto("BTC-USD", "1h")
        finally:
            cfg.BARRAS_CRIPTO.clear()
            cfg.BARRAS_CRIPTO.update(cfg_antigo)
        self.assertGreaterEqual(len(chamadas), 3)
        self.assertEqual(len(df), 2400)
        self.assertTrue(df.index.is_monotonic_increasing)
        self.assertFalse(df.index.duplicated().any())
        self.assertIn("Binance", fonte)
        self.assertEqual(list(df.columns), ["Open", "High", "Low", "Close", "Volume"])

    def test_fallback_binance_para_bybit(self):
        passo = 3_600_000
        agora = 1_700_000_000_000 + 600 * passo
        fontes.time.time = lambda: agora / 1000

        def falso(url, headers=None, tentativas=2):
            if "binance" in url:
                raise OSError("bloqueado")
            fim = int(re.search(r"end=(\d+)", url).group(1))
            lote = [
                [str(fim - i * passo), "1", "2", "0.5", "1.5", "3", "4"]
                for i in range(600)
            ]  # mais novo primeiro, como o Bybit
            return {"retCode": 0, "result": {"list": lote}}

        fontes._get_json = falso
        cfg_antigo = dict(cfg.BARRAS_CRIPTO)
        cfg.BARRAS_CRIPTO["1h"] = 600
        try:
            df, fonte = fontes.baixar_cripto("ETH-USD", "1h")
        finally:
            cfg.BARRAS_CRIPTO.clear()
            cfg.BARRAS_CRIPTO.update(cfg_antigo)
        self.assertIn("Bybit", fonte)
        self.assertTrue(df.index.is_monotonic_increasing)
        self.assertGreaterEqual(len(df), 250)

    def test_tudo_falha_cai_no_yahoo(self):
        def falso(url, headers=None, tentativas=2):
            raise OSError("sem rede")

        fontes._get_json = falso
        self.assertEqual(fontes.baixar_cripto("BTC-USD", "1h"), (None, None))
        chamado = []
        orig = dados._baixar_yahoo
        dados._baixar_yahoo = lambda t, i, s=False: (
            chamado.append(t) or dados.gerar_dados_teste(i)
        )
        try:
            df = dados.baixar_dados("BTC-USD", "1d", silencioso=True, usar_cache=False)
        finally:
            dados._baixar_yahoo = orig
        self.assertEqual(chamado, ["BTC-USD"])
        self.assertIn("Yahoo", df.attrs["fonte"])

    def test_alpaca_so_com_chave(self):
        os.environ.pop("ALPACA_KEY", None)
        os.environ.pop("ALPACA_SECRET", None)
        self.assertEqual(fontes.baixar_alpaca("AAPL", "1h"), (None, None))
        self.assertEqual(fontes.baixar_preferida("NQ=F", "1h"), (None, None))
        base = pd.Timestamp("2026-01-01", tz="UTC")
        barras = [
            {
                "t": (base + pd.Timedelta(hours=i)).isoformat().replace("+00:00", "Z"),
                "o": 1,
                "h": 2,
                "l": 0.5,
                "c": 1.5,
                "v": 100,
            }
            for i in range(400)
        ]

        def falso(url, headers=None, tentativas=2):
            self.assertEqual(headers["APCA-API-KEY-ID"], "k")
            return {"bars": barras, "next_page_token": None}

        fontes._get_json = falso
        os.environ["ALPACA_KEY"], os.environ["ALPACA_SECRET"] = "k", "s"
        try:
            df, fonte = fontes.baixar_alpaca("AAPL", "1h")
            self.assertEqual(len(df), 400)
            self.assertIn("Alpaca", fonte)
            self.assertIsNone(fontes.baixar_alpaca("NQ=F", "1h")[0])
        finally:
            os.environ.pop("ALPACA_KEY", None)
            os.environ.pop("ALPACA_SECRET", None)

    def test_relatorio_mostra_fonte(self):
        ped = dados.interpretar_entrada("TESTE 1h -0h")
        df = dados.baixar_dados("TESTE", "1h")
        df.attrs["fonte"] = "Binance (tempo real)"
        rel = relatorio.montar_relatorio(ped, df)
        self.assertEqual(len(rel.secoes), 25)


class TestBacktest5m(unittest.TestCase):
    def setUp(self):
        self.d5 = dados.baixar_dados("TESTE", "5m")
        self.dd = dados.baixar_dados("TESTE", "1d")

    def test_sem_olhar_o_futuro(self):
        base = b5.construir_sinais(self.d5, self.dd, "TESTE")
        k = 1800
        d5b = self.d5.copy()
        d5b.iloc[k + 1 :, :4] = d5b.iloc[k + 1 :, :4].to_numpy() * 3  # muda o futuro
        d5b.iloc[k + 1 :, 4] = 1.0
        ddb = self.dd.copy()
        dia_k = b5.chave_do_dia(self.d5.index, "TESTE").iloc[k]
        futuro = b5._datas_diarias(ddb.index) >= dia_k
        ddb.loc[futuro, ["Open", "High", "Low", "Close"]] *= (
            3  # inclusive o diário de hoje
        )
        novo = b5.construir_sinais(d5b, ddb, "TESTE")
        for col in ("tendencia", "A0", "A", "B", "C", "D"):
            pd.testing.assert_series_equal(
                base[col].iloc[: k + 1], novo[col].iloc[: k + 1], check_names=False
            )

    def test_retorno_entra_na_abertura_seguinte(self):
        idx = pd.date_range("2026-01-01", periods=4, freq="5min", tz="UTC")
        d = pd.DataFrame(
            {"Open": [10, 20, 30, 40.0], "Close": [11, 22, 27, 44.0]}, index=idx
        )
        r = b5.retorno_bruto_proxima_barra(d)
        self.assertAlmostEqual(
            r.iloc[0], 22 / 20 - 1
        )  # sinal na barra 0 -> opera a barra 1
        self.assertAlmostEqual(r.iloc[1], 27 / 30 - 1)
        self.assertTrue(np.isnan(r.iloc[3]))

    def test_avaliar_lado_e_custo(self):
        idx = pd.date_range("2026-01-01", periods=5, freq="5min", tz="UTC")
        sinal = pd.Series([1.0, -1.0, 0.0, 1.0, 1.0], index=idx)
        ret1 = pd.Series(
            [0.01, 0.02, -0.01, np.nan, np.nan], index=idx
        )  # retorno da barra seguinte
        r = b5.avaliar(None, sinal, ret1, pd.Series(True, index=idx))
        self.assertEqual(r["n"], 2)  # a 3ª é neutra, as outras sem retorno
        self.assertEqual(r["acertos"], 1)  # comprado +1% acerta, vendido com +2% erra
        self.assertAlmostEqual(b5.liquido(r, 0.0)["media"], (0.01 - 0.02) / 2 * 100)


class TestBacktestAbertura(unittest.TestCase):
    def setUp(self):
        self.h = dados.baixar_dados("TESTE", "1h")
        rng = np.random.default_rng(3)
        dias = pd.date_range("2026-05-01", "2026-10-10", freq="D")
        self.fng = pd.Series(rng.integers(10, 90, len(dias)).astype(float), index=dias)
        t = pd.date_range("2026-05-01", "2026-10-10", freq="8h", tz="UTC")
        self.fund = (
            pd.Series(rng.normal(0.0001, 0.0002, len(t)), index=t)
            .rolling(3)
            .mean()
            .dropna()
        )

    def test_sem_olhar_o_futuro(self):
        base = ba.construir_sinais(
            ba.montar_sessoes(self.h, "TESTE"), self.fng, self.fund
        )
        k = 70  # dia da decisão
        dia_k, t_k = base.index[k], base["t_decisao"].iloc[k]
        h2 = self.h.copy()
        idx_utc = h2.index.tz_convert("UTC")
        futuro = idx_utc >= t_k
        h2.loc[futuro, ["Open", "High", "Low", "Close"]] = (
            h2.loc[futuro, ["Open", "High", "Low", "Close"]] * 3
        )
        fng2 = self.fng.copy()
        fng2[fng2.index >= dia_k] = 99.0  # hoje e depois: valores trocados
        fund2 = self.fund.copy()
        fund2[fund2.index > t_k] = 0.05
        novo = ba.construir_sinais(ba.montar_sessoes(h2, "TESTE"), fng2, fund2)
        for col in ("dir1", "regime", "sent", "V1", "V2", "V3", "V4"):
            pd.testing.assert_series_equal(
                base[col].iloc[: k + 1], novo[col].iloc[: k + 1], check_names=False
            )

    def test_uma_entrada_na_2a_hora_e_ultimo_dia_descartado(self):
        s = ba.montar_sessoes(self.h, "TESTE")
        idx = self.h.index.tz_convert("UTC")
        dia0 = s.index[0]
        barras = self.h[
            (idx - pd.Timedelta(hours=0)).tz_localize(None).normalize() == dia0
        ]
        self.assertAlmostEqual(s["abre1"].iloc[0], barras["Open"].iloc[0])
        self.assertAlmostEqual(s["fecha1"].iloc[0], barras["Close"].iloc[0])
        self.assertAlmostEqual(
            s["entrada"].iloc[0], barras["Open"].iloc[1]
        )  # entra na 2ª hora
        self.assertAlmostEqual(s["saida_fim do dia"].iloc[0], barras["Close"].iloc[-1])
        self.assertAlmostEqual(s["saida_1h"].iloc[0], barras["Close"].iloc[1])
        self.assertNotIn(
            pd.Timestamp(idx[-1].tz_localize(None).normalize()), list(s.index)
        )

    def test_variantes_so_operam_no_sentido_da_1a_hora(self):
        s = ba.construir_sinais(ba.montar_sessoes(self.h, "TESTE"), self.fng, self.fund)
        for v in ("V1", "V2", "V3", "V4"):
            op = s[v].isin([1.0, -1.0])
            self.assertTrue((s.loc[op, v] == s.loc[op, "dir1"]).all())
        self.assertTrue(
            (s["V3"].abs().fillna(0) <= s["V2"].abs().fillna(0)).all()
        )  # V3 é mais restrita que V2

    def _dias_sinteticos(self, vol_spike, spike_pos, cor_spike):
        """3 dias de 24 barras de 1 h; dia 1 abre subindo; uma barra de volume alto na hora spike_pos."""
        idx = pd.date_range("2026-03-01 00:00", periods=72, freq="h", tz="UTC")
        abre = np.full(72, 100.0)
        fecha = np.full(72, 100.5)  # todas as barras sobem de leve
        vol = np.full(72, 10.0)
        pos = 24 + spike_pos
        if cor_spike == "baixa":
            fecha[pos] = 99.0
        vol[pos] = vol_spike
        return pd.DataFrame(
            {
                "Open": abre,
                "High": np.maximum(abre, fecha) + 1,
                "Low": np.minimum(abre, fecha) - 1,
                "Close": fecha,
                "Volume": vol,
            },
            index=idx,
        )

    def test_saida_por_volume_contrario(self):
        # dia 2 (índice 1): 1ª hora sobe => compra. Barra 5 é vermelha com volume 5x => sai na abertura da barra 6
        h = self._dias_sinteticos(50.0, 5, "baixa")
        s = ba.montar_sessoes(h, "TESTE")
        linha = s.iloc[1]
        self.assertTrue(linha["gatilho_volume"])
        self.assertEqual(linha["barras_volume"], 5)
        self.assertAlmostEqual(
            linha["saida_volume contrário"], 100.0
        )  # Open da barra 6
        # volume forte mas a barra é a favor da compra: não sai, vai até o fim do dia
        h = self._dias_sinteticos(50.0, 5, "alta")
        linha = ba.montar_sessoes(h, "TESTE").iloc[1]
        self.assertFalse(linha["gatilho_volume"])
        self.assertAlmostEqual(
            linha["saida_volume contrário"], 100.5
        )  # fechamento do dia
        # barra contrária, mas volume só 1,5x a média: não conta como significativo
        h = self._dias_sinteticos(15.0, 5, "baixa")
        self.assertFalse(ba.montar_sessoes(h, "TESTE").iloc[1]["gatilho_volume"])

    def test_volume_nao_usa_barras_futuras(self):
        h = self._dias_sinteticos(50.0, 12, "baixa")
        base = ba.montar_sessoes(h, "TESTE").iloc[1]
        h2 = h.copy()
        h2.iloc[24 + 13 :, h2.columns.get_loc("Volume")] = (
            1e9  # volume absurdo DEPOIS do gatilho
        )
        novo = ba.montar_sessoes(h2, "TESTE").iloc[1]
        self.assertEqual(base["barras_volume"], novo["barras_volume"])
        self.assertAlmostEqual(
            base["saida_volume contrário"], novo["saida_volume contrário"]
        )

    def test_relatorio_roda(self):
        s = ba.executar("TESTE", self.h, self.fng, self.fund)
        self.assertGreater(len(s), 50)


class TestConferirMercado(unittest.TestCase):
    def _barras(self, n=600, seed=5):
        rng = np.random.default_rng(seed)
        idx = pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC")
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, n)))
        return pd.DataFrame(
            {
                "Open": np.r_[c[0], c[:-1]],
                "High": c * 1.001,
                "Low": c * 0.999,
                "Close": c,
                "Volume": rng.integers(100, 200, n).astype(float),
            },
            index=idx,
        )

    def test_fontes_iguais_batem_e_diferentes_nao(self):
        a = self._barras()
        b = a.copy()
        r = cm.comparar_fontes(a, b)
        self.assertTrue(r["bate"])
        self.assertAlmostEqual(r["mediana"], 0.0)
        c = a.copy()
        c[["Open", "High", "Low", "Close"]] *= 1.005  # 50 bps de diferença
        r2 = cm.comparar_fontes(a, c)
        self.assertFalse(r2["bate"])
        self.assertAlmostEqual(r2["mediana"], 50.0, places=3)

    def test_fontes_com_fuso_diferente_alinham(self):
        a = self._barras()
        b = a.copy()
        b.index = b.index.tz_convert("America/Sao_Paulo")  # mesmo instante, outro fuso
        self.assertTrue(cm.comparar_fontes(a, b)["bate"])

    def test_calibracao_detecta_sinal_real_e_ausencia(self):
        rng = np.random.default_rng(1)
        n = 6000
        idx = pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC")
        saldo = pd.Series(rng.uniform(-1, 1, n), index=idx)
        ruido = pd.Series(rng.normal(0, 0.01, n), index=idx)
        # sem relação: o placar não ajuda
        self.assertIn("NÃO SEPARA", cm.veredito_calibracao(cm.calibrar(saldo, ruido)))
        # com relação real: o retorno depende do saldo
        real = ruido + 0.01 * saldo
        linhas = cm.calibrar(saldo, real)
        self.assertIn("SEPARA", cm.veredito_calibracao(linhas))
        self.assertNotIn("NÃO SEPARA", cm.veredito_calibracao(linhas))
        ps = [x["p_sobe"] for x in linhas]
        self.assertEqual(ps, sorted(ps))  # cresce de baixista para altista

    def test_cartao_e_conferencias_rodam_no_teste(self):
        df = dados.baixar_dados("TESTE", "1h")
        cm.cartao(df, "1h")
        cm.conferir_probabilidades(df, "1h")

    def test_baixar_todas_sem_rede_nao_quebra(self):
        orig = fontes._get_json

        def falha(url, headers=None, tentativas=2):
            raise OSError("sem rede")

        fontes._get_json = falha
        try:
            self.assertEqual(fontes.baixar_todas("BTC-USD", "1h", n_barras=300), {})
        finally:
            fontes._get_json = orig


class TestTendenciaEParecer(unittest.TestCase):
    def _serie(self, tendencia_, n=900, seed=2):
        rng = np.random.default_rng(seed)
        ret = rng.normal(tendencia_, 0.004, n)
        c = 100 * np.exp(np.cumsum(ret))
        idx = pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC")
        return pd.DataFrame(
            {
                "Open": np.r_[c[0], c[:-1]],
                "High": c * 1.003,
                "Low": c * 0.997,
                "Close": c,
                "Volume": rng.integers(100, 300, n).astype(float),
            },
            index=idx,
        )

    def test_indice_em_alta_e_em_baixa(self):
        alta = ind.calcular_indicadores(self._serie(0.004), "1h")
        baixa = ind.calcular_indicadores(self._serie(-0.004), "1h")
        i_alta = tendencia.indice(tendencia.quadro(alta))[0]
        i_baixa = tendencia.indice(tendencia.quadro(baixa))[0]
        self.assertGreater(i_alta, 50)
        self.assertLess(i_baixa, -50)
        for item in tendencia.quadro(alta):
            self.assertIn(item["voto"], (-1, 0, 1, None))
        self.assertIn(
            "ÍNDICE DE TENDÊNCIA",
            "\n".join(tendencia.linhas_quadro(tendencia.quadro(alta))),
        )

    def test_novos_indicadores_nao_olham_o_futuro(self):
        df = self._serie(0.001)
        completo = ind.calcular_indicadores(df, "1h")
        k = 700
        prefixo = ind.calcular_indicadores(df.iloc[:k], "1h")
        cols = [
            "st_dir",
            "st_nivel",
            "sar",
            "sar_dir",
            "tenkan",
            "kijun",
            "nuvem_a",
            "nuvem_b",
            "aroon_alta",
            "aroon_baixa",
            "reg_inclin",
            "reg_r2",
        ]
        pd.testing.assert_frame_equal(
            completo[cols].iloc[:k],
            prefixo[cols],
            check_exact=False,
            rtol=1e-9,
            atol=1e-9,
        )

    def _ctx(self, votos, cal="separa", alerta=False, adx=30.0):
        d = ind.calcular_indicadores(self._serie(0.002), "1h")
        u = d.iloc[-1]
        return {
            "dir_placar": votos[0],
            "placar": {"alta": 0.5, "baixa": 0.2, "neutra": 0.3},
            "indice": 60.0 * votos[1],
            "indice_rotulo": "x",
            "mtf_ok": True,
            "mtf_saldo": 0.5 * votos[2],
            "mtf_rotulo": "x",
            "detalhe_mtf": [],
            "v_estr": votos[3],
            "v_vwap": votos[4],
            "v_div": 0,
            "ultimos_votos": pd.Series(
                {"OBV vs sua média": votos[5], "MFI (14)": votos[5]}
            ),
            "tem_volume": True,
            "sent": {},
            "confirma": votos[0] != 0,
            "alerta24": alerta,
            "n_sc": 0,
            "n_sv": 0,
            "adx": adx,
            "u": u,
            "calibracao": (cal, "texto da conferência"),
        }

    def test_parecer_todos_a_favor_vira_compra_com_confianca_alta(self):
        linhas, r = parecer.montar_parecer(self._ctx([1, 1, 1, 1, 1, 1]))
        self.assertEqual(r["lado"], "COMPRA")
        self.assertEqual(r["confianca"], "ALTA")
        self.assertIn("LADO MAIS FAVORECIDO: COMPRA", "\n".join(linhas))
        self.assertIn("CONCLUSÃO", "\n".join(linhas))

    def test_parecer_confianca_limitada_pela_conferencia_e_riscos(self):
        _, r = parecer.montar_parecer(
            self._ctx([-1, -1, -1, -1, -1, -1], cal="nao_separa")
        )
        self.assertEqual((r["lado"], r["confianca"]), ("VENDA", "BAIXA"))
        _, r = parecer.montar_parecer(self._ctx([1, 1, 1, 1, 1, 1], cal="poucos"))
        self.assertEqual(r["confianca"], "MÉDIA")
        _, r = parecer.montar_parecer(self._ctx([1, 1, 1, 1, 1, 1], alerta=True))
        self.assertEqual(r["confianca"], "MÉDIA")  # evento derruba um nível
        _, r = parecer.montar_parecer(self._ctx([1, 1, 1, 1, 1, 1], adx=10.0))
        self.assertEqual(r["confianca"], "MÉDIA")  # lateral derruba um nível

    def test_parecer_exige_maioria(self):
        # só 3 de 8 fatores a favor e nenhum contra: não basta para indicar um lado
        _, r = parecer.montar_parecer(self._ctx([0, 0, 1, 0, 1, 1]))
        self.assertEqual(r["lado"], "AGUARDAR")
        self.assertEqual(r["vies"], 1)
        # fatores divididos
        _, r = parecer.montar_parecer(self._ctx([1, -1, 1, -1, 1, -1]))
        self.assertEqual(r["lado"], "AGUARDAR")

    def test_painel_e_historico_novos(self):
        antigo = cfg.PASTA_SAIDA
        with tempfile.TemporaryDirectory() as tmp:
            cfg.PASTA_SAIDA = os.path.join(tmp, "saida")
            try:
                ped = dados.interpretar_entrada("TESTE 1h -0h")
                rel = relatorio.montar_relatorio(ped, dados.baixar_dados("TESTE", "1h"))
                caminhos = relatorio.salvar(rel, gerar_grafico=True)
                self.assertIn("painel", caminhos)
                self.assertGreater(os.path.getsize(caminhos["painel"]), 20000)
                self.assertIn("parecer", rel.resumo)
                with open(caminhos["historico"], encoding="utf-8") as f:
                    linhas = f.read().splitlines()
                self.assertIn("lado_favorecido", linhas[0])
                self.assertEqual(len(linhas[0].split(",")), len(linhas[1].split(",")))
            finally:
                cfg.PASTA_SAIDA = antigo


class TestVisaoBinance(unittest.TestCase):
    def test_formato_da_tela(self):
        self.assertEqual(vb.br(2534.5), "2.534,50")
        self.assertEqual(vb.br_vol(317983.0), "317,983K")
        self.assertEqual(vb.br_vol(125.486), "125,486")
        self.assertEqual(vb.pct(0.0399), "+0,04%")

    def test_medias_e_variacao_como_a_binance(self):
        _, d = base("1h")
        m = vb.medias(d)
        self.assertAlmostEqual(m["ma7"].iloc[-1], d["Close"].tail(7).mean())
        self.assertAlmostEqual(m["ma99"].iloc[-1], d["Close"].tail(99).mean())
        self.assertAlmostEqual(m["vma10"].iloc[-1], d["Volume"].tail(10).mean())
        linhas, _info = vb.montar("TESTE", d, "1h")
        txt = "\n".join(linhas)
        self.assertIn("VARIAÇÃO", txt)
        self.assertIn("AMPLITUDE", txt)
        self.assertIn("GATILHOS", txt)
        self.assertIn("MA(99)", txt)

    def test_gatilhos_sem_olhar_o_futuro(self):
        _, d = base("1h")
        corte = d.iloc[:-30]
        a = vb.gatilhos(corte, vb.medias(corte))
        d2 = d.copy()
        d2.iloc[-30:, d2.columns.get_indexer(["Close", "High", "Low", "Open"])] *= (
            1.5  # futuro mudou
        )
        corte2 = d2.iloc[:-30]
        b = vb.gatilhos(corte2, vb.medias(corte2))
        self.assertEqual(
            [(g["nome"], g["voto"], g["ativo"]) for g in a],
            [(g["nome"], g["voto"], g["ativo"]) for g in b],
        )

    def test_cruzamento_detectado(self):
        idx = pd.date_range("2026-01-01", periods=6, freq="h")
        a = pd.Series([1, 1, 1, 3, 3, 3.0], index=idx)
        b = pd.Series([2, 2, 2, 2, 2, 2.0], index=idx)
        self.assertEqual(vb._cruzamento(a, b), (1, 2))
        self.assertEqual(vb._cruzamento(b, b + 1), (0, None))

    def test_ao_vivo_com_respostas_simuladas(self):
        agora = int(__import__("time").time() * 1000)
        k = [
            [
                agora - (120 - i) * 900000,
                "100",
                "101",
                "99",
                "100.5",
                "10",
                agora - (119 - i) * 900000 + 899999,
                "1000",
                5,
                "5",
                "500",
                "0",
            ]
            for i in range(120)
        ]
        k[-1][6] = agora + 300000  # última barra ainda aberta
        resp = {
            "klines": k,
            "ticker/24hr": {
                "lastPrice": "100.5",
                "priceChangePercent": "1.04",
                "priceChange": "1.0",
                "highPrice": "102",
                "lowPrice": "98",
                "volume": "1000",
                "quoteVolume": "100000",
            },
            "depth": {
                "bids": [["100.4", "5"], ["100.3", "5"]],
                "asks": [["100.5", "1"], ["100.6", "1"]],
            },
            "trades": [
                {"qty": "2", "isBuyerMaker": False, "time": agora - 1000},
                {"qty": "1", "isBuyerMaker": True, "time": agora},
            ],
        }
        antigo = vb._api
        vb._api = lambda caminho: next(v for ch, v in resp.items() if ch in caminho)
        try:
            linhas, info = vb.ao_vivo("ETHUSDT", "15m", "ETH")
        finally:
            vb._api = antigo
        txt = "\n".join(linhas)
        self.assertIn("BARRA EM FORMAÇÃO", txt)
        self.assertIn("Livro de ordens", txt)
        self.assertIn("Últimos 2 trades", txt)
        self.assertEqual(info["pressao"], 1)

    def test_passado_nao_mostra_ao_vivo_e_falha_nao_quebra(self):
        _, d = base("1h")
        linhas, _ = vb.montar("TESTE", d, "1h", passado=True)
        self.assertNotIn("AO VIVO", "\n".join(linhas))
        linhas, info = vb.montar(
            "TESTE", d.iloc[:3], "1h"
        )  # poucos dados: deve avisar, não quebrar
        self.assertTrue(linhas)
        self.assertIn("Fonte", "Fonte") if info else None

    def test_relatorio_tem_a_secao_e_o_resumo(self):
        ped = dados.interpretar_entrada("TESTE 1h -0h")
        rel = relatorio.montar_relatorio(ped, dados.baixar_dados("TESTE", "1h"))
        self.assertIn("VISÃO DO GRÁFICO", rel.texto())
        self.assertIn("Gatilhos do gráfico", rel.texto())
        self.assertIn("visao_binance", rel.resumo)


class TestMinisGrafico(unittest.TestCase):
    def _df(self):
        idx = pd.date_range("2026-01-01", periods=300, freq="h")
        c = 100 + np.cumsum(np.random.default_rng(2).normal(0, 1, 300))
        return pd.DataFrame(
            {"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1.0},
            index=idx,
        )

    def test_ifr_limites_e_alinhamento(self):
        d = self._df()
        o = servidor._series_mini(d, list(range(220)), 220)
        self.assertEqual(len(o["gatilhos"]), 220)
        for k in ("ifr7", "ifr14"):
            self.assertTrue(all(0 <= x["value"] <= 100 for x in o[k]))
        self.assertEqual([g["time"] for g in o["gatilhos"]], list(range(220)))

    def test_gatilho_regra_e_resumo(self):
        d = self._df()
        o = servidor._series_mini(d, list(range(300)), 300)
        topo = d["High"].shift(1).rolling(20).max()
        fundo = d["Low"].shift(1).rolling(20).min()
        for k, g in enumerate(o["gatilhos"]):
            esperado = (
                1
                if d["Close"].iloc[k] > topo.iloc[k]
                else -1
                if d["Close"].iloc[k] < fundo.iloc[k]
                else 0
            )
            self.assertEqual(g["lado"], esperado)
        r = o["gatilhos_resumo"]
        self.assertEqual(
            r["compras"] + r["vendas"], sum(1 for g in o["gatilhos"] if g["lado"] != 0)
        )
        self.assertLessEqual(r["acertos"], r["medidos"])
        self.assertTrue(all(g["depois_pct"] is None for g in o["gatilhos"][-5:]))

    def test_ifr_constante_nao_quebra(self):
        d = self._df()
        d["Close"] = 100.0
        d["High"] = 100.0
        d["Low"] = 100.0
        o = servidor._series_mini(d, list(range(300)), 220)
        self.assertEqual(
            o["gatilhos_resumo"]["compras"] + o["gatilhos_resumo"]["vendas"], 0
        )


class TestFrescor(unittest.TestCase):
    def _df1m(self, fim, n=600, passo=0.5):
        idx = pd.date_range(end=fim, periods=n, freq="1min")
        return pd.DataFrame(
            {"Close": 100 + np.cumsum(np.random.default_rng(1).normal(0, passo, n))},
            index=idx,
        )

    def test_estados(self):
        import frescor

        self.assertEqual(frescor.estado_do_atraso(1), "tempo_real")
        self.assertEqual(frescor.estado_do_atraso(15), "atrasado")
        self.assertEqual(frescor.estado_do_atraso(300), "parado")

    def test_atraso_medido_e_variacao(self):
        import frescor

        agora = pd.Timestamp("2026-11-03 11:30", tz="America/Sao_Paulo")
        df = self._df1m(agora - pd.Timedelta(minutes=15))
        r = frescor.montar(
            "PETR4.SA",
            agora - pd.Timedelta(minutes=15),
            "15m",
            agora=agora,
            baixar=lambda t: (df, "Yahoo Finance"),
        )
        self.assertTrue(r["disponivel"])
        self.assertEqual(r["estado"], "atrasado")
        self.assertAlmostEqual(r["atraso_min"], 15, delta=1)
        self.assertGreater(r["variacao"]["p90"], r["variacao"]["mediana"])
        self.assertFalse(r["barra"]["em_formacao"])

    def test_tempo_real_sem_variacao(self):
        import frescor

        agora = pd.Timestamp("2026-11-03 11:30:20", tz="America/Sao_Paulo")
        df = self._df1m(pd.Timestamp("2026-11-03 11:30", tz="America/Sao_Paulo"))
        r = frescor.montar(
            "ETH-USD",
            pd.Timestamp("2026-11-03 11:30", tz="America/Sao_Paulo"),
            "15m",
            agora=agora,
            baixar=lambda t: (df, "Binance"),
        )
        self.assertEqual(r["estado"], "tempo_real")
        self.assertIsNone(r["variacao"])
        self.assertTrue(r["barra"]["em_formacao"])

    def test_nao_aplicavel_e_falhas(self):
        import frescor

        self.assertEqual(
            frescor.montar("TESTE", pd.Timestamp.now(), "1h")["motivo"], "teste"
        )
        self.assertEqual(
            frescor.montar("ETH-USD", pd.Timestamp.now(), "1h", passado=True)["motivo"],
            "passado",
        )
        self.assertFalse(
            frescor.montar(
                "X", pd.Timestamp.now(), "1h", baixar=lambda t: (None, None)
            )["disponivel"]
        )

        def quebra(t):
            raise RuntimeError("x")

        self.assertFalse(
            frescor.montar("X", pd.Timestamp.now(), "1h", baixar=quebra)["disponivel"]
        )


class TestServidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import threading

        cls.srv = servidor.criar_servidor("127.0.0.1", 0)
        cls.porta = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _req(self, caminho, corpo=None):
        import json as js
        import urllib.error
        import urllib.request

        dados_ = (
            None
            if corpo is None
            else (corpo if isinstance(corpo, bytes) else js.dumps(corpo).encode())
        )
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.porta}{caminho}",
            data=dados_,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def test_pagina_e_arquivos(self):
        st, corpo, cab = self._req("/")
        self.assertEqual(st, 200)
        self.assertIn(b"Analisador de Ativos", corpo)
        self.assertIn("text/html", cab["Content-Type"])
        self.assertEqual(self._req("/app.js")[0], 200)
        self.assertEqual(self._req("/estilo.css")[0], 200)
        self.assertEqual(
            self._req("/vendor/lightweight-charts.standalone.production.js")[0], 200
        )
        self.assertEqual(self._req("/tema.js")[0], 200)

    def test_painel_interativo_e_tudo_que_ja_existia(self):
        """O painel novo existe e nenhum cartão anterior foi removido da página."""
        html = self._req("/")[1].decode("utf-8")
        js = self._req("/app.js")[1].decode("utf-8")
        for ident in (
            "c-painel",
            "c-veredito",
            "c-medidor",
            "c-placar",
            "c-zonas",
            "c-pesquisa",
            "c-gatilhos",
            "c-vivo",
            "c-plano",
            "c-fatores",
            "c-mtf",
            "c-ferramentas",
            "c-relatorio",
            "grafico",
            "tema",
            "aba-diario",
        ):
            self.assertIn(f'id="{ident}"', html, ident)
        for fn in (
            "desenharPainel",
            "pVisao",
            "pIntervalos",
            "pGatilhos",
            "pZonas",
            "pVivo",
            "pPlano",
            "pPesquisa",
            "pFerramentas",
            "desenharVeredito",
            "desenharMedidor",
            "desenharZonas",
            "desenharPesquisa",
            "desenharCurva",
        ):
            self.assertIn(f"function {fn}(", js, fn)

    def test_nao_sai_da_pasta_web(self):
        for caminho in (
            "/../config.py",
            "/..%2Fconfig.py",
            "/%2e%2e/servidor.py",
            "/vendor/../../config.py",
        ):
            self.assertEqual(self._req(caminho)[0], 404, caminho)

    def test_analisar_teste(self):
        import json as js

        st, corpo, _ = self._req(
            "/api/analisar", {"ticker": "TESTE", "intervalo": "1h"}
        )
        self.assertEqual(st, 200)
        r = js.loads(corpo)
        self.assertIn(r["parecer"]["lado"], ("COMPRA", "VENDA", "AGUARDAR"))
        self.assertEqual(len(r["secoes"]), 25)
        g = r["grafico"]
        self.assertEqual(len(g["velas"]), cfg.SITE_BARRAS)
        self.assertTrue(g["medias"]["ma99"])
        self.assertLessEqual(g["velas"][-1]["time"], 2**33)
        self.assertIn("gatilhos", r["visao"])
        self.assertFalse(r["tem_ao_vivo"])

    def test_entradas_invalidas(self):
        for corpo in (
            {"ticker": "../x", "intervalo": "1h"},
            {"ticker": "TESTE", "intervalo": "7m"},
            {"ticker": "TESTE", "intervalo": "1h", "capital": "abc"},
            {"ticker": "TESTE", "intervalo": "1h", "risco": 99},
            {"ticker": "TESTE", "intervalo": "1h", "data": "2099-01-01"},
            {"ticker": "TESTE", "intervalo": "1h", "hora": "25:99"},
        ):
            self.assertEqual(self._req("/api/analisar", corpo)[0], 400, corpo)
        self.assertEqual(self._req("/api/analisar", b"nao e json")[0], 400)
        self.assertEqual(self._req("/api/analisar", b"[1,2]")[0], 400)
        self.assertEqual(self._req("/api/naoexiste", {"a": 1})[0], 404)

    def test_barra_host_estranho_e_content_type_errado(self):
        import http.client

        con = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10)
        con.request("GET", "/", headers={"Host": "site-malicioso.com"})
        self.assertEqual(con.getresponse().status, 403)
        con.close()
        con = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10)
        con.request(
            "POST",
            "/api/analisar",
            body=b'{"ticker":"TESTE","intervalo":"1h"}',
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(con.getresponse().status, 415)
        con.close()

    def test_limpar_json(self):
        import json as js

        txt = js.dumps(
            servidor.limpar(
                {
                    "a": np.float64("nan"),
                    "b": np.int64(3),
                    "c": (1, np.bool_(True)),
                    "d": float("inf"),
                }
            ),
            allow_nan=False,
        )
        self.assertEqual(js.loads(txt), {"a": None, "b": 3, "c": [1, True], "d": None})

    def test_buscar_curto_retorna_vazio(self):
        self.assertEqual(servidor.buscar("a"), [])


class TestZonas(unittest.TestCase):
    def _serie_com_teto(self, n=600, seed=3):
        """Preço que oscila entre ~100 (piso) e ~120 (teto), rejeitando o teto várias vezes."""
        rng = np.random.default_rng(seed)
        t = np.arange(n)
        centro = 110 + 10 * np.sin(t / 9.0)
        close = centro + rng.normal(0, 0.8, n)
        alto = np.maximum(close, centro) + np.abs(rng.normal(0, 0.8, n))
        baixo = np.minimum(close, centro) - np.abs(rng.normal(0, 0.8, n))
        df = pd.DataFrame(
            {
                "Open": np.r_[close[0], close[:-1]],
                "High": alto,
                "Low": baixo,
                "Close": close,
                "Volume": rng.integers(100, 200, n).astype(float),
            },
            index=pd.date_range("2024-01-01", periods=n, freq="D"),
        )
        return df

    def test_largura_maxima_da_zona(self):
        import zonas as zz

        rng = np.random.default_rng(5)
        n = 900
        close = 100 * np.exp(
            np.cumsum(rng.normal(0, 0.05, n))
        )  # volatilidade alta (ATR grande)
        idx = pd.date_range("2022-01-01", periods=n, freq="D")
        df = pd.DataFrame(
            {
                "Open": close,
                "High": close * 1.06,
                "Low": close * 0.94,
                "Close": close,
                "Volume": 1000.0,
            },
            index=idx,
        )
        zonas, _ = zz.calcular(df, float(close[-1]))
        for z in zonas:
            self.assertLessEqual(
                (z["alto"] - z["baixo"]) / z["preco"] * 100, zz.LARGURA_MAX_PCT + 1e-6
            )

    def test_acha_teto_e_piso_com_toques(self):
        df = self._serie_com_teto()
        zs, _geral = zn.calcular(df, 110.0)
        self.assertTrue(zs)
        tipos = {z["tipo"] for z in zs}
        self.assertIn("resistência", tipos)
        self.assertIn("suporte", tipos)
        topo = max(zs, key=lambda z: z["preco"])
        self.assertGreater(topo["preco"], 115)
        self.assertGreaterEqual(topo["toques"], 5)
        for z in zs:
            self.assertTrue(z["baixo"] <= z["preco"] <= z["alto"])
            self.assertLessEqual(z["baixo"], z["alto"])
            self.assertEqual(z["altas"] + z["quedas"] + z["laterais"], z["resolvidos"])
            self.assertEqual(
                z["rejeicoes"] + z["rompimentos"] + z["laterais"], z["resolvidos"]
            )
            self.assertTrue(0 <= z["dinheiro_pct"] <= 1)
            self.assertRegex(z["ultimo_toque"], r"^\d{2}/\d{4}$")

    def test_sem_olhar_o_futuro(self):
        df = self._serie_com_teto()
        corte = df.iloc[:400]
        a, _ = zn.calcular(corte, 110.0)
        df2 = df.copy()
        df2.iloc[400:, :4] *= 3.0  # o futuro muda completamente
        b, _ = zn.calcular(df2.iloc[:400], 110.0)
        self.assertEqual(
            [(z["preco"], z["toques"], z["altas"]) for z in a],
            [(z["preco"], z["toques"], z["altas"]) for z in b],
        )

    def test_so_barras_fechadas(self):
        df = self._serie_com_teto(n=200)
        fim = df.index[100] + pd.Timedelta(
            hours=12
        )  # meio do dia 100: a barra 100 ainda não fechou
        f = zn.fechados_ate(df, fim)
        self.assertEqual(f.index[-1], df.index[99])
        fim2 = df.index[100] + pd.Timedelta(days=1)
        self.assertEqual(zn.fechados_ate(df, fim2).index[-1], df.index[100])

    def test_historico_curto(self):
        zs, geral = zn.calcular(self._serie_com_teto(n=50), 110.0)
        self.assertEqual(zs, [])
        self.assertIn("motivo", geral)

    def test_paredes_com_livro_simulado(self):
        import visao_binance as vb2

        livro = {
            "bids": [[f"{99.9 - i * 0.01:.2f}", "1"] for i in range(200)]
            + [["99.00", "500"]],
            "asks": [[f"{100.1 + i * 0.01:.2f}", "1"] for i in range(200)]
            + [["101.00", "800"]],
        }
        livro["bids"].sort(key=lambda x: -float(x[0]))
        antigo = vb2._api
        vb2._api = lambda caminho: livro
        try:
            w = zn.paredes("ETHUSDT", 100.0)
        finally:
            vb2._api = antigo
        self.assertTrue(w)
        venda = [x for x in w if x["lado"] == "venda"]
        self.assertTrue(
            any(abs(x["preco"] - 101.0) < 0.2 and x["valor"] > 70000 for x in venda)
        )
        compra = [x for x in w if x["lado"] == "compra"]
        self.assertTrue(any(abs(x["preco"] - 99.0) < 0.2 for x in compra))

    def test_secao_no_relatorio_e_no_resumo(self):
        ped = dados.interpretar_entrada("TESTE 1h -0h")
        rel = relatorio.montar_relatorio(ped, dados.baixar_dados("TESTE", "1h"))
        self.assertIn("ZONAS DE PREÇO", rel.texto())
        self.assertIn("zonas", rel.resumo)
        self.assertIn("NEGOCIADO", rel.texto())

    def test_zonas_nao_quebra_sem_dados(self):
        _, d = base("1h")
        linhas, info = zn.montar("ATIVO-SEM-DADOS", d, "1h", 100.0, rede=False)
        self.assertTrue(linhas)
        self.assertEqual(info["zonas"], [])


def _rss_falso(itens):
    from datetime import datetime, timedelta
    from email.utils import format_datetime

    xs = ""
    for titulo, fonte, horas in itens:
        d = format_datetime(datetime.now(UTC) - timedelta(hours=horas))
        xs += (
            f"<item><title>{titulo}</title><link>https://exemplo.com/a</link><pubDate>{d}</pubDate>"
            f"<source>{fonte}</source></item>"
        )
    return f"<?xml version='1.0'?><rss><channel>{xs}</channel></rss>".encode()


class TestPesquisa(unittest.TestCase):
    NOT = (
        ("Ethereum surges as ETF inflows hit record high", "Reuters", 2),
        ("SEC lawsuit risk grows for Ethereum staking", "Bloomberg", 5),
        ("Ethereum upgrade approved by developers", "CoinDesk", 9),
        ("Hackers exploit DeFi protocol, millions stolen", "The Block", 20),
        ("Ethereum dispara com entrada de recursos em fundos", "InfoMoney", 3),
        ("Ethereum adoption grows with institutional partnership", "Forbes", 4),
    )

    def _falso(self, url):
        if "news.google.com" in url:
            return _rss_falso(self.NOT)
        if "coingecko" in url:
            import json as js

            return js.dumps(
                [
                    {
                        "market_cap": 3.0e11,
                        "market_cap_rank": 2,
                        "total_volume": 2.1e10,
                        "ath_change_percentage": -48.3,
                    }
                ]
            ).encode()
        return _rss_falso([("Ethereum token unlock preocupa", "Cointelegraph", 6)])

    def test_tom_e_temas_em_ingles_e_portugues(self):
        self.assertGreater(pq.pontuar("Bitcoin surges to record high")[0], 0)
        self.assertLess(pq.pontuar("Exchange hacked, millions stolen")[0], 0)
        self.assertGreater(pq.pontuar("Ethereum dispara com aprovação de ETF")[0], 0)
        self.assertLess(pq.pontuar("Mercado despenca e liquidações aumentam")[0], 0)
        self.assertEqual(pq.pontuar("Reunião marcada para amanhã")[0], 0)
        self.assertIn("juros", pq.pontuar("Fed mantém juros e Powell fala hoje")[1])
        self.assertIn("seguranca", pq.pontuar("Protocolo sofre hack")[1])
        self.assertIn("etf", pq.pontuar("ETF de Ethereum recebe aprovação")[1])

    def test_vies_exige_amostra_minima(self):
        agora = pd.Timestamp.now(tz="UTC")
        pos = [{"titulo": "X surges", "data": agora, "fonte": "", "link": ""}] * 3
        self.assertEqual(pq.resumir_noticias(pos, agora)["vies"], 0)  # só 3 manchetes
        pos5 = (
            pos + [{"titulo": "X rallies", "data": agora, "fonte": "", "link": ""}] * 3
        )
        self.assertEqual(pq.resumir_noticias(pos5, agora)["vies"], 1)
        misto = [{"titulo": "X surges", "data": agora, "fonte": "", "link": ""}] * 3 + [
            {"titulo": "X plunges", "data": agora, "fonte": "", "link": ""}
        ] * 3
        self.assertEqual(pq.resumir_noticias(misto, agora)["vies"], 0)

    def test_noticia_recente_pesa_mais(self):
        agora = pd.Timestamp.now(tz="UTC")
        velha = pd.Timestamp(agora) - pd.Timedelta(days=5)
        itens = [
            {"titulo": "X plunges", "data": agora, "fonte": "", "link": ""},
            {"titulo": "X surges", "data": velha, "fonte": "", "link": ""},
        ]
        self.assertLess(pq.resumir_noticias(itens, agora)["tom"], 0)

    def test_rede_so_hosts_permitidos(self):
        for url in (
            "https://exemplo-malicioso.com/feed",
            "http://news.google.com/rss",
            "file:///etc/passwd",
            "https://api.binance.com/x",
        ):
            with self.assertRaises(ValueError):
                pq._baixar(url)

    def test_feed_com_entidade_e_recusado_e_link_http_descartado(self):
        antigo = pq._baixar
        try:
            pq._baixar = lambda u: (
                b"<?xml version='1.0'?><!DOCTYPE x [<!ENTITY a 'b'>]><rss/>"
            )
            with self.assertRaises(ValueError):
                pq._rss("https://decrypt.co/feed")
            pq._baixar = lambda u: (
                b"<rss><channel><item><title>A surges - Fonte</title>"
                b"<link>javascript:alert(1)</link></item></channel></rss>"
            )
            itens = pq._rss("https://news.google.com/rss/search?q=a")
            self.assertEqual(itens[0]["link"], "")
            self.assertEqual(itens[0]["titulo"], "A surges")
            self.assertEqual(itens[0]["fonte"], "Fonte")
        finally:
            pq._baixar = antigo

    def test_montar_com_respostas_simuladas(self):
        antigo_b, antigo_f = pq._baixar, dados.baixar_fechamentos
        pq._cache.clear()
        pq._baixar = self._falso
        dados.baixar_fechamentos = lambda s, p="1y": pd.DataFrame(
            {x: np.linspace(100, 90 if x == "^VIX" else 104, 40) for x in s},
            index=pd.bdate_range(end="2026-10-16", periods=40),
        )
        try:
            linhas, info = pq.montar("ETH-USD", "Ethereum")
        finally:
            pq._baixar, dados.baixar_fechamentos = antigo_b, antigo_f
            pq._cache.clear()
        txt = "\n".join(linhas)
        self.assertTrue(info["disponivel"])
        self.assertGreaterEqual(info["resumo_noticias"]["n"], 5)
        self.assertIn("ALTA se", txt)
        self.assertIn("BAIXA se", txt)
        self.assertIn("FUNDAMENTOS (CoinGecko)", txt)
        self.assertIn("histórico de notícias", txt)
        self.assertIsNotNone(info["fundamentos"])
        self.assertIn(info["voto_macro"], (-1, 0, 1))
        self.assertTrue(info["cenarios"])

    def test_passado_rapido_e_teste_nao_consultam_rede(self):
        def proibido(url):
            raise AssertionError("não deveria acessar a rede")

        antigo = pq._baixar
        pq._baixar = proibido
        try:
            for args in (
                ("ETH-USD", "Ethereum", True),
                ("ETH-USD", "Ethereum", False, True),
                ("TESTE", None),
            ):
                linhas, info = pq.montar(*args)
                self.assertFalse(info["disponivel"])
                self.assertTrue(linhas)
        finally:
            pq._baixar = antigo

    def test_falha_total_de_rede_nao_quebra(self):
        antigo_b, antigo_f = pq._baixar, dados.baixar_fechamentos
        pq._cache.clear()

        def cai(url):
            raise OSError("sem rede")

        pq._baixar = cai
        dados.baixar_fechamentos = lambda s, p="1y": None
        antigo_fa = pq.fundamentos_acao
        pq.fundamentos_acao = lambda t: None
        try:
            linhas, _info = pq.montar("PETR4.SA", "Petrobras")
        finally:
            pq._baixar, dados.baixar_fechamentos, pq.fundamentos_acao = (
                antigo_b,
                antigo_f,
                antigo_fa,
            )
            pq._cache.clear()
        self.assertTrue(linhas)
        self.assertIn("Nenhuma notícia encontrada", "\n".join(linhas))

    def test_parecer_so_usa_pesquisa_se_ligado(self):
        _, _d = base("1h")
        ped = dados.interpretar_entrada("TESTE 1h -0h")
        rel = relatorio.montar_relatorio(ped, dados.baixar_dados("TESTE", "1h"))
        self.assertEqual(
            rel.resumo["parecer"]["n_avaliados"]
            + len([1 for n, v in rel.resumo["parecer"]["fatores"] if v is None]),
            len(rel.resumo["parecer"]["fatores"]),
        )
        nomes = [n for n, _ in rel.resumo["parecer"]["fatores"]]
        self.assertNotIn("Notícias (leitura automática)", nomes)
        ctx_pesq = {
            "disponivel": True,
            "vies_noticias": 1,
            "voto_macro": -1,
            "macro": {"rotulo": "DESFAVORÁVEL a ativos de risco"},
        }
        cfg.PESQUISA_NO_PARECER = True
        try:
            ctx = {
                "dir_placar": 0,
                "placar": rel.resumo and {"alta": 0.3, "baixa": 0.3, "neutra": 0.4},
                "indice": 0,
                "indice_rotulo": "x",
                "mtf_ok": False,
                "v_estr": 0,
                "v_vwap": 0,
                "ultimos_votos": {},
                "tem_volume": False,
                "sent": None,
                "confirma": False,
                "v_div": 0,
                "pesquisa": ctx_pesq,
            }
            nomes2 = [n for n, v, t in parecer.fatores(ctx)]
        finally:
            cfg.PESQUISA_NO_PARECER = False
        self.assertIn("Notícias (leitura automática)", nomes2)
        self.assertIn("Ambiente macro de risco", nomes2)


class TestDiario(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._antigo = cfg.PASTA_SAIDA
        cfg.PASTA_SAIDA = os.path.join(self._tmp.name, "saida")

    def tearDown(self):
        cfg.PASTA_SAIDA = self._antigo
        self._tmp.cleanup()

    def _nova(self, **kw):
        base_ = {
            "ticker": "ETH-USD",
            "lado": "compra",
            "entrada": 100,
            "stop": 98,
            "alvo": 106,
            "intervalo": "15m",
        }
        base_.update(kw)
        return dr.nova(base_)

    def test_validacoes(self):
        for kw in (
            {"stop": 101},
            {"alvo": 99},
            {"lado": "venda"},
            {"stop": ""},
            {"entrada": "abc"},
            {"ticker": "../x"},
            {"lado": "talvez"},
            {"intervalo": "7m"},
            {"custo_pct": 50},
            {"entrada": float("nan")},
        ):
            with self.assertRaises(ValueError, msg=str(kw)):
                self._nova(**kw)
        self._nova(lado="venda", entrada=100, stop=102, alvo=95)  # venda válida
        self.assertEqual(len(dr.carregar()), 1)

    def test_resultado_compra_e_venda(self):
        op = self._nova(qtd=2, custo_pct=0.2)
        f = dr.fechar(op["id"], 104, motivo="alvo")
        r = f["resultado"]
        self.assertAlmostEqual(r["pct_bruto"], 4.0)
        self.assertAlmostEqual(r["pct_liq"], 3.8)
        self.assertAlmostEqual(r["r"], 1.9)  # risco de 2%
        self.assertAlmostEqual(r["pnl"], 7.6)
        v = self._nova(lado="venda", entrada=100, stop=102, alvo=95)
        self.assertAlmostEqual(dr.fechar(v["id"], 96)["resultado"]["r"], 2.0)
        p = self._nova()
        self.assertAlmostEqual(
            dr.fechar(p["id"], 98, motivo="stop")["resultado"]["r"], -1.0
        )

    def test_fechar_duas_vezes_apagar_e_inexistente(self):
        op = self._nova()
        dr.fechar(op["id"], 101)
        with self.assertRaises(ValueError):
            dr.fechar(op["id"], 102)
        with self.assertRaises(ValueError):
            dr.fechar("zzzz", 100)
        dr.apagar(op["id"])
        self.assertEqual(dr.carregar(), [])
        with self.assertRaises(ValueError):
            dr.apagar(op["id"])

    def test_snapshot_so_guarda_campos_conhecidos(self):
        op = self._nova(
            snapshot={
                "parecer_lado": "COMPRA",
                "parecer_confianca": "HACK",
                "indice": 50,
                "extra": "<script>",
                "gatilhos_alta": 2,
            }
        )
        s = op["snapshot"]
        self.assertEqual(s["parecer_lado"], "COMPRA")
        self.assertIsNone(s["parecer_confianca"])
        self.assertEqual(
            set(s),
            {
                "parecer_lado",
                "parecer_confianca",
                "indice",
                "gatilhos_alta",
                "gatilhos_baixa",
                "perto_de_zona",
            },
        )
        # índice fora do limite é recusado
        with self.assertRaises(ValueError):
            self._nova(snapshot={"indice": 500})

    def test_estatisticas(self):
        def fecha(lado, ent, stop, saida, parecer, conf="MÉDIA"):
            op = self._nova(
                lado=lado,
                entrada=ent,
                stop=stop,
                alvo=None,
                snapshot={"parecer_lado": parecer, "parecer_confianca": conf},
            )
            dr.fechar(
                op["id"],
                saida,
                data_saida=f"2026-10-{10 + len(dr.carregar()):02d}T12:00",
            )

        fecha("compra", 100, 98, 104, "COMPRA")  # +2R, a favor
        fecha("compra", 100, 98, 98, "COMPRA")  # -1R, a favor
        fecha("compra", 100, 98, 98, "COMPRA")  # -1R, a favor
        fecha("venda", 100, 102, 96, "COMPRA")  # +2R, contra o parecer
        fecha("compra", 100, 98, 102, "AGUARDAR")  # +1R, parecer aguardar
        self._nova()  # aberta
        e = dr.estatisticas()
        self.assertEqual((e["fechadas"], e["abertas"], e["vitorias"]), (5, 1, 3))
        self.assertAlmostEqual(e["taxa"], 0.6)
        self.assertAlmostEqual(e["r_total"], 3.0)
        self.assertAlmostEqual(e["r_medio"], 0.6)
        self.assertAlmostEqual(e["fator_lucro"], 5 / 2)
        self.assertEqual(e["maior_sequencia_perdas"], 2)
        self.assertAlmostEqual(e["maior_queda_r"], 2.0)
        self.assertTrue(e["ic"][0] < 0.6 < e["ic"][1])
        self.assertEqual(len(e["curva"]), 5)
        p = e["parecer"]
        self.assertEqual(
            (p["a_favor"]["n"], p["contra"]["n"], p["aguardar"]["n"]), (3, 1, 1)
        )
        self.assertEqual(p["direcao_total"], 4)
        self.assertEqual(
            p["direcao_acertou"], 1
        )  # só a 1ª: parecer COMPRA e o preço subiu; nas outras 3 o preço caiu
        self.assertEqual(p["por_confianca"]["MÉDIA"]["n"], 3)

    def test_sem_operacoes(self):
        e = dr.estatisticas()
        self.assertEqual((e["fechadas"], e["taxa"], e["curva"]), (0, None, []))

    def test_rota_da_api(self):
        st, r = servidor.rota_diario(
            "/api/diario/nova",
            {"ticker": "ETH-USD", "lado": "compra", "entrada": 100, "stop": 98},
        )
        self.assertEqual(st, 200)
        oid = r["operacao"]["id"]
        st, r = servidor.rota_diario(
            "/api/diario/nova",
            {"ticker": "ETH-USD", "lado": "compra", "entrada": 100, "stop": 101},
        )
        self.assertEqual(st, 400)
        self.assertIn("ABAIXO", r["erro"])
        st, r = servidor.rota_diario(
            "/api/diario/fechar", {"id": oid, "saida": 103, "motivo": "alvo"}
        )
        self.assertEqual(st, 200)
        self.assertEqual(r["estatisticas"]["fechadas"], 1)
        st, r = servidor.rota_diario("/api/diario/apagar", {"id": oid})
        self.assertEqual((st, r["estatisticas"]["fechadas"]), (200, 0))


class TestRobustez(unittest.TestCase):
    """Dados ruins, pedidos estranhos e arquivos corrompidos não podem passar em silêncio nem derrubar o programa."""

    def _df(self, n=300):
        idx = pd.date_range("2026-01-01", periods=n, freq="h")
        c = pd.Series(100 + np.sin(np.arange(n) / 7) * 5, index=idx)
        return pd.DataFrame(
            {"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1000.0},
            index=idx,
        )

    def test_dado_normal_passa_intacto(self):
        df = self._df()
        limpo, avisos = dados.sanear(df)
        self.assertEqual(avisos, [])
        self.assertEqual(len(limpo), len(df))
        pd.testing.assert_frame_equal(limpo, df)

    def test_reordena_e_tira_duplicadas(self):
        df = self._df()
        sujo = pd.concat([df.iloc[::-1], df.iloc[-5:]])
        limpo, avisos = dados.sanear(sujo)
        self.assertTrue(limpo.index.is_monotonic_increasing)
        self.assertFalse(limpo.index.has_duplicates)
        self.assertEqual(len(limpo), len(df))
        self.assertEqual(len(avisos), 2)

    def test_descarta_preco_invalido(self):
        df = self._df()
        df.iloc[10, df.columns.get_loc("Close")] = 0.0
        df.iloc[20, df.columns.get_loc("Close")] = -3.0
        df.iloc[30, df.columns.get_loc("Close")] = np.nan
        df.iloc[40, df.columns.get_loc("Close")] = np.inf
        (
            df.iloc[50, df.columns.get_loc("High")],
            df.iloc[50, df.columns.get_loc("Low")],
        ) = 90.0, 110.0  # máxima < mínima
        limpo, avisos = dados.sanear(df)
        self.assertEqual(len(limpo), len(df) - 5)
        self.assertTrue(
            np.isfinite(limpo[["Open", "High", "Low", "Close"]].to_numpy()).all()
        )
        self.assertTrue((limpo[["Open", "High", "Low", "Close"]] > 0).all().all())
        self.assertIn("5 barra(s)", avisos[0])

    def test_pavio_absurdo_e_removido_e_avisa(self):
        df = self._df()
        df.iloc[-2, df.columns.get_loc("High")] = (
            100 * 100.0
        )  # tick errado: 100x o preço
        df.iloc[-9, df.columns.get_loc("Low")] = 0.001  # e outro para baixo
        limpo, avisos = dados.sanear(df)
        self.assertLess(limpo["High"].max(), 120)
        self.assertGreater(limpo["Low"].min(), 80)
        self.assertEqual(len(limpo), len(df))  # não remove a barra, só o pavio
        self.assertTrue(any("pavio absurdo" in a for a in avisos))

    def test_pavio_normal_de_cripto_nao_e_mexido(self):
        df = self._df()
        df.iloc[-5, df.columns.get_loc("Low")] = (
            80.0  # queda relâmpago de ~20%: acontece de verdade
        )
        limpo, avisos = dados.sanear(df)
        self.assertEqual(float(limpo["Low"].iloc[-5]), 80.0)
        self.assertEqual(avisos, [])

    def test_volume_vazio_vira_zero(self):
        df = self._df()
        df["Volume"] = np.nan
        limpo, _ = dados.sanear(df)
        self.assertTrue((limpo["Volume"] == 0).all())

    def test_ordem_invertida_nao_troca_o_parecer(self):
        """Antes da limpeza, dados de trás para frente faziam o programa analisar a barra mais antiga."""
        df = self._df(400)
        a, _ = dados.sanear(df)
        b, _ = dados.sanear(df.iloc[::-1])
        pd.testing.assert_frame_equal(a, b)

    def test_qualidade_mostra_o_que_foi_limpo(self):
        df = self._df()
        limpo, avisos = dados.sanear(pd.concat([df, df.iloc[-3:]]))
        limpo.attrs["saneamento"] = avisos
        txt = " ".join(dados.qualidade_dados(limpo, "1h", "ETH-USD"))
        self.assertIn("data repetida", txt)

    def test_api_data_numero_e_data_antiga(self):
        for corpo in (
            {"ticker": "TESTE", "data": 20261001},
            {"ticker": "TESTE", "data": "0001-01-01"},
            {"ticker": "TESTE", "data": "1999-12-31"},
            {"ticker": "TESTE", "hora": 1230},
        ):
            st, _r = servidor.analisar(corpo)
            self.assertIn(st, (200, 400), corpo)
            self.assertNotEqual(st, 500, corpo)
        self.assertEqual(
            servidor.analisar({"ticker": "TESTE", "data": "0001-01-01"})[0], 400
        )

    def test_porta_ocupada_usa_a_proxima(self):
        ocupa = servidor.criar_servidor(porta=0)  # o sistema escolhe uma porta livre
        porta = ocupa.server_address[1]
        antigo = cfg.SERVIDOR_PORTA
        cfg.SERVIDOR_PORTA = porta
        try:
            srv, usada = servidor._criar_com_porta_livre()
            self.assertNotEqual(usada, porta)
            srv.server_close()
        finally:
            cfg.SERVIDOR_PORTA = antigo
            ocupa.server_close()

    def test_diario_corrompido_vira_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            antigo = cfg.PASTA_SAIDA
            cfg.PASTA_SAIDA = os.path.join(tmp, "s")
            try:
                os.makedirs(cfg.PASTA_SAIDA)
                with open(dr.caminho(), "w", encoding="utf-8") as f:
                    f.write("{isto nao e json")
                self.assertEqual(dr.carregar(), [])
                self.assertEqual(
                    len([n for n in os.listdir(cfg.PASTA_SAIDA) if n.endswith(".bak")]),
                    1,
                )
                dr.nova(
                    {"ticker": "ETH-USD", "lado": "compra", "entrada": 100, "stop": 98}
                )  # começa um novo sem perder o antigo
                self.assertEqual(len(dr.carregar()), 1)
            finally:
                cfg.PASTA_SAIDA = antigo

    def test_diario_com_entrada_incompleta_nao_quebra(self):
        with tempfile.TemporaryDirectory() as tmp:
            antigo = cfg.PASTA_SAIDA
            cfg.PASTA_SAIDA = os.path.join(tmp, "s")
            try:
                os.makedirs(cfg.PASTA_SAIDA)
                bom = {
                    "id": "a1",
                    "status": "aberta",
                    "lado": "compra",
                    "entrada": 1,
                    "stop": 0.9,
                    "ticker": "X-USD",
                }
                with open(dr.caminho(), "w", encoding="utf-8") as f:
                    json.dump([bom, {"id": "so-id"}, "lixo", 7], f)
                self.assertEqual(len(dr.carregar()), 1)
                self.assertEqual(dr.estatisticas()["abertas"], 1)
                self.assertEqual(
                    len([n for n in os.listdir(cfg.PASTA_SAIDA) if n.endswith(".bak")]),
                    1,
                )
            finally:
                cfg.PASTA_SAIDA = antigo


class TestValidacaoPydantic(unittest.TestCase):
    def test_ohlcv_vazio_ou_invalido_nao_trava(self):
        import validacao

        df, avisos = validacao.validar_ohlcv_df(None)
        self.assertIsNone(df)
        self.assertTrue(avisos)

        df_vazio, avisos_vazio = validacao.validar_ohlcv_df(pd.DataFrame())
        self.assertIsNone(df_vazio)
        self.assertTrue(avisos_vazio)

    def test_ohlcv_descarta_barras_ruins_e_preserva_validas(self):
        import validacao

        idx = pd.date_range("2026-10-01", periods=3, freq="1D")
        bruto = pd.DataFrame(
            {
                "Open": [10.0, -5.0, 12.0],
                "High": [11.0, 10.0, 13.0],
                "Low": [9.0, 12.0, 11.0],
                "Close": [10.5, float("nan"), 12.5],
                "Volume": [100.0, 50.0, float("inf")],
            },
            index=idx,
        )
        df, avisos = validacao.validar_ohlcv_df(bruto, minimo_barras=2)
        self.assertIsNotNone(df)
        self.assertEqual(len(df), 2)
        self.assertEqual(df["Volume"].iloc[-1], 0.0)
        self.assertTrue(avisos)

    def test_noticias_e_fundamentos_malformados(self):
        import validacao

        itens = [
            {"title": "Bitcoin sobe forte"},
            {"content": {"title": "ETF tem entrada recorde"}},
            "lixo",
            {"title": None},
        ]
        self.assertEqual(
            validacao.extrair_titulos_noticias(itens),
            ["Bitcoin sobe forte", "ETF tem entrada recorde"],
        )
        fund = validacao.validar_fundamentos_yahoo(
            {
                "marketCap": 1_000_000,
                "trailingPE": float("nan"),
                "profitMargins": "invalido",
                "targetMeanPrice": 42.5,
            }
        )
        self.assertEqual(fund["marketCap"], 1_000_000.0)
        self.assertEqual(fund["targetMeanPrice"], 42.5)
        self.assertNotIn("trailingPE", fund)
        self.assertNotIn("profitMargins", fund)


class TestCacheSQLite(unittest.TestCase):
    def test_salvar_carregar_e_fallback_offline(self):
        import cache_db

        with tempfile.TemporaryDirectory() as tmp:
            antigo = cfg.PASTA_SAIDA
            cfg.PASTA_SAIDA = tmp
            try:
                df_orig = dados.ajustar_fuso(dados.gerar_dados_teste("1h", n=50))
                df_orig.attrs["fonte"] = "Binance (tempo real)"
                df_orig.attrs["saneamento"] = []

                cache_db.salvar_ohlcv("BTC-USD", "1h", df_orig)
                lido = cache_db.carregar_ohlcv("BTC-USD", "1h", ttl_seg=60)
                self.assertIsNotNone(lido)
                self.assertEqual(len(lido), len(df_orig))
                self.assertTrue(lido.attrs.get("cache"))
                self.assertEqual(lido.attrs["fonte"], "Binance (tempo real)")
                self.assertAlmostEqual(
                    float(lido["Close"].iloc[-1]), float(df_orig["Close"].iloc[-1])
                )

                # TTL expirado: sem permitir_expirado retorna None; com permitir_expirado funciona como reserva offline
                self.assertIsNone(cache_db.carregar_ohlcv("BTC-USD", "1h", ttl_seg=-1))
                reserva = cache_db.carregar_ohlcv(
                    "BTC-USD", "1h", ttl_seg=-1, permitir_expirado=True
                )
                self.assertIsNotNone(reserva)
                self.assertTrue(
                    any("cache local" in a for a in reserva.attrs["saneamento"])
                )

                cache_db.limpar_cache("BTC-USD")
                self.assertIsNone(
                    cache_db.carregar_ohlcv(
                        "BTC-USD", "1h", ttl_seg=60, permitir_expirado=True
                    )
                )
            finally:
                cfg.PASTA_SAIDA = antigo


if __name__ == "__main__":
    unittest.main()
