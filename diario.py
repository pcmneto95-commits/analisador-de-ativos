"""
diario.py - DIÁRIO DE OPERAÇÕES: registre cada operação de treino (conta demo) junto com o que o parecer
dizia na hora, e veja a taxa de acerto REAL, o resultado em R e se o parecer ajudou ou atrapalhou.

- R = resultado dividido pelo risco inicial (distância até o stop). +1R = ganhou o que arriscava; -1R = perdeu o stop.
- Guarda tudo em relatorios/diario.json (um arquivo seu, no seu computador).
- Só registra e calcula: não envia ordem nenhuma.
"""

import json
import math
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd

import config as cfg
import placar as pl

MAX_OPERACOES = 5000
MIN_AMOSTRA = 50  # abaixo disso a taxa de acerto diz pouco
_trava = threading.RLock()


def caminho():
    return Path(cfg.PASTA_SAIDA) / "diario.json"


CAMPOS_OBRIGATORIOS = ("id", "status", "lado", "entrada", "stop", "ticker")


def _backup(motivo):
    """Guarda uma cópia do arquivo antes de qualquer regravação que o altere (nunca perde o histórico)."""
    try:
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        destino = caminho().with_name(f"diario.{motivo}.{marca}.bak")
        if caminho().exists() and not destino.exists():
            destino.write_bytes(caminho().read_bytes())
    except OSError:
        pass


def carregar():
    with _trava:
        try:
            texto = caminho().read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except OSError:
            return []
        try:
            dados = json.loads(texto)
        except ValueError:
            _backup("corrompido")  # o arquivo não some: vira .bak e começa um novo
            return []
        if not isinstance(dados, list):
            _backup("formato-invalido")
            return []
        validos = [
            o
            for o in dados
            if isinstance(o, dict) and all(k in o for k in CAMPOS_OBRIGATORIOS)
        ]
        if len(validos) != len(dados):
            _backup("entradas-invalidas")
        return validos


def _salvar(ops):
    with _trava:
        pasta = caminho().parent
        pasta.mkdir(parents=True, exist_ok=True)
        tmp = caminho().with_suffix(".tmp")
        tmp.write_text(json.dumps(ops, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, caminho())


def _num(v, nome, minimo=None, maximo=None, obrigatorio=True):
    if v in (None, ""):
        if obrigatorio:
            raise ValueError(f"Preencha {nome}.")
        return None
    try:
        x = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"{nome} inválido.")
    if not math.isfinite(x):
        raise ValueError(f"{nome} inválido.")
    if minimo is not None and x < minimo:
        raise ValueError(f"{nome} fora do limite.")
    if maximo is not None and x > maximo:
        raise ValueError(f"{nome} fora do limite.")
    return x


def _data(txt, nome):
    txt = (txt or "").strip()
    if not txt:
        return None
    try:
        return datetime.fromisoformat(txt).strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        raise ValueError(f"{nome} inválida.")


def _snapshot(s):
    """Guarda só os campos conhecidos do que o programa dizia na hora (nada de dado arbitrário)."""
    s = s if isinstance(s, dict) else {}
    lado = s.get("parecer_lado")
    conf = s.get("parecer_confianca")
    return {
        "parecer_lado": lado if lado in ("COMPRA", "VENDA", "AGUARDAR") else None,
        "parecer_confianca": conf if conf in ("BAIXA", "MÉDIA", "ALTA") else None,
        "indice": _num(s.get("indice"), "índice", -100, 100, obrigatorio=False),
        "gatilhos_alta": int(
            _num(s.get("gatilhos_alta"), "gatilhos", 0, 50, obrigatorio=False) or 0
        ),
        "gatilhos_baixa": int(
            _num(s.get("gatilhos_baixa"), "gatilhos", 0, 50, obrigatorio=False) or 0
        ),
        "perto_de_zona": bool(s.get("perto_de_zona")),
    }


def resultado(op):
    """Resultado de uma operação fechada: pct bruto, pct líquido de custo, R e valor."""
    d = 1 if op["lado"] == "compra" else -1
    ent, sai = op["entrada"], op["saida"]
    bruto = d * (sai / ent - 1) * 100
    custo = op.get("custo_pct") or 0.0
    liquido = bruto - custo
    risco_pct = abs(ent - op["stop"]) / ent * 100
    r = liquido / risco_pct if risco_pct > 0 else 0.0
    pnl = d * (sai - ent) * (op.get("qtd") or 1.0) - (custo / 100) * ent * (
        op.get("qtd") or 1.0
    )
    return {"pct_bruto": bruto, "pct_liq": liquido, "r": r, "pnl": pnl}


def nova(corpo):
    """Valida e grava uma operação aberta. Retorna o dict gravado. Levanta ValueError com mensagem clara."""
    ticker = str(corpo.get("ticker", "")).strip().upper()
    if not (cfg.PADRAO_TICKER.match(ticker) or ticker == "TESTE"):
        raise ValueError("Ativo inválido.")
    lado = str(corpo.get("lado", "")).lower()
    if lado not in ("compra", "venda"):
        raise ValueError("Escolha compra ou venda.")
    intervalo = str(corpo.get("intervalo", "") or "").lower()
    if intervalo and intervalo not in cfg.INTERVALOS:
        raise ValueError("Intervalo inválido.")
    ent = _num(corpo.get("entrada"), "a entrada", 1e-12, 1e12)
    stop = _num(
        corpo.get("stop"), "o stop (defina o stop ANTES de entrar)", 1e-12, 1e12
    )
    alvo = _num(corpo.get("alvo"), "o alvo", 1e-12, 1e12, obrigatorio=False)
    if lado == "compra" and not stop < ent:
        raise ValueError("Em compra o stop precisa ficar ABAIXO da entrada.")
    if lado == "venda" and not stop > ent:
        raise ValueError("Em venda o stop precisa ficar ACIMA da entrada.")
    if alvo is not None:
        if lado == "compra" and not alvo > ent:
            raise ValueError("Em compra o alvo precisa ficar ACIMA da entrada.")
        if lado == "venda" and not alvo < ent:
            raise ValueError("Em venda o alvo precisa ficar ABAIXO da entrada.")
    qtd = _num(corpo.get("qtd"), "a quantidade", 1e-12, 1e12, obrigatorio=False) or 1.0
    custo = _num(corpo.get("custo_pct"), "o custo", 0, 5, obrigatorio=False)
    agora = pd.Timestamp.now(tz="America/Sao_Paulo").strftime("%Y-%m-%dT%H:%M")
    op = {
        "id": uuid.uuid4().hex[:8],
        "criado_em": agora,
        "ticker": ticker,
        "nome": str(corpo.get("nome") or "").strip()[:80],
        "intervalo": intervalo,
        "lado": lado,
        "data_entrada": _data(corpo.get("data_entrada"), "A data de entrada") or agora,
        "entrada": ent,
        "stop": stop,
        "alvo": alvo,
        "qtd": qtd,
        "custo_pct": 0.0 if custo is None else custo,
        "notas": re.sub(r"\s+", " ", str(corpo.get("notas") or "")).strip()[:500],
        "snapshot": _snapshot(corpo.get("snapshot")),
        "status": "aberta",
        "saida": None,
        "data_saida": None,
        "motivo": None,
        "resultado": None,
    }
    with _trava:
        ops = carregar()
        if len(ops) >= MAX_OPERACOES:
            raise ValueError("Limite de operações do diário atingido.")
        ops.append(op)
        _salvar(ops)
    return op


def fechar(op_id, saida, data_saida=None, motivo=None):
    saida = _num(saida, "o preço de saída", 1e-12, 1e12)
    motivo = motivo if motivo in ("alvo", "stop", "manual") else "manual"
    with _trava:
        ops = carregar()
        for op in ops:
            if op["id"] == str(op_id):
                if op["status"] == "fechada":
                    raise ValueError("Esta operação já está fechada.")
                op["saida"] = saida
                op["data_saida"] = _data(
                    data_saida, "A data de saída"
                ) or pd.Timestamp.now(tz="America/Sao_Paulo").strftime("%Y-%m-%dT%H:%M")
                op["motivo"] = motivo
                op["status"] = "fechada"
                op["resultado"] = resultado(op)
                _salvar(ops)
                return op
    raise ValueError("Operação não encontrada.")


def apagar(op_id):
    with _trava:
        ops = carregar()
        novas = [o for o in ops if o["id"] != str(op_id)]
        if len(novas) == len(ops):
            raise ValueError("Operação não encontrada.")
        _salvar(novas)


# ----------------------------------------------------------------------
# Estatísticas
# ----------------------------------------------------------------------
def _grupo(ops):
    n = len(ops)
    if n == 0:
        return {"n": 0, "vitorias": 0, "taxa": None, "r_medio": None}
    v = sum(1 for o in ops if o["resultado"]["r"] > 0)
    return {
        "n": n,
        "vitorias": v,
        "taxa": v / n,
        "r_medio": sum(o["resultado"]["r"] for o in ops) / n,
    }


def estatisticas(ops=None):
    ops = carregar() if ops is None else ops
    fechadas = sorted(
        [o for o in ops if o["status"] == "fechada" and o.get("resultado")],
        key=lambda o: o["data_saida"] or "",
    )
    abertas = [o for o in ops if o["status"] == "aberta"]
    n = len(fechadas)
    out = {"abertas": len(abertas), "fechadas": n, "min_amostra": MIN_AMOSTRA}
    if n == 0:
        out.update(
            vitorias=0,
            taxa=None,
            ic=None,
            r_medio=None,
            r_total=0.0,
            fator_lucro=None,
            maior_sequencia_perdas=0,
            maior_queda_r=0.0,
            curva=[],
            parecer={},
            pnl_total=0.0,
        )
        return out
    rs = [o["resultado"]["r"] for o in fechadas]
    vit = sum(1 for r in rs if r > 0)
    ganhos = sum(r for r in rs if r > 0)
    perdas = -sum(r for r in rs if r < 0)
    seq = atual = 0
    for r in rs:
        atual = atual + 1 if r <= 0 else 0
        seq = max(seq, atual)
    acum, pico, queda, curva = 0.0, 0.0, 0.0, []
    for o, r in zip(fechadas, rs):
        acum += r
        pico = max(pico, acum)
        queda = max(queda, pico - acum)
        curva.append({"data": o["data_saida"], "r_acum": acum})
    lo, hi = pl.intervalo_wilson(vit, n)
    # o parecer ajudou? compara o lado da operação com o lado que o parecer indicava na hora
    a_favor, contra, aguardar, sem = [], [], [], []
    acertou_dir, total_dir = 0, 0
    for o in fechadas:
        pl_ = (o.get("snapshot") or {}).get("parecer_lado")
        d = "COMPRA" if o["lado"] == "compra" else "VENDA"
        if pl_ is None:
            sem.append(o)
        elif pl_ == "AGUARDAR":
            aguardar.append(o)
        elif pl_ == d:
            a_favor.append(o)
        else:
            contra.append(o)
        if pl_ in ("COMPRA", "VENDA"):
            total_dir += 1
            real = (
                "COMPRA"
                if o["saida"] > o["entrada"]
                else "VENDA"
                if o["saida"] < o["entrada"]
                else None
            )
            acertou_dir += int(real == pl_)
    por_conf = {}
    for nivel in ("ALTA", "MÉDIA", "BAIXA"):
        g = [
            o
            for o in a_favor
            if (o.get("snapshot") or {}).get("parecer_confianca") == nivel
        ]
        por_conf[nivel] = _grupo(g)
    out.update(
        vitorias=vit,
        taxa=vit / n,
        ic=[lo, hi],
        r_medio=sum(rs) / n,
        r_total=sum(rs),
        fator_lucro=(ganhos / perdas if perdas > 0 else None),
        maior_sequencia_perdas=seq,
        maior_queda_r=queda,
        curva=curva,
        pnl_total=sum(o["resultado"]["pnl"] for o in fechadas),
        parecer={
            "a_favor": _grupo(a_favor),
            "contra": _grupo(contra),
            "aguardar": _grupo(aguardar),
            "sem_parecer": _grupo(sem),
            "por_confianca": por_conf,
            "direcao_acertou": acertou_dir,
            "direcao_total": total_dir,
        },
    )
    return out
