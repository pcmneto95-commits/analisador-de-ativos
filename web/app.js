/* app.js - tela do analisador. Só desenha o que o servidor Python calculou (nada é recalculado aqui). */
(function () {
  "use strict";

  const INTERVALOS = [["5m", "5 min"], ["15m", "15 min"], ["1h", "1 hora"], ["1d", "1 dia"]];
  const ATALHOS = [["Bitcoin", "BTC-USD"], ["Ethereum", "ETH-USD"], ["Solana", "SOL-USD"],
                   ["Nasdaq", "NQ=F"], ["S&P 500", "ES=F"], ["Ouro", "GC=F"]];
  const COR_MA = { ma7: "#f0b90b", ma25: "#e754a8", ma99: "#a56cf0" };

  const $ = (id) => document.getElementById(id);
  let escolhido = null;           // {ticker, nome, rotulo}
  let ultimaResposta = null;
  let grafico = null;
  let minisGraficos = [];
  const LARG_ESCALA = 88;
  let temporizador = null;
  let relogioOverlay = null;

  // ---------- utilidades ----------
  // cores do tema atual (lidas das variáveis do CSS, para o gráfico e os SVGs seguirem claro/escuro)
  function cor(nome) { return getComputedStyle(document.documentElement).getPropertyValue("--" + nome).trim() || "#888"; }

  function el(tag, cls, texto) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }
  function limpar(no) { while (no.firstChild) no.removeChild(no.firstChild); return no; }
  function guardar(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* sem armazenamento: ok */ } }
  function ler(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

  function casas(x) { const a = Math.abs(x); return a >= 100 ? 2 : a >= 1 ? 4 : 6; }
  function num(x, c) {
    if (x === null || x === undefined || Number.isNaN(x)) return "n/d";
    const d = c === undefined ? casas(x) : c;
    return new Intl.NumberFormat("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }).format(x);
  }
  function pct(x, c) { return num(x * 100, c === undefined ? 0 : c) + "%"; }
  function sinal(v) { return v > 0 ? "alta" : v < 0 ? "baixa" : "zero"; }
  function glifo(v) { return v > 0 ? "▲" : v < 0 ? "▼" : "＝"; }
  function icone(v, ativo) {
    const i = el("span", "ico " + (ativo === false ? "off" : sinal(v)), ativo === false ? "○" : glifo(v));
    i.setAttribute("aria-hidden", "true");
    return i;
  }
  function item(v, nome, texto, ativo) {
    const li = el("li", "item" + (ativo === false ? " off" : ""));
    li.appendChild(icone(v, ativo));
    const c = el("div");
    c.appendChild(el("span", "nome", nome));
    c.appendChild(el("span", "txt", texto ? " — " + texto : ""));
    li.appendChild(c);
    return li;
  }
  function titulo(card, texto, extra) {
    const t = el("div", "card-tit", texto);
    if (extra) t.appendChild(el("span", "mut", " " + extra));
    card.appendChild(t);
  }
  function limparTextoTecnico(txt) {                // "preço 1.1 ATR" já vem pronto; só remove espaços duplos
    return String(txt || "").replace(/\s{2,}/g, " ").trim();
  }

  // ---------- formulário ----------
  function montarFormulario() {
    const caixa = $("intervalos");
    INTERVALOS.forEach(([k, rot], i) => {
      const l = el("label");
      const r = el("input"); r.type = "radio"; r.name = "intervalo"; r.value = k; r.checked = k === "15m";
      l.appendChild(r); l.appendChild(el("span", null, k)); l.title = rot;
      caixa.appendChild(l);
    });
    const salvo = ler("intervalo");
    if (salvo) { const r = document.querySelector(`input[name=intervalo][value="${salvo}"]`); if (r) r.checked = true; }

    const hoje = new Date();
    const iso = new Date(hoje.getTime() - hoje.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    $("data").value = iso; $("data").max = iso;

    const at = $("atalhos");
    ATALHOS.forEach(([nome, tk]) => {
      const b = el("button", null, nome); b.type = "button";
      b.addEventListener("click", () => {
        escolher({ ticker: tk, nome: nome, rotulo: `${nome} (${tk})` });
        enviar();
      });
      at.appendChild(b);
    });
    $("intervalos").addEventListener("change", () => {
      if (escolhido && !$("resultado").hidden) enviar();
    });
    const ult = ler("ativo");
    if (ult) { try { escolher(JSON.parse(ult)); } catch (e) { /* ignora */ } }
  }

  function escolher(a) {
    escolhido = a;
    $("ativo").value = a.nome || a.ticker;
    const e = $("escolhido");
    e.textContent = "✔ " + (a.rotulo || a.ticker);
    e.hidden = false;
    esconderSugestoes();
  }
  function esconderSugestoes() { $("sugestoes").hidden = true; limpar($("sugestoes")); }

  async function buscar(texto) {
    const r = await fetch("/api/buscar?q=" + encodeURIComponent(texto));
    return r.ok ? r.json() : [];
  }

  function aoDigitar() {
    escolhido = null; $("escolhido").hidden = true;
    clearTimeout(temporizador);
    const t = $("ativo").value.trim();
    if (t.length < 2) { esconderSugestoes(); return; }
    temporizador = setTimeout(async () => {
      let lista = [];
      try { lista = await buscar(t); } catch (e) { lista = []; }
      if ($("ativo").value.trim() !== t) return;
      const ul = limpar($("sugestoes"));
      if (!lista.length) { esconderSugestoes(); return; }
      lista.slice(0, 8).forEach((c) => {
        const li = el("li");
        li.appendChild(el("span", null, c.nome ? `${c.nome} (${c.ticker})` : c.ticker));
        const extra = [c.tipo, c.bolsa].filter(Boolean).join(" · ");
        if (extra) { li.appendChild(document.createTextNode(" ")); li.appendChild(el("small", null, extra)); }
        li.addEventListener("mousedown", (ev) => { ev.preventDefault(); escolher(c); });
        ul.appendChild(li);
      });
      ul.hidden = false;
    }, 300);
  }

  async function resolverAtivo() {
    if (escolhido) return escolhido;
    const t = $("ativo").value.trim();
    if (!t) return null;
    if (t.toUpperCase() === "TESTE") return { ticker: "TESTE", nome: "Dados de teste" };
    let lista = [];
    try { lista = await buscar(t); } catch (e) { lista = []; }
    if (lista.length) { escolher(lista[0]); return lista[0]; }
    if (/^[A-Za-z0-9.\-=^]{1,15}$/.test(t)) return { ticker: t.toUpperCase(), nome: "" };
    return null;
  }

  // ---------- estado ----------
  function estado(msg, tipo) {
    const e = $("estado");
    e.textContent = msg; e.className = "estado" + (tipo ? " " + tipo : "");
    e.hidden = !msg;
  }

  async function enviar(ev) {
    if (ev) ev.preventDefault();
    clearTimeout(temporizador); esconderSugestoes();
    const botao = $("analisar");
    const ativo = await resolverAtivo();
    if (!ativo) { estado("Não encontrei esse ativo. Tente o nome completo ou a sigla (ex.: Apple, AAPL, PETR4).", "erro"); return; }
    const intervalo = document.querySelector("input[name=intervalo]:checked").value;
    guardar("ativo", JSON.stringify(ativo)); guardar("intervalo", intervalo);
    botao.disabled = true; botao.textContent = "Analisando...";
    estado("Baixando dados e analisando (pode levar alguns segundos)...", "carregando");
    $("resultado").hidden = true;
    try {
      const resp = await fetch("/api/analisar", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ticker: ativo.ticker, nome: ativo.nome || "", data: $("data").value, hora: $("hora").value,
          intervalo: intervalo, capital: $("capital").value, risco: $("risco").value,
          rapido: $("rapido").checked,
        }),
      });
      const dados = await resp.json();
      if (!resp.ok) { estado(dados.erro || "Erro ao analisar.", "erro"); return; }
      estado("");
      desenhar(dados);
    } catch (e) {
      estado("Não consegui falar com o servidor. Ele está rodando? (python servidor.py)", "erro");
    } finally {
      botao.disabled = false; botao.textContent = "Analisar";
    }
  }

  // ---------- frescor dos dados: horário, atraso e quanto o preço costuma andar nesse atraso ----------
  function desenharFrescor(r) {
    const box = limpar($("r-frescor"));
    const f = r.frescor;
    if (!f || !f.disponivel) {
      const msg = { passado: "Análise de um momento passado: o atraso não se aplica.", teste: "Dados de teste.",
                    sem_dados: "Não consegui medir o atraso agora (sem dados de 1 minuto)." }[f && f.motivo];
      box.hidden = !msg;
      if (msg) box.appendChild(el("span", "mut", msg));
      return;
    }
    const rot = { tempo_real: "Tempo real", atrasado: "Com atraso", parado: "Sem dados novos" }[f.estado];
    const chip = el("span", "chip-frescor " + f.estado, rot);
    chip.setAttribute("data-tip", "Medido comparando o relógio com a última barra de 1 minuto da fonte (" + f.fonte + ").");
    box.appendChild(chip);
    box.appendChild(el("span", "", "Último dado: " + f.ultimo_dado + " (Brasília)"));
    if (f.estado !== "parado") box.appendChild(el("span", "", "Atraso ~" + num(f.atraso_min, 0) + " min"));
    box.appendChild(el("span", "", "Preço no último minuto: " + num(f.preco_ultimo_minuto)));
    const b = f.barra;
    if (b) box.appendChild(el("span", b.em_formacao ? "formacao" : "",
      b.em_formacao ? "Barra de " + b.intervalo_nome + " em formação (" + b.inicio.slice(-5) + "–" + b.fim.slice(-5) + ", faltam ~" + num(b.faltam_min, 0) + " min)"
                    : "Barra de " + b.intervalo_nome + " já fechada"));
    const v = f.variacao;
    if (v && f.estado === "atrasado") {
      box.appendChild(el("div", "nota-frescor",
        "Em ~" + v.janela_min + " min o preço costuma variar " + num(v.mediana) + " (" + num(v.mediana_pct, 2) + "%) na metade das vezes e até " +
        num(v.p90) + " (" + num(v.p90_pct, 2) + "%) em 9 de 10. Diferença maior que isso vem de outra causa (contrato, horário, moeda)."));
    }
    if (f.estado === "parado") box.appendChild(el("div", "nota-frescor", "Mercado provavelmente fechado ou fonte parada: o preço mostrado é o do último pregão."));
    box.hidden = false;
  }

  // ---------- desenho do resultado ----------
  function desenhar(r) {
    ultimaResposta = r;
    $("r-ativo").textContent = r.ativo;
    $("r-sub").textContent = `Mercado como estava em ${r.momento} · barras de ${r.intervalo_nome}` +
      (r.fonte ? ` · fonte: ${r.fonte}` : "");
    desenharFrescor(r);
    const al = $("r-alerta");
    const avisos = [];
    if (r.alerta24) avisos.push("Evento econômico de alto impacto nas próximas 24h: a confiança foi reduzida.");
    if (r.aviso) avisos.push(r.aviso);
    (r.alertas_zonas || []).forEach((a) => avisos.push("Zona de preço: " + a));
    al.textContent = avisos.join(" "); al.hidden = !avisos.length;

    desenharVeredito(r); desenharMedidor(r); desenharPlacar(r);
    desenharGatilhos(r); desenharVivo(r); desenharPlano(r);
    desenharPainel(r);
    desenharZonas(r); desenharPesquisa(r); desenharFatores(r); desenharMtf(r); desenharFerramentas(r); desenharRelatorio(r);
    $("resultado").hidden = false;
    desenharGrafico(r);
    $("resultado").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function desenharVeredito(r) {
    const c = limpar($("c-veredito"));
    const p = r.parecer;
    c.className = "card veredito " + (p.lado_n > 0 ? "compra" : p.lado_n < 0 ? "venda" : "aguardar");
    titulo(c, "Parecer final");
    const linha = el("div", "ver-linha");
    linha.appendChild(el("span", "ver-glifo", p.lado_n > 0 ? "▲" : p.lado_n < 0 ? "▼" : "■"));
    linha.appendChild(el("span", "ver-palavra", p.lado));
    c.appendChild(linha);
    const niv = { "BAIXA": 1, "MÉDIA": 2, "ALTA": 3 }[p.confianca] || 1;
    const conf = el("div", "conf");
    conf.appendChild(el("span", null, "Confiança " + p.confianca));
    const barras = el("span", "conf-barras");
    for (let i = 1; i <= 3; i++) barras.appendChild(el("i", i <= niv ? "on" : ""));
    conf.appendChild(barras);
    c.appendChild(conf);
    c.appendChild(el("p", "frase", p.frase));
    if (p.lado_n === 0 && p.vies) {
      c.appendChild(el("p", "vies", "Viés leve de " + (p.vies > 0 ? "alta" : "baixa") + ", sem força para indicar um lado."));
    }
    const pl = el("div", "preco-linha");
    pl.appendChild(el("span", "preco", num(r.preco)));
    pl.appendChild(el("span", "mut", p.lado_n === 0
      ? `${p.n_alta} fatores para alta · ${p.n_baixa} para baixa · ${p.n_zero} neutros`
      : `${p.n_favor} de ${p.n_avaliados} fatores a favor`));
    c.appendChild(pl);
  }

  function arco(cx, cy, raio, v1, v2) {                    // v em -100..100, da esquerda para a direita
    const ang = (v) => Math.PI * (1 - (v + 100) / 200);
    const ponto = (v) => [cx + raio * Math.cos(ang(v)), cy - raio * Math.sin(ang(v))];
    const [x1, y1] = ponto(v1), [x2, y2] = ponto(v2);
    return `M ${x1.toFixed(1)} ${y1.toFixed(1)} A ${raio} ${raio} 0 0 1 ${x2.toFixed(1)} ${y2.toFixed(1)}`;
  }

  function desenharMedidor(r) {
    const c = limpar($("c-medidor"));
    titulo(c, "Tendência (ferramentas)");
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 260 150");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", `Índice de tendência ${r.indice.toFixed(0)} de -100 a +100: ${r.indice_rotulo}`);
    const zonas = [[-100, -50, "#f6465d"], [-50, -20, "#9b4452"], [-20, 20, cor("neutro")], [20, 50, "#2f8f6d"], [50, 100, "#0ecb81"]];
    zonas.forEach(([a, b, cor]) => {
      const p = document.createElementNS(NS, "path");
      p.setAttribute("d", arco(130, 125, 100, a + 0.8, b - 0.8));
      p.setAttribute("fill", "none"); p.setAttribute("stroke", cor); p.setAttribute("stroke-width", "18");
      svg.appendChild(p);
    });
    const v = Math.max(-100, Math.min(100, r.indice));
    const ang = Math.PI * (1 - (v + 100) / 200);
    const ag = document.createElementNS(NS, "line");
    ag.setAttribute("x1", "130"); ag.setAttribute("y1", "125");
    ag.setAttribute("x2", (130 + 84 * Math.cos(ang)).toFixed(1)); ag.setAttribute("y2", (125 - 84 * Math.sin(ang)).toFixed(1));
    ag.setAttribute("stroke", cor("txt")); ag.setAttribute("stroke-width", "4"); ag.setAttribute("stroke-linecap", "round");
    svg.appendChild(ag);
    const pino = document.createElementNS(NS, "circle");
    pino.setAttribute("cx", "130"); pino.setAttribute("cy", "125"); pino.setAttribute("r", "7"); pino.setAttribute("fill", cor("txt"));
    svg.appendChild(pino);
    [["BAIXA", 14, 146, "start"], ["ALTA", 246, 146, "end"]].forEach(([t, x, y, a]) => {
      const tx = document.createElementNS(NS, "text");
      tx.setAttribute("x", x); tx.setAttribute("y", y); tx.setAttribute("text-anchor", a);
      tx.setAttribute("fill", cor("mut")); tx.setAttribute("font-size", "11"); tx.setAttribute("font-weight", "700");
      tx.textContent = t; svg.appendChild(tx);
    });
    const caixa = el("div", "medidor");
    caixa.appendChild(svg);
    const val = el("div", "med-valor num", (r.indice > 0 ? "+" : "") + r.indice.toFixed(0));
    caixa.appendChild(val);
    caixa.appendChild(el("div", "med-rotulo", r.indice_rotulo));
    caixa.appendChild(el("p", "med-nota", "De -100 (baixa forte) a +100 (alta forte). Média dos votos de todas as ferramentas de tendência."));
    c.appendChild(caixa);
  }

  function linhaBarra(cls, rot, v) {
    const l = el("div", "barra-linha");
    l.appendChild(el("span", null, rot));
    const b = el("div", "barra " + cls); const i = el("i"); i.style.width = Math.round(v * 100) + "%"; b.appendChild(i);
    l.appendChild(b);
    l.appendChild(el("span", "pct num", pct(v)));
    return l;
  }
  function desenharPlacar(r) {
    const c = limpar($("c-placar"));
    titulo(c, "Placar dos 14 indicadores");
    c.appendChild(linhaBarra("b-alta", "▲ Alta", r.alta));
    c.appendChild(linhaBarra("b-baixa", "▼ Baixa", r.baixa));
    c.appendChild(linhaBarra("b-neutra", "＝ Neutra", r.neutra));
    const kv = el("div", "kv");
    [["Leitura", r.rotulo], ["Regime", r.regime], ["Intervalos", r.mtf], ["Checklist", r.checklist]].forEach(([k, v]) => {
      const d = el("div"); d.appendChild(el("span", null, k)); d.appendChild(el("span", null, v)); kv.appendChild(d);
    });
    c.appendChild(kv);
  }

  function desenharGatilhos(r) {
    const c = limpar($("c-gatilhos"));
    titulo(c, "Gatilhos do gráfico", "(últimas 3 barras fechadas)");
    const v = r.visao || {};
    const gat = v.gatilhos || [];
    const res = el("div", "resumo-linha");
    res.appendChild(el("span", "selo alta", `▲ ${v.gatilhos_alta || 0} de alta`));
    res.appendChild(el("span", "selo baixa", `▼ ${v.gatilhos_baixa || 0} de baixa`));
    c.appendChild(res);
    const ul = el("ul", "lista");
    gat.forEach((g) => ul.appendChild(item(g.voto, g.nome, limparTextoTecnico(g.texto), g.ativo ? true : false)));
    c.appendChild(ul);
    if (v.nivel_compra) {
      const n = el("div", "niveis");
      const a = el("div"); a.appendChild(document.createTextNode("Compra por rompimento: fechar acima de "));
      a.appendChild(el("b", "v num", num(v.nivel_compra))); n.appendChild(a);
      const b = el("div"); b.appendChild(document.createTextNode("Venda por rompimento: fechar abaixo de "));
      b.appendChild(el("b", "r num", num(v.nivel_venda))); n.appendChild(b);
      n.appendChild(el("div", "mut", "Máxima e mínima das últimas 20 barras. Confirme com o fechamento."));
      c.appendChild(n);
    }
    const ctx = v.contexto || [];
    if (ctx.length) {
      const d = el("details", "interno");
      d.appendChild(el("summary", null, "Contexto do gráfico (médias, volume, forma da barra)"));
      const l2 = el("ul", "lista");
      ctx.forEach((i) => l2.appendChild(item(i.voto, i.nome, limparTextoTecnico(i.texto))));
      d.appendChild(l2); c.appendChild(d);
    }
  }

  function duplo(rot, esqRot, dirRot, esqPct) {
    const d = el("div", "duplo");
    const t = el("div", "duplo-rot");
    t.appendChild(el("span", null, rot));
    const s = el("span"); s.appendChild(el("b", null, esqRot)); s.appendChild(document.createTextNode(" · "));
    s.appendChild(el("b", null, dirRot)); t.appendChild(s);
    d.appendChild(t);
    const b = el("div", "duplo-barra");
    const i1 = el("i"), i2 = el("i");
    i1.style.width = esqPct + "%"; i2.style.width = (100 - esqPct) + "%";
    b.appendChild(i1); b.appendChild(i2); d.appendChild(b);
    return d;
  }
  function desenharVivo(r) {
    const c = limpar($("c-vivo"));
    titulo(c, "Ao vivo", "(Binance, cripto)");
    const v = r.visao || {};
    if (r.tem_ao_vivo) {
      const rot = v.pressao > 0 ? "▲ Pressão COMPRADORA" : v.pressao < 0 ? "▼ Pressão VENDEDORA" : "＝ Pressão equilibrada";
      c.appendChild(el("div", "pressao " + sinal(v.pressao), rot));
      if (v.desequilibrio_livro !== null && v.desequilibrio_livro !== undefined) {
        const comp = Math.round(50 + v.desequilibrio_livro / 2);
        c.appendChild(duplo("Livro de ordens (20 níveis)", `compra ${comp}%`, `venda ${100 - comp}%`, comp));
      }
      if (v.fluxo_trades !== null && v.fluxo_trades !== undefined) {
        const p = Math.round(v.fluxo_trades);
        c.appendChild(duplo("Últimos 500 trades", `comprando ${p}%`, `vendendo ${100 - p}%`, p));
      }
      if (v.fluxo_atual !== null && v.fluxo_atual !== undefined) {
        const p = Math.round(v.fluxo_atual);
        c.appendChild(duplo("Barra em formação", `compras ${p}%`, `vendas ${100 - p}%`, p));
      }
      if (v.preco_vivo) c.appendChild(el("p", "nota", "Preço agora: " + num(v.preco_vivo)));
      c.appendChild(el("p", "nota", "Ordens do livro podem ser retiradas a qualquer momento: use como pista, não como certeza. Detalhes completos na seção da Binance do relatório abaixo."));
    } else {
      c.appendChild(el("p", "nota", "Livro de ordens, trades e 24h só existem em tempo real e só para cripto. Em análise de data passada, ou em outros ativos, esta parte não aparece."));
      const fb = v.fluxo_barra;
      if (fb) c.appendChild(duplo("Fluxo da barra analisada", `compras ${Math.round(fb.compra_pct)}%`, `vendas ${100 - Math.round(fb.compra_pct)}%`, Math.round(fb.compra_pct)));
    }
  }

  function desenharPlano(r) {
    const c = limpar($("c-plano"));
    titulo(c, "Plano de risco (referência)");
    const p = r.plano || {};
    if (!p.qtd || !p.lado) {
      c.appendChild(el("p", "nota", "Sem plano: o placar não tem direção clara ou o capital não cobre nem 1 unidade com este risco. Veja a seção do plano no relatório."));
      return;
    }
    const compra = p.lado > 0;
    const g = el("div", "plano-grade");
    const cel = (rot, val, cls) => { const d = el("div"); d.appendChild(el("small", null, rot)); d.appendChild(el("b", (cls || "") + " num", val)); g.appendChild(d); };
    cel("Lado (segue o placar)", compra ? "▲ Compra" : "▼ Venda", compra ? "v" : "r");
    cel("Entrada (preço)", num(r.preco));
    cel("Stop", num(p.stop), "r");
    cel("Alvo", num(p.alvo), "v");
    cel("Quantidade", num(p.qtd, p.qtd % 1 ? 4 : 0));
    const risco = Math.abs(r.preco - p.stop), ganho = Math.abs(p.alvo - r.preco);
    cel("Risco : retorno", risco > 0 ? `1 : ${(ganho / risco).toFixed(1).replace(".", ",")}` : "n/d");
    c.appendChild(g);
    c.appendChild(el("p", "nota", "Stop e alvo usam o ATR (volatilidade). Este plano segue o placar; o parecer final pode divergir dele. Defina sempre o stop ANTES de entrar."));
  }

  function desenharFatores(r) {
    const c = limpar($("c-fatores"));
    titulo(c, "O que pesou no parecer");
    const f = r.parecer.fatores || [];
    const chips = el("div", "chips");
    f.forEach(([nome, voto]) => {
      const ch = el("span", "chip");
      ch.appendChild(voto === null ? icone(0, false) : icone(voto));
      ch.appendChild(el("span", null, nome));
      ch.title = voto === null ? "sem dado" : voto > 0 ? "aponta alta" : voto < 0 ? "aponta baixa" : "neutro";
      chips.appendChild(ch);
    });
    c.appendChild(chips);
    c.appendChild(el("p", "nota", `${r.parecer.n_alta} fatores apontam alta, ${r.parecer.n_baixa} apontam baixa e ${r.parecer.n_zero} estão neutros. Os motivos completos estão na seção "Parecer final" do relatório.`));
  }

  function desenharMtf(r) {
    const c = limpar($("c-mtf"));
    titulo(c, "Alinhamento dos intervalos");
    const det = r.detalhe_mtf || [];
    if (!det.length) { c.appendChild(el("p", "nota", "Não consultado (modo rápido ou sem dados).")); return; }
    const t = el("table", "tabela");
    const cab = el("tr");
    ["Intervalo", "Direção", "Alta", "Baixa", "ADX"].forEach((h, i) => { const th = el("th", i > 1 ? "d" : "", h); cab.appendChild(th); });
    const thead = el("thead"); thead.appendChild(cab); t.appendChild(thead);
    const tb = el("tbody");
    det.forEach((d) => {
      const tr = el("tr");
      tr.appendChild(el("td", null, d.itv));
      const td = el("td"); td.appendChild(icone(d.dir)); tr.appendChild(td);
      tr.appendChild(el("td", "d num", pct(d.alta))); tr.appendChild(el("td", "d num", pct(d.baixa)));
      tr.appendChild(el("td", "d num", d.adx === null ? "n/d" : num(d.adx, 0)));
      tb.appendChild(tr);
    });
    t.appendChild(tb); c.appendChild(t);
    c.appendChild(el("p", "nota", r.mtf));
  }

  function desenharFerramentas(r) {
    const c = limpar($("c-ferramentas"));
    titulo(c, "Ferramentas de medição de tendência", `(${r.indice_rotulo}, índice ${r.indice > 0 ? "+" : ""}${r.indice.toFixed(0)})`);
    const grupos = {};
    (r.itens_tendencia || []).forEach((i) => { (grupos[i.grupo] = grupos[i.grupo] || []).push(i); });
    Object.keys(grupos).forEach((g) => {
      const box = el("div", "grupo");
      box.appendChild(el("h3", null, g));
      const ul = el("ul", "lista ferr-grade");
      grupos[g].forEach((i) => ul.appendChild(item(i.voto || 0, i.nome, limparTextoTecnico(i.leitura), i.voto === null ? false : true)));
      box.appendChild(ul); c.appendChild(box);
    });
  }

  const REL_ABAS = [
    { id: "resumo", rotulo: "Resumo & Parecer" },
    { id: "indicadores", rotulo: "Indicadores & Tendência" },
    { id: "zonas", rotulo: "Zonas & Livro" },
    { id: "diagnostico", rotulo: "Notícias & Diagnóstico" },
  ];

  function abaDaSecao(tit) {
    const t = (tit || "").toUpperCase();
    if (
      t.startsWith("RESUMO") || t.startsWith("PARECER") || t.startsWith("TENDÊNCIA DO MERCADO") ||
      t.startsWith("VARIAÇÃO RECENTE") || t.startsWith("PLANO DE RISCO") ||
      t.startsWith("CENÁRIOS") || t.startsWith("PROBABILIDADE") || t.startsWith("EVOLUÇÃO")
    ) return "resumo";
    if (
      t.startsWith("SUPORTES") || t.startsWith("ZONAS DE PREÇO")
    ) return "zonas";
    if (
      t.startsWith("PESQUISA") || t.startsWith("CALENDÁRIO") || t.startsWith("CORRELAÇÕES") ||
      t.startsWith("SENTIMENTO") || t.startsWith("QUALIDADE") || t.startsWith("AVISOS")
    ) return "diagnostico";
    return "indicadores";
  }

  function textoComBadges(texto) {
    const frag = document.createDocumentFragment();
    const rx = /\b(COMPRA|ALTISTA|ALTA|FAVORÁVEL|VENDA|BAIXISTA|BAIXA|DESFAVORÁVEL|LATERAL|NEUTRO|AGUARDAR|DENTRO)\b/g;
    let ult = 0, m;
    while ((m = rx.exec(texto)) !== null) {
      if (m.index > ult) frag.appendChild(document.createTextNode(texto.slice(ult, m.index)));
      const p = m[1];
      const cls = (p === "COMPRA" || p === "ALTA" || p === "ALTISTA" || p === "FAVORÁVEL")
        ? "alta"
        : (p === "VENDA" || p === "BAIXA" || p === "BAIXISTA" || p === "DESFAVORÁVEL")
          ? "baixa"
          : "neutro";
      frag.appendChild(el("span", "rel-badge " + cls, p));
      ult = rx.lastIndex;
    }
    if (ult < texto.length) frag.appendChild(document.createTextNode(texto.slice(ult)));
    return frag;
  }

  function criarBarraPlacar(r) {
    const box = el("div", "rel-placar-box");
    const leg = el("div", "rel-placar-leg");
    leg.appendChild(el("span", "alta", `Alta ${pct(r.alta, 0)}`));
    leg.appendChild(el("span", "zero", `Neutra ${pct(r.neutra, 0)}`));
    leg.appendChild(el("span", "baixa", `Baixa ${pct(r.baixa, 0)}`));
    const bar = el("div", "rel-placar-bar");
    [["var(--verde)", r.alta], ["var(--amarelo)", r.neutra], ["var(--vermelho)", r.baixa]].forEach(([bg, v]) => {
      const s = document.createElement("span");
      s.style.width = Math.max(0, (v || 0) * 100) + "%";
      s.style.background = bg;
      bar.appendChild(s);
    });
    box.appendChild(leg); box.appendChild(bar);
    return box;
  }

  function criarMedidorIndice(r) {
    const box = el("div", "rel-medidor-box");
    const cab = el("div", "rel-medidor-cab");
    const ind = Number(r.indice || 0);
    const cls = ind > 10 ? "alta" : ind < -10 ? "baixa" : "zero";
    cab.appendChild(el("span", null, "Índice de tendência (-100 a +100)"));
    cab.appendChild(el("span", cls, `${ind > 0 ? "+" : ""}${num(ind, 0)} · ${r.indice_rotulo || ""}`));
    const trilho = el("div", "rel-medidor-trilho");
    const fill = el("div", "rel-medidor-fill");
    const larg = Math.min(50, Math.abs(ind) / 2);
    fill.style.width = larg + "%";
    fill.style.left = ind >= 0 ? "50%" : (50 - larg) + "%";
    fill.style.background = ind > 10 ? "var(--verde)" : ind < -10 ? "var(--vermelho)" : "var(--amarelo)";
    trilho.appendChild(fill);
    trilho.appendChild(el("div", "rel-medidor-centro"));
    box.appendChild(cab); box.appendChild(trilho);
    return box;
  }

  function parsearLinhasSecao(linhas) {
    const kvs = [], itens = [];
    (linhas || []).forEach((raw) => {
      const l = (raw || "").trim();
      if (!l || /^[-=_]{3,}$/.test(l)) return;
      const limpo = l.replace(/^[-•*]\s+/, "");
      const idx = limpo.indexOf(":");
      if (idx > 1 && idx <= 44 && !limpo.slice(0, idx).includes("http")) {
        const chave = limpo.slice(0, idx).trim();
        const valor = limpo.slice(idx + 1).trim();
        if (valor) { kvs.push([chave, valor]); return; }
        itens.push({ sub: true, texto: chave });
        return;
      }
      itens.push({ sub: false, texto: limpo });
    });
    return { kvs, itens };
  }

  function desenharTabelaZonasResumo(r) {
    const wrap = el("div", "rel-sec");
    wrap.appendChild(el("div", "rel-sec-tit", "Tabela consolidada: Zonas & Livro de ordens"));
    const zs = r.zonas || [], ps = r.paredes || [];
    if (!zs.length && !ps.length) {
      wrap.appendChild(el("p", "nota", "Nenhuma zona histórica ou parede de ordens detectada para este ativo."));
      return wrap;
    }
    const rol = el("div", "rolagem");
    const tab = el("table", "tabela");
    const th = el("tr");
    ["Tipo", "Faixa de preço", "Distância", "Detalhe"].forEach((x) => th.appendChild(el("th", null, x)));
    tab.appendChild(th);
    zs.forEach((z) => {
      const tr = el("tr");
      const cls = CLASSE_ZONA[z.tipo] || "";
      tr.appendChild(el("td", "tp " + cls, (z.tipo || "").toUpperCase()));
      tr.appendChild(el("td", "num", `${num(z.baixo)} – ${num(z.alto)}`));
      tr.appendChild(el("td", "num", z.tipo === "dentro" ? "0%" : `${z.distancia_pct > 0 ? "+" : ""}${num(z.distancia_pct, 2)}%`));
      tr.appendChild(el("td", null, `${z.toques} toques · ${z.reacao || "sem reação clara"}`));
      tab.appendChild(tr);
    });
    ps.slice(0, 6).forEach((w) => {
      const tr = el("tr");
      tr.appendChild(el("td", "tp par", `PAREDE ${w.lado.toUpperCase()}`));
      tr.appendChild(el("td", "num", `${num(w.baixo)} – ${num(w.alto)}`));
      tr.appendChild(el("td", "num", `${w.distancia_pct > 0 ? "+" : ""}${num(w.distancia_pct, 2)}%`));
      tr.appendChild(el("td", null, `${abrev(w.valor)} USDT no livro`));
      tab.appendChild(tr);
    });
    rol.appendChild(tab);
    wrap.appendChild(rol);
    return wrap;
  }

  function copiarResumoRelatorio(r, btn) {
    const p = r.parecer || {}, pl = r.plano || {};
    const linhas = [
      `${r.ativo} (${r.intervalo_nome}) — ${r.momento}`,
      `Preço: ${num(r.preco)} | Parecer: ${p.lado} (${p.confianca})`,
      `Índice de tendência: ${r.indice > 0 ? "+" : ""}${num(r.indice, 0)} (${r.indice_rotulo})`,
      `Placar: Alta ${pct(r.alta, 0)} | Neutra ${pct(r.neutra, 0)} | Baixa ${pct(r.baixa, 0)}`,
    ];
    if (pl.qtd && pl.stop && pl.alvo) {
      linhas.push(`Plano: Entrada ${num(pl.entrada)} | Stop ${num(pl.stop)} | Alvo ${num(pl.alvo)}`);
    }
    if (p.frase) linhas.push(`Resumo: ${p.frase}`);
    const texto = linhas.join("\n");
    const ok = () => {
      const orig = btn.textContent;
      btn.textContent = "✔ Copiado!";
      setTimeout(() => { btn.textContent = orig; }, 1800);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(texto).then(ok).catch(() => {});
    } else {
      const ta = document.createElement("textarea");
      ta.value = texto; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); ok(); } catch (e) { /* ignora */ }
      ta.remove();
    }
  }

  function desenharRelatorio(r) {
    const c = limpar($("c-relatorio"));
    const topo = el("div", "rel-topo");
    const titWrap = el("div");
    const h = el("div", "card-tit", "Relatório completo ");
    h.style.marginBottom = "0";
    h.appendChild(el("span", "mut", `(${r.secoes.length} seções em 4 abas)`));
    titWrap.appendChild(h);
    topo.appendChild(titWrap);

    const acoes = el("div", "rel-acoes");
    const busca = document.createElement("input");
    busca.type = "text"; busca.id = "rel-filtro"; busca.className = "rel-busca";
    busca.placeholder = "Filtrar indicador ou termo...";
    const btnCopiar = el("button", "botao-sec", "Copiar resumo");
    btnCopiar.type = "button"; btnCopiar.id = "rel-copiar";
    btnCopiar.addEventListener("click", () => copiarResumoRelatorio(r, btnCopiar));
    acoes.appendChild(busca); acoes.appendChild(btnCopiar);
    topo.appendChild(acoes);
    c.appendChild(topo);

    const abasBar = el("div", "rel-abas");
    abasBar.setAttribute("role", "tablist");
    const corpo = el("div", "rel-corpo");
    c.appendChild(abasBar);
    c.appendChild(corpo);

    const secQual = r.secoes.find((s) => s.titulo.toUpperCase().startsWith("QUALIDADE"));
    const temAvisoDiag = !!(
      r.alerta24 ||
      (secQual && secQual.linhas.some((l) => /aviso|atraso|descartad|buraco|zerado|expirado/i.test(l)))
    );

    let abaAtiva = ler("relAba") || "resumo";
    if (!REL_ABAS.some((a) => a.id === abaAtiva)) abaAtiva = "resumo";

    const renderizar = () => {
      const termo = busca.value.trim().toLowerCase();
      limpar(abasBar);
      limpar(corpo);

      REL_ABAS.forEach((a) => {
        const secsAba = r.secoes.filter((s) => abaDaSecao(s.titulo) === a.id);
        const matches = termo
          ? secsAba.filter((s) => s.titulo.toLowerCase().includes(termo) || s.linhas.some((l) => l.toLowerCase().includes(termo))).length
          : secsAba.length;
        const b = el("button", "rel-aba" + (abaAtiva === a.id ? " on" : ""));
        b.type = "button"; b.setAttribute("role", "tab");
        b.setAttribute("aria-selected", abaAtiva === a.id ? "true" : "false");
        b.appendChild(document.createTextNode(a.rotulo + (termo ? ` (${matches})` : "")));
        if (a.id === "diagnostico" && temAvisoDiag) {
          b.appendChild(el("span", "rel-aba-aviso", "!"));
        }
        b.addEventListener("click", () => { abaAtiva = a.id; guardar("relAba", a.id); renderizar(); });
        abasBar.appendChild(b);
      });

      const secs = r.secoes.filter((s) => abaDaSecao(s.titulo) === abaAtiva);
      let exibidas = 0;
      if (abaAtiva === "zonas" && !termo) {
        corpo.appendChild(desenharTabelaZonasResumo(r));
      }

      secs.forEach((s) => {
        const { kvs, itens } = parsearLinhasSecao(s.linhas);
        const kvsFilt = termo ? kvs.filter(([k, v]) => k.toLowerCase().includes(termo) || v.toLowerCase().includes(termo) || s.titulo.toLowerCase().includes(termo)) : kvs;
        const itensFilt = termo ? itens.filter((it) => it.texto.toLowerCase().includes(termo) || s.titulo.toLowerCase().includes(termo)) : itens;
        if (termo && !kvsFilt.length && !itensFilt.length) return;

        exibidas++;
        const card = el("div", "rel-sec");
        card.appendChild(el("div", "rel-sec-tit", s.titulo));

        if (!termo && (s.titulo.startsWith("RESUMO") || s.titulo.startsWith("TENDÊNCIA DO MERCADO"))) {
          card.appendChild(criarBarraPlacar(r));
        }
        if (!termo && (s.titulo.startsWith("FERRAMENTAS DE MEDIÇÃO") || s.titulo.startsWith("PARECER FINAL"))) {
          card.appendChild(criarMedidorIndice(r));
        }
        if (kvsFilt.length) {
          const grid = el("div", "rel-grid");
          kvsFilt.forEach(([k, v]) => {
            const kv = el("div", "rel-kv");
            kv.appendChild(el("div", "rel-k", k));
            const valEl = el("div", "rel-v num");
            valEl.appendChild(textoComBadges(v));
            kv.appendChild(valEl);
            grid.appendChild(kv);
          });
          card.appendChild(grid);
        }
        if (itensFilt.length) {
          const lista = el("div", "rel-lista");
          itensFilt.forEach((it) => {
            const item = el("div", "rel-item" + (it.sub ? " sub" : ""));
            item.appendChild(textoComBadges(it.texto));
            lista.appendChild(item);
          });
          card.appendChild(lista);
        }
        corpo.appendChild(card);
      });

      if (!exibidas) {
        corpo.appendChild(el("p", "nota", termo ? `Nenhum indicador encontrado para "${busca.value}" nesta aba.` : "Sem dados nesta aba."));
      }
    };

    busca.addEventListener("input", renderizar);
    renderizar();
  }


  // ---------- zonas de preço e paredes de ordens ----------
  function abrev(x) {
    if (x === null || x === undefined) return "n/d";
    const a = Math.abs(x);
    if (a >= 1e9) return num(x / 1e9, 2) + " bi";
    if (a >= 1e6) return num(x / 1e6, 2) + " mi";
    if (a >= 1e3) return num(x / 1e3, 1) + " mil";
    return num(x, 2);
  }
  function sentido(d) { return d > 0 ? "subiu" : d < 0 ? "caiu" : "ficou lateral"; }
  const CLASSE_ZONA = { "resistência": "res", "suporte": "sup", "dentro": "den" };
  const ROTULO_ZONA = { "resistência": "RESISTÊNCIA", "suporte": "SUPORTE", "dentro": "ZONA ATUAL" };

  function textoCurtoZona(z) {
    let t = `${ROTULO_ZONA[z.tipo]} · ${z.toques} toques · ▲${z.altas} ▼${z.quedas} ＝${z.laterais}`;
    if (z.ultimo_data) t += ` · última ${z.ultimo_data}: ${sentido(z.ultimo_dir)} ${num(Math.abs(z.ultimo_ret) * 100, 1)}%`;
    if (z.dinheiro_pct !== null && z.dinheiro_pct !== undefined) t += ` · negociado ${abrev(z.dinheiro)} (${num(z.dinheiro_pct * 100, 1)}%)`;
    return t;
  }

  function desenharZonas(r) {
    const c = limpar($("c-zonas"));
    const g = r.zonas_geral || {};
    titulo(c, "Zonas de preço que já importaram", g.inicio ? `(histórico diário de ${g.inicio} a ${g.fim})` : "");
    if (r.alertas_zonas && r.alertas_zonas.length) {
      const av = el("div", "aviso-lista");
      av.appendChild(el("b", null, "Alertas de proximidade"));
      const ul = el("ul");
      r.alertas_zonas.forEach((a) => ul.appendChild(el("li", null, a)));
      av.appendChild(ul); c.appendChild(av);
    }
    const zs = r.zonas || [];
    if (!zs.length) {
      c.appendChild(el("p", "nota", "Nenhuma zona com 2 ou mais toques perto do preço (ou histórico diário indisponível). Veja a seção de zonas no relatório."));
    } else {
      const rol = el("div", "rolagem");
      const t = el("table", "tabela");
      const cab = el("tr");
      ["Tipo", "Faixa de preço", "Toques", "Depois do toque (5 dias)", "Última reação", "Negociado na faixa", "Distância"].forEach((h, i) => cab.appendChild(el("th", i === 2 || i === 6 ? "d" : "", h)));
      const th = el("thead"); th.appendChild(cab); t.appendChild(th);
      const tb = el("tbody");
      zs.forEach((z) => {
        const tr = el("tr");
        const tp = el("td", "tp " + CLASSE_ZONA[z.tipo], (z.tipo === "resistência" ? "▼ " : z.tipo === "suporte" ? "▲ " : "■ ") + ROTULO_ZONA[z.tipo] + " " + z.forca.toLowerCase());
        tr.appendChild(tp);
        tr.appendChild(el("td", "num", `${num(z.baixo)} a ${num(z.alto)}`));
        tr.appendChild(el("td", "d num", String(z.toques)));
        tr.appendChild(el("td", null, z.resolvidos ? `subiu ${z.altas}x · caiu ${z.quedas}x · lateral ${z.laterais}x` + (z.resolvidos < 3 ? " (amostra pequena)" : "") : "sem resultado ainda"));
        tr.appendChild(el("td", null, z.ultimo_data ? `${z.ultimo_data}: ${sentido(z.ultimo_dir)} ${num(Math.abs(z.ultimo_ret) * 100, 1)}%` : `toque em ${z.ultimo_toque}`));
        tr.appendChild(el("td", "num", z.dinheiro_pct === null || z.dinheiro_pct === undefined ? "sem volume" : `${abrev(z.dinheiro)} (${num(z.dinheiro_pct * 100, 1)}% do total)`));
        tr.appendChild(el("td", "d num", z.tipo === "dentro" ? "dentro" : (z.distancia_pct > 0 ? "+" : "") + num(z.distancia_pct, 1) + "%"));
        tb.appendChild(tr);
      });
      t.appendChild(tb); rol.appendChild(t); c.appendChild(rol);
    }
    const w = r.paredes;
    if (w && w.length) {
      c.appendChild(el("div", "sub-tit", "Onde há mais ordens abertas agora (livro da Binance, até 5% do preço)"));
      const rol = el("div", "rolagem");
      const t = el("table", "tabela");
      const cab = el("tr");
      ["Lado", "Faixa de preço", "Dinheiro em ordens", "Distância"].forEach((h, i) => cab.appendChild(el("th", i === 3 ? "d" : "", h)));
      const th = el("thead"); th.appendChild(cab); t.appendChild(th);
      const tb = el("tbody");
      w.forEach((x) => {
        const tr = el("tr");
        tr.appendChild(el("td", "tp par", x.lado === "compra" ? "ordens de COMPRA" : "ordens de VENDA"));
        tr.appendChild(el("td", "num", `${num(x.baixo)} a ${num(x.alto)}`));
        tr.appendChild(el("td", "num", abrev(x.valor) + " USDT"));
        tr.appendChild(el("td", "d num", (x.distancia_pct > 0 ? "+" : "") + num(x.distancia_pct, 2) + "%"));
        tb.appendChild(tr);
      });
      t.appendChild(tb); rol.appendChild(t); c.appendChild(rol);
    } else if (!r.tem_ao_vivo) {
      c.appendChild(el("p", "nota", "Ordens abertas só existem ao vivo e só para cripto: não aparecem em data passada nem em outros ativos. Não existe histórico público de ordens abertas."));
    }
    c.appendChild(el("p", "nota", "\"Negociado na faixa\" é o dinheiro que já foi negociado naquele preço (volume x preço), uma pista de onde houve interesse. Não é ordens abertas nem valor de mercado. Reação passada num preço não garante reação futura: poucos toques significam pouca confiança."));
  }


  // ---------- pesquisa: notícias, cenários, fundamentos, macro ----------
  function desenharPesquisa(r) {
    const c = limpar($("c-pesquisa"));
    const p = r.pesquisa || {};
    titulo(c, "Pesquisa: notícias e o que pode mover o mercado", "(tempo real; contexto, fora do parecer)");
    if (!p.disponivel) {
      c.appendChild(el("p", "nota", "A pesquisa só roda em tempo real e fora do modo rápido: não aparece em data passada, em modo rápido nem em dados de teste, para não misturar o presente com o passado."));
      return;
    }
    const rs = p.resumo_noticias || { n: 0, positivas: 0, negativas: 0, neutras: 0 };
    const topo = el("div", "resumo-linha");
    topo.appendChild(el("span", "selo alta", `▲ ${rs.positivas} positivas`));
    topo.appendChild(el("span", "selo baixa", `▼ ${rs.negativas} negativas`));
    topo.appendChild(el("span", "selo zero", `＝ ${rs.neutras} neutras`));
    if (p.macro) topo.appendChild(el("span", "selo " + sinal(p.macro.voto), `Macro: ${p.macro.rotulo.toLowerCase()}`));
    c.appendChild(topo);
    if (rs.n < 5) c.appendChild(el("p", "nota", "Poucas manchetes encontradas: o tom não é confiável."));

    const grade = el("div", "pesq-grade");
    const esq = el("div");
    esq.appendChild(el("div", "sub-tit", "Manchetes recentes"));
    const NOMES_TEMA = { juros: "juros", inflacao: "inflação/emprego", regulacao: "regulação", etf: "ETF", seguranca: "segurança",
      geopolitica: "geopolítica", rede: "rede", oferta: "oferta", institucional: "instituições", alavancagem: "alavancagem", balanco: "balanço" };
    const lista = (p.noticias || []).slice(0, 10);
    if (!lista.length) esq.appendChild(el("p", "nota", "Nenhuma notícia encontrada agora (sem internet, ativo pouco noticiado ou fonte fora do ar)."));
    lista.forEach((n) => {
      const d = el("div", "manchete");
      d.appendChild(icone(n.lean));
      const col = el("div");
      if (n.link && n.link.startsWith("https://")) {
        const a = el("a", null, n.titulo); a.href = n.link; a.target = "_blank"; a.rel = "noopener noreferrer";
        col.appendChild(a);
      } else col.appendChild(el("span", null, n.titulo));
      col.appendChild(el("small", null, `${n.fonte || "fonte n/d"} · ${n.quando}`));
      (n.temas || []).forEach((t) => col.appendChild(el("span", "tag-tema", NOMES_TEMA[t] || t)));
      d.appendChild(col); esq.appendChild(d);
    });
    if ((p.geral || []).length) {
      esq.appendChild(el("div", "sub-tit", "Mercado cripto em geral"));
      p.geral.slice(0, 4).forEach((n) => {
        const d = el("div", "manchete"); d.appendChild(icone(n.lean));
        const col = el("div");
        if (n.link && n.link.startsWith("https://")) { const a = el("a", null, n.titulo); a.href = n.link; a.target = "_blank"; a.rel = "noopener noreferrer"; col.appendChild(a); }
        else col.appendChild(el("span", null, n.titulo));
        col.appendChild(el("small", null, `${n.fonte || ""} · ${n.quando}`));
        d.appendChild(col); esq.appendChild(d);
      });
    }
    grade.appendChild(esq);

    const dir = el("div");
    dir.appendChild(el("div", "sub-tit", "O que pode empurrar o preço"));
    if (!(p.cenarios || []).length) dir.appendChild(el("p", "nota", "Nenhum tema relevante detectado nas manchetes."));
    (p.cenarios || []).slice(0, 5).forEach((s) => {
      const b = el("div", "cenario");
      b.appendChild(el("b", null, `${s.rotulo} · ${s.mencoes} ${s.mencoes === 1 ? "menção" : "menções"}`));
      const a = el("div", "a", "▲ ALTA se " + s.alta_se); const bx = el("div", "b", "▼ BAIXA se " + s.baixa_se);
      b.appendChild(a); b.appendChild(bx); dir.appendChild(b);
    });
    dir.appendChild(el("p", "nota", "Cenários gerais por tema, não previsões: dizem o que costuma pesar para cada lado."));
    grade.appendChild(dir);
    c.appendChild(grade);

    const blocos = el("div", "pesq-blocos");
    const bloco = (tit) => { const d = el("div"); d.appendChild(el("h3", null, tit)); blocos.appendChild(d); return d; };
    const f = bloco(`Fundamentos${p.fundamentos ? " (" + p.fundamentos.fonte + ")" : ""}`);
    if (p.fundamentos) {
      const kv = el("div", "kv2");
      p.fundamentos.itens.forEach(([k, v]) => { const x = el("div"); x.appendChild(el("span", null, k)); x.appendChild(el("span", "num", v)); kv.appendChild(x); });
      f.appendChild(kv);
    } else f.appendChild(el("p", "nota", "Indisponível agora ou não se aplica a este tipo de ativo."));
    const m = bloco("Ambiente macro (5 dias)");
    if (p.macro) {
      const kv = el("div", "kv2");
      p.macro.itens.forEach((i) => { const x = el("div"); x.appendChild(el("span", null, i.nome)); x.appendChild(el("span", "num", `${glifo(i.voto)} ${i.var5d > 0 ? "+" : ""}${num(i.var5d, 1)}%`)); kv.appendChild(x); });
      m.appendChild(kv);
      m.appendChild(el("p", "nota", `Ambiente ${p.macro.rotulo.toLowerCase()}. ▲ favorece risco, ▼ pressiona risco.`));
    } else m.appendChild(el("p", "nota", "Indisponível agora."));
    const e = bloco("Próximos eventos (14 dias)");
    if ((p.eventos || []).length) p.eventos.forEach((ev) => {
      const d = el("div", "evento"); d.appendChild(el("span", null, `${ev.quando} · ${ev.nome} [${ev.impacto}]`));
      if (ev.dica) d.appendChild(el("small", null, "Observe: " + ev.dica));
      e.appendChild(d);
    }); else e.appendChild(el("p", "nota", "Nenhum evento cadastrado (edite o eventos.json para acrescentar)."));
    const k = bloco("Confira na mão");
    const ul = el("ul", "lista");
    (p.checklist || []).forEach((t) => { const li = el("li", "item"); li.appendChild(el("span", "ico off", "○")); li.appendChild(el("div", "txt", t)); ul.appendChild(li); });
    k.appendChild(ul);
    c.appendChild(blocos);
    c.appendChild(el("p", "nota", "Leitura de tom por palavras-chave: ignora ironia e negações, então leia as manchetes de verdade. Não existe histórico de notícias para medir se isto melhora o acerto: use como contexto, não como probabilidade. Por isso fica fora da pontuação do parecer (config.py: PESQUISA_NO_PARECER)."));
  }

  function desenharOverlay(r, serie, caixa) {
    const ov = limpar($("g-overlay"));
    if (relogioOverlay) { clearInterval(relogioOverlay); relogioOverlay = null; }
    const vista = lerVista();
    const modoFoco = !vista.zonasTodas;

    let zonasExibir = r.zonas || [];
    if (modoFoco && zonasExibir.length) {
      const dentro = zonasExibir.filter((z) => z.tipo === "dentro");
      const resMaisPerto = zonasExibir
        .filter((z) => z.tipo === "resistência")
        .sort((a, b) => Math.abs(a.distancia_pct || 0) - Math.abs(b.distancia_pct || 0))
        .slice(0, 1);
      const supMaisPerto = zonasExibir
        .filter((z) => z.tipo === "suporte")
        .sort((a, b) => Math.abs(a.distancia_pct || 0) - Math.abs(b.distancia_pct || 0))
        .slice(0, 1);
      zonasExibir = [...dentro, ...resMaisPerto, ...supMaisPerto];
    }

    const itens = [];
    zonasExibir.forEach((z) => itens.push({ baixo: z.baixo, alto: z.alto, cls: CLASSE_ZONA[z.tipo], faixa: true, texto: textoCurtoZona(z) }));

    // paredes do livro de ordens: no Modo Foco exibe apenas os 2 níveis mais relevantes para não poluir
    let paredesExibir = (r.paredes || []).slice();
    if (modoFoco) {
      paredesExibir = paredesExibir.sort((a, b) => b.valor - a.valor).slice(0, 2);
    }
    const maiores = {};
    paredesExibir.forEach((w) => { (maiores[w.lado] = maiores[w.lado] || []).push(w.valor); });
    Object.keys(maiores).forEach((k) => { maiores[k] = maiores[k].sort((x, y) => y - x).slice(0, 2); });
    paredesExibir.forEach((w) => itens.push({
      baixo: w.baixo, alto: w.alto, cls: "par", faixa: false,
      semEtiqueta: !modoFoco && !(maiores[w.lado] || []).includes(w.valor),
      texto: `${w.lado.toUpperCase()} · ${abrev(w.valor)} USDT`,
    }));
    const nos = itens.map((it) => {
      const f = el("div", "faixa " + it.cls + (it.faixa ? "" : " linha"));
      const e = el("div", "etiqueta " + it.cls, it.texto);
      if (it.semEtiqueta) e.hidden = true;
      ov.appendChild(f); ov.appendChild(e);
      return { it, f, e };
    });
    const posicionar = () => {
      const alturaUtil = ov.clientHeight;
      const vis = [];
      nos.forEach((n) => {
        const y1 = serie.priceToCoordinate(n.it.alto), y2 = serie.priceToCoordinate(n.it.baixo);
        if (y1 === null || y2 === null || y2 < 0 || y1 > alturaUtil) { n.f.style.display = "none"; n.e.style.display = "none"; return; }
        n.f.style.display = ""; n.f.style.top = y1 + "px"; n.f.style.height = Math.max(n.it.faixa ? 3 : 0, y2 - y1) + "px";
        n.f.classList.toggle("larga", n.it.faixa && (y2 - y1) > 0.2 * alturaUtil);   // faixa muito alta: só contorno, sem pintar o fundo
        vis.push({ n, y: y1 });
      });
      vis.sort((a, b) => a.y - b.y);
      let ultimo = -100;
      vis.forEach(({ n, y }) => {                       // evita etiquetas umas por cima das outras
        if (n.it.semEtiqueta) return;
        let top = Math.max(y - 17, 0);
        if (top < ultimo + 30) top = ultimo + 30;
        if (top > alturaUtil - 16) { n.e.style.display = "none"; return; }
        n.e.style.display = ""; n.e.style.top = top + "px"; ultimo = top;
      });
    };
    posicionar();
    relogioOverlay = setInterval(posicionar, 250);     // acompanha zoom e arraste do gráfico
    const lg = limpar($("g-leg-zonas"));
    if (itens.length) {
      [["res", "rgba(246,70,93,.5)", "resistência histórica"], ["sup", "rgba(14,203,129,.5)", "suporte histórico"],
       ["den", "rgba(240,185,11,.5)", "preço dentro de uma zona"], ["par", "rgba(76,141,255,.8)", "ordens abertas agora (livro)"]].forEach(([k, cor, rot]) => {
        if (!itens.some((i) => i.cls === k)) return;
        const sp = el("span"); const q = el("i"); q.style.background = cor; sp.appendChild(q);
        sp.appendChild(document.createTextNode(rot)); lg.appendChild(sp);
      });
      lg.appendChild(el("span", null, "Faixas fora da área visível do gráfico aparecem na tabela abaixo."));
    }
  }

  // ---------- mini-gráficos abaixo do principal (volume, IFR, gatilhos) ----------
  const PADRAO_VISTA = { vol: true, ifr: true, gat: true, etq: false, zonasTodas: false, cenario: "auto" };
  function lerVista() {
    let v = {};
    try { v = JSON.parse(ler("vistaGrafico") || "{}") || {}; } catch (e) { v = {}; }
    return Object.assign({}, PADRAO_VISTA, v);
  }
  function cenarioEfetivo(r, vista) {
    if (vista.cenario === "compra" || vista.cenario === "venda" || vista.cenario === "ocultar") return vista.cenario;
    const p = r.parecer || {}, pl = r.plano || {};
    if (pl.lado < 0 || p.lado_n < 0) return "venda";
    return "compra";
  }
  function aplicarEtiquetas(on) { $("g-caixa").classList.toggle("sem-etq", !on); }

  function desenharControles(r) {
    const box = limpar($("g-controles"));
    const cenBox = limpar($("g-cenarios"));
    const vista = lerVista();
    aplicarEtiquetas(vista.etq);
    [["vol", "Volume"], ["ifr", "IFR"], ["gat", "Gatilhos"], ["etq", "Etiquetas das zonas"], ["zonasTodas", "Mostrar todas as zonas"]].forEach(([k, rot]) => {
      const b = el("button", "chip-g" + (vista[k] ? " on" : ""), rot);
      b.type = "button"; b.setAttribute("aria-pressed", vista[k] ? "true" : "false");
      b.addEventListener("click", () => {
        const v = lerVista(); v[k] = !v[k]; guardar("vistaGrafico", JSON.stringify(v));
        if (k === "etq") { aplicarEtiquetas(v.etq); b.classList.toggle("on", v.etq); b.setAttribute("aria-pressed", v.etq ? "true" : "false"); return; }
        if (ultimaResposta) desenharGrafico(ultimaResposta);
      });
      box.appendChild(b);
    });

    const ativoCen = cenarioEfetivo(r, vista);
    [["compra", "Cenário Compra"], ["venda", "Cenário Venda"], ["ocultar", "Ocultar Gatilhos"]].forEach(([k, rot]) => {
      const on = ativoCen === k;
      const b = el("button", "chip-cen" + (on ? " on " + k : ""), rot);
      b.type = "button"; b.setAttribute("aria-pressed", on ? "true" : "false");
      b.addEventListener("click", () => {
        const v = lerVista(); v.cenario = k; guardar("vistaGrafico", JSON.stringify(v));
        if (ultimaResposta) desenharGrafico(ultimaResposta);
      });
      cenBox.appendChild(b);
    });
  }

  function novoMini(titulo, dica, altura, intra) {
    const bloco = el("div", "mini");
    const cab = el("div", "mini-cab"); cab.appendChild(el("b", null, titulo)); const info = el("span", "mut", dica); cab.appendChild(info);
    const area = el("div", "mini-area"); area.style.height = altura + "px";
    bloco.appendChild(cab); bloco.appendChild(area); $("g-minis").appendChild(bloco);
    const ch = LightweightCharts.createChart(area, {
      autoSize: true,
      layout: { background: { color: cor("graf-bg") }, textColor: cor("mut"), fontFamily: "system-ui, sans-serif" },
      grid: { vertLines: { color: cor("graf-grade") }, horzLines: { color: cor("graf-grade") } },
      rightPriceScale: { borderColor: cor("borda"), minimumWidth: LARG_ESCALA },
      timeScale: { borderColor: cor("borda"), timeVisible: intra, secondsVisible: false, visible: false },
      crosshair: { mode: 0 },
      localization: { locale: "pt-BR" },
    });
    return { ch, info };
  }

  function desenharMinis(r, principal, velas) {
    minisGraficos.forEach((m) => { try { m.remove(); } catch (e) { /* ignora */ } });
    minisGraficos = [];
    limpar($("g-minis"));
    desenharControles(r);
    const vista = lerVista(), g = r.grafico, intra = r.intervalo !== "1d";
    const todos = g.velas.map((b) => b.time);
    const lista = [];                                           // [{ch, serie, ...}] para sincronizar tempo e cursor
    const ate = (arr) => { const m = new Map(arr.map((x) => [x.time, x])); return todos.map((t) => m.get(t) || { time: t }); };

    if (vista.vol) {
      const { ch, info } = novoMini("Volume", "barra a barra, com média de 10", 110, intra);
      const s = ch.addHistogramSeries({ priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false });
      s.setData(g.velas.map((b) => ({ time: b.time, value: b.volume, color: b.close >= b.open ? "rgba(14,203,129,.55)" : "rgba(246,70,93,.55)" })));
      const m = ch.addLineSeries({ color: "#4c8dff", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      m.setData(ate(g.medias.vma10));
      lista.push({ ch, s });
    }
    if (vista.ifr && g.ifr7 && g.ifr7.length) {
      const { ch, info } = novoMini("IFR (RSI)", "7 períodos (laranja) e 14 (azul); acima de 70 esticado, abaixo de 30 pressionado", 130, intra);
      const s7 = ch.addLineSeries({ color: "#f08a24", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: true });
      s7.setData(ate(g.ifr7));
      const s14 = ch.addLineSeries({ color: "#4c8dff", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      s14.setData(ate(g.ifr14));
      [70, 30].forEach((n) => s7.createPriceLine({ price: n, color: n === 70 ? "#f6465d" : "#0ecb81", lineWidth: 1, lineStyle: 2, axisLabelVisible: false }));
      ch.priceScale("right").applyOptions({ scaleMargins: { top: 0.08, bottom: 0.08 } });
      lista.push({ ch, s: s7 });
    }
    if (vista.gat && g.gatilhos && g.gatilhos.length) {
      const res = g.gatilhos_resumo || {};
      const dica = res.compras + res.vendas
        ? `fechou além da máx./mín. das ${res.janela} barras anteriores: ${res.compras} de compra, ${res.vendas} de venda`
          + (res.medidos ? `; ${res.acertos} de ${res.medidos} andaram a favor em ${res.barras_depois} barras` : "")
        : "nenhum gatilho nas barras mostradas";
      const { ch, info } = novoMini("Gatilhos", dica, 90, intra);
      const s = ch.addHistogramSeries({ priceLineVisible: false, lastValueVisible: false, base: 0 });
      s.setData(g.gatilhos.map((x) => ({ time: x.time, value: x.lado, color: x.lado > 0 ? "#0ecb81" : x.lado < 0 ? "#f6465d" : "rgba(0,0,0,0)" })));
      ch.priceScale("right").applyOptions({ scaleMargins: { top: 0.15, bottom: 0.15 } });
      ch.applyOptions({ localization: { priceFormatter: (x) => (x > 0.5 ? "compra" : x < -0.5 ? "venda" : "") } });
      lista.push({ ch, s, gat: true });
    }

    // tempo sincronizado (zoom/arraste em qualquer gráfico move todos) e cursor acompanhando
    const todosCh = [{ ch: principal, s: velas }].concat(lista);
    todosCh.forEach((x) => { if (x.ch !== principal) minisGraficos.push(x.ch); });
    let preso = false;
    const aTempo = (origem) => (faixa) => {
      if (preso || !faixa) return;
      preso = true;
      todosCh.forEach((x) => { if (x.ch !== origem) { try { x.ch.timeScale().setVisibleLogicalRange(faixa); } catch (e) { /* ignora */ } } });
      preso = false;
    };
    const aCursor = (origem) => (param) => {
      todosCh.forEach((x) => {
        if (x.ch === origem) return;
        try { if (param.time) x.ch.setCrosshairPosition(NaN, param.time, x.s); else x.ch.clearCrosshairPosition(); } catch (e) { /* ignora */ }
      });
    };
    todosCh.forEach((x) => {
      x.ch.timeScale().subscribeVisibleLogicalRangeChange(aTempo(x.ch));
      x.ch.subscribeCrosshairMove(aCursor(x.ch));
    });
    if (lista.length) {
      const f = principal.timeScale().getVisibleLogicalRange();
      if (f) lista.forEach((x) => x.ch.timeScale().setVisibleLogicalRange(f));
    }
    // o eixo de tempo aparece no último gráfico visível; o principal esconde o seu quando há mini abaixo
    principal.applyOptions({ timeScale: { visible: lista.length === 0 } });
    if (lista.length) lista[lista.length - 1].ch.applyOptions({ timeScale: { visible: true } });
  }

  function desenharLeituraRapida(r, cen) {
    const box = limpar($("g-leitura"));
    if (!box) return;
    box.hidden = false;
    box.appendChild(el("div", "leitura-tit", "Leitura Rápida do Mercado"));
    const grade = el("div", "leitura-grade");

    const g = r.grafico || {}, medias = g.medias || {}, v = r.visao || {}, p = r.plano || {};
    const ultMa = (k) => (medias[k] && medias[k].length ? medias[k][medias[k].length - 1].value : null);
    const m7 = ultMa("ma7"), m25 = ultMa("ma25"), m99 = ultMa("ma99");

    // 1. Tendência das médias
    let txtMedias = "Médias móveis em consolidação ou sem alinhamento claro.";
    if (m7 && m25 && m99) {
      if (r.preco > m7 && m7 > m25 && m25 > m99) {
        txtMedias = "Tendência de alta alinhada: preço acima da MA(7), MA(25) e MA(99). Compradores no controle.";
      } else if (r.preco < m7 && m7 < m25 && m25 < m99) {
        txtMedias = "Tendência de baixa alinhada: preço abaixo da MA(7), MA(25) e MA(99). Vendedores no controle.";
      } else if (r.preco > m25) {
        txtMedias = "Viés positivo no curto prazo (preço acima da MA25), mas sem alinhamento completo das 3 médias.";
      } else {
        txtMedias = "Viés pressionado no curto prazo (preço abaixo da MA25), exigindo cautela antes de novas entradas.";
      }
    }

    // 2. Distância até o gatilho
    let txtGatilho = "Gatilhos ocultados no gráfico. Escolha Cenário Compra ou Cenário Venda para ver os níveis.";
    if (cen === "compra") {
      if (v.nivel_compra) {
        const dist = (v.nivel_compra / r.preco - 1) * 100;
        txtGatilho = dist > 0
          ? `Gatilho de compra em ${num(v.nivel_compra)} (falta +${num(dist, 2)}% para romper a máxima recente).`
          : `Preço (${num(r.preco)}) já acima ou muito próximo do gatilho de compra (${num(v.nivel_compra)}).`;
      } else {
        txtGatilho = "Nenhum gatilho de compra imediato definido para este intervalo.";
      }
    } else if (cen === "venda") {
      if (v.nivel_venda) {
        const dist = (1 - v.nivel_venda / r.preco) * 100;
        txtGatilho = dist > 0
          ? `Gatilho de venda em ${num(v.nivel_venda)} (falta -${num(dist, 2)}% para perder a mínima recente).`
          : `Preço (${num(r.preco)}) já abaixo ou muito próximo do gatilho de venda (${num(v.nivel_venda)}).`;
      } else {
        txtGatilho = "Nenhum gatilho de venda imediato definido para este intervalo.";
      }
    }

    // 3. Relação Risco / Retorno
    let txtRisco = "Sem plano ativo de stop/alvo neste cenário (aguarde definição ou confirmação do sinal).";
    if (p.qtd && p.entrada && p.stop && p.alvo) {
      const risco = Math.abs(p.entrada - p.stop);
      const retorno = Math.abs(p.alvo - p.entrada);
      const rr = risco > 0 ? retorno / risco : 0;
      const ladoTxt = p.lado > 0 ? "Compra" : "Venda";
      txtRisco = `${ladoTxt}: risco até o stop de ${num(risco)} vs. alvo de ${num(retorno)} (relação 1 : ${num(rr, 1)}).`;
    }

    // 4. O que observar
    const alertas = r.alertas_zonas || [];
    const txtObs = alertas.length
      ? alertas[0] + " Confirme qualquer rompimento apenas após o fechamento do candle."
      : "Acompanhe o volume no rompimento e aguarde o fechamento da barra para confirmar o movimento.";

    [
      ["Tendência das médias", txtMedias],
      ["Distância até o gatilho", txtGatilho],
      ["Relação Risco / Retorno", txtRisco],
      ["O que observar agora", txtObs],
    ].forEach(([tit, desc]) => {
      const it = el("div", "leitura-item");
      it.appendChild(el("b", null, tit));
      it.appendChild(document.createTextNode(desc));
      grade.appendChild(it);
    });
    box.appendChild(grade);
  }

  // ---------- gráfico (candles + médias da Binance) ----------
  function desenharGrafico(r) {
    const caixa = $("grafico");
    limpar(caixa);
    if (grafico) { try { grafico.remove(); } catch (e) { /* ignora */ } grafico = null; }
    if (typeof LightweightCharts === "undefined") { caixa.appendChild(el("p", "nota", "Biblioteca do gráfico não carregou.")); return; }
    const L = LightweightCharts;
    const intra = r.intervalo !== "1d";
    const ch = L.createChart(caixa, {
      autoSize: true,
      layout: { background: { color: cor("graf-bg") }, textColor: cor("mut"), fontFamily: "system-ui, sans-serif" },
      grid: { vertLines: { color: cor("graf-grade") }, horzLines: { color: cor("graf-grade") } },
      rightPriceScale: { borderColor: cor("borda"), minimumWidth: LARG_ESCALA, scaleMargins: { top: 0.16, bottom: 0.12 } },
      timeScale: { borderColor: cor("borda"), timeVisible: intra, secondsVisible: false, rightOffset: 4 },
      crosshair: { mode: 0 },
      localization: { locale: "pt-BR", priceFormatter: (p) => num(p) },
    });
    grafico = ch;
    const velas = ch.addCandlestickSeries({
      upColor: "#0ecb81", downColor: "#f6465d", borderUpColor: "#0ecb81", borderDownColor: "#f6465d",
      wickUpColor: "#0ecb81", wickDownColor: "#f6465d",
    });
    const g = r.grafico;
    velas.setData(g.velas.map((v) => ({ time: v.time, open: v.open, high: v.high, low: v.low, close: v.close })));
    const linhas = {};
    [["ma7", "MA(7)"], ["ma25", "MA(25)"], ["ma99", "MA(99)"]].forEach(([k]) => {
      const s = ch.addLineSeries({ color: COR_MA[k], lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      s.setData(g.medias[k]); linhas[k] = s;
    });

    const vista = lerVista();
    const cen = cenarioEfetivo(r, vista);
    const v = r.visao || {};
    const ref = (preco, corLinha, rot) => velas.createPriceLine({ price: preco, color: corLinha, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: rot });
    const p = r.plano || {};
    if (cen === "compra") {
      if (v.nivel_compra) ref(v.nivel_compra, "#0ecb81", "gatilho compra");
      if (p.qtd && p.lado > 0) { ref(p.stop, "#f6465d", "stop"); ref(p.alvo, "#0ecb81", "alvo"); }
    } else if (cen === "venda") {
      if (v.nivel_venda) ref(v.nivel_venda, "#f6465d", "gatilho venda");
      if (p.qtd && p.lado < 0) { ref(p.stop, "#f6465d", "stop"); ref(p.alvo, "#0ecb81", "alvo"); }
    }

    const ult = g.velas[g.velas.length - 1];
    velas.setMarkers([{ time: ult.time, position: "aboveBar", color: "#f0b90b", shape: "arrowDown", text: "análise" }]);
    ch.timeScale().fitContent();
    desenharOverlay(r, velas, caixa);
    desenharMinis(r, ch, velas);
    desenharLeituraRapida(r, cen);

    $("g-sub").textContent = `(${r.intervalo_nome}, horário de Brasília, ${g.velas.length} barras até o momento analisado)`;
    const leg = limpar($("g-legenda"));
    const rowOhlc = el("div", "hud-ohlc");
    const rowMas = el("div", "hud-mas");
    leg.appendChild(rowOhlc);
    leg.appendChild(rowMas);

    const mostrar = (b) => {
      limpar(rowOhlc);
      const varPct = b.open ? (b.close / b.open - 1) * 100 : 0;
      const clsVar = varPct >= 0 ? "hud-var up" : "hud-var dn";
      [["Abertura", num(b.open)], ["Máxima", num(b.high)], ["Mínima", num(b.low)], ["Fechamento", num(b.close)]].forEach(([rot, val]) => {
        const sp = el("span"); sp.appendChild(el("b", null, rot + ": ")); sp.appendChild(document.createTextNode(val)); rowOhlc.appendChild(sp);
      });
      rowOhlc.appendChild(el("span", clsVar, `${varPct >= 0 ? "+" : ""}${num(varPct, 2)}%`));
    };

    const porTempo = new Map(g.velas.map((b) => [b.time, b]));
    const masPorTempo = {};
    ["ma7", "ma25", "ma99"].forEach((k) => { masPorTempo[k] = new Map((g.medias[k] || []).map((m) => [m.time, m.value])); });

    mostrar(ult);
    [["ma7", "MA(7)"], ["ma25", "MA(25)"], ["ma99", "MA(99)"]].forEach(([k, rot]) => {
      const s = el("span"); const pt = el("i", "pt"); pt.style.background = COR_MA[k];
      s.appendChild(pt);
      const ultimo = g.medias[k].length ? g.medias[k][g.medias[k].length - 1].value : null;
      s.appendChild(document.createTextNode(`${rot}: ${num(ultimo)}`));
      s.id = "leg-" + k; rowMas.appendChild(s);
    });

    ch.subscribeCrosshairMove((param) => {
      const b = param.time ? porTempo.get(param.time) : ult;
      if (b) mostrar(b);
      [["ma7", "MA(7)"], ["ma25", "MA(25)"], ["ma99", "MA(99)"]].forEach(([k, rot]) => {
        const dado = param.seriesData && param.seriesData.get(linhas[k]);
        const val = dado ? dado.value : (param.time && masPorTempo[k].has(param.time) ? masPorTempo[k].get(param.time) : (g.medias[k].length ? g.medias[k][g.medias[k].length - 1].value : null));
        const e = $("leg-" + k);
        if (e && e.lastChild) e.lastChild.textContent = `${rot}: ${num(val)}`;
      });
    });
  }

  // ---------- baixar relatório ----------
  function baixar() {
    if (!ultimaResposta) return;
    const r = ultimaResposta;
    const linhas = r.cabecalho.slice();
    r.secoes.forEach((s, i) => { const n = `${i + 1}. ${s.titulo}`; linhas.push("", n, "-".repeat(n.length), ...s.linhas); });
    const blob = new Blob([linhas.join("\n")], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = `${r.ticker}_${r.intervalo}.txt`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }


  // ======================================================================
  // DIÁRIO DE OPERAÇÕES (só desenha; o cálculo é do servidor, em diario.py)
  // ======================================================================
  let diarioOps = [];
  let ultimasStats = null;
  let snapshotAtual = null;

  async function api(rota, corpo) {
    const opc = corpo === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) };
    const resp = await fetch(rota, opc);
    let dados = {};
    try { dados = await resp.json(); } catch (e) { /* resposta sem JSON */ }
    if (!resp.ok) throw new Error(dados.erro || "Erro " + resp.status);
    return dados;
  }

  function msgDiario(texto, erro) {
    const m = $("d-msg");
    m.textContent = texto || ""; m.className = "dia-msg" + (erro ? " erro" : ""); m.hidden = !texto;
  }

  function trocarAba(qual) {
    const dia = qual === "diario";
    $("aba-analise").hidden = dia; $("aba-diario").hidden = !dia;
    [["t-analise", !dia], ["t-diario", dia]].forEach(([id, on]) => {
      $(id).classList.toggle("on", on); $(id).setAttribute("aria-selected", on ? "true" : "false");
    });
    if (dia) carregarDiario();
  }

  async function carregarDiario() {
    try { aplicarDiario(await api("/api/diario")); }
    catch (e) { msgDiario("Não consegui abrir o diário: " + e.message, true); }
  }

  function aplicarDiario(d) {
    diarioOps = d.operacoes || [];
    ultimasStats = d.estatisticas;
    $("t-diario-n").textContent = diarioOps.length ? String(diarioOps.length) : "";
    desenharStats(d.estatisticas);
    desenharParecerDiario(d.estatisticas);
    desenharCurva(d.estatisticas);
    desenharLista();
  }

  function registrarDaAnalise() {
    const r = ultimaResposta;
    if (!r) return;
    const p = r.parecer || {}, p0 = r.plano || {}, v = r.visao || {};
    $("d-ticker").value = r.ticker;
    $("d-inter").value = r.intervalo || "";
    const lado = p0.lado ? (p0.lado > 0 ? "compra" : "venda") : (p.lado_n < 0 ? "venda" : "compra");
    $("d-lado").value = lado;
    $("d-ent").value = r.preco;
    $("d-stop").value = p0.stop || "";
    $("d-alvo").value = p0.alvo || "";
    $("d-qtd").value = p0.qtd || "";
    $("d-data").value = ""; $("d-notas").value = "";
    snapshotAtual = {
      parecer_lado: p.lado, parecer_confianca: p.confianca, indice: r.indice,
      gatilhos_alta: v.gatilhos_alta || 0, gatilhos_baixa: v.gatilhos_baixa || 0,
      perto_de_zona: !!(r.alertas_zonas && r.alertas_zonas.length),
    };
    $("d-origem").textContent = `· parecer na hora: ${p.lado} (confiança ${p.confianca}). Confira entrada, stop e alvo antes de registrar.`;
    msgDiario("");
    trocarAba("diario");
    $("d-ent").focus();
  }

  async function salvarNova(ev) {
    ev.preventDefault();
    const corpo = {
      ticker: $("d-ticker").value, lado: $("d-lado").value, intervalo: $("d-inter").value,
      entrada: $("d-ent").value, stop: $("d-stop").value, alvo: $("d-alvo").value, qtd: $("d-qtd").value,
      custo_pct: $("d-custo").value, data_entrada: $("d-data").value, notas: $("d-notas").value,
      nome: escolhido && escolhido.ticker === $("d-ticker").value.trim().toUpperCase() ? escolhido.nome : "",
      snapshot: snapshotAtual,
    };
    const b = $("d-salvar"); b.disabled = true;
    try {
      aplicarDiario(await api("/api/diario/nova", corpo));
      msgDiario("Operação registrada como aberta. Quando sair, feche-a na lista abaixo.");
      ["d-ent", "d-stop", "d-alvo", "d-qtd", "d-notas", "d-data"].forEach((i) => { $(i).value = ""; });
      snapshotAtual = null; $("d-origem").textContent = "";
    } catch (e) { msgDiario(e.message, true); }
    finally { b.disabled = false; }
  }

  function kpi(rot, val, cls) {
    const d = el("div", "dia-kpi");
    d.appendChild(el("small", null, rot)); d.appendChild(el("b", cls || "", val));
    return d;
  }
  const fR = (x) => x === null || x === undefined ? "n/d" : (x > 0 ? "+" : "") + num(x, 2) + "R";
  const cR = (x) => x > 0 ? "v" : x < 0 ? "r" : "";

  function desenharStats(e) {
    const c = limpar($("d-stats"));
    titulo(c, "Seus números");
    const n = e.fechadas, alvo = e.min_amostra;
    const prog = el("div", "dia-prog"); const bar = el("i"); bar.style.width = Math.min(100, n / alvo * 100) + "%"; prog.appendChild(bar);
    c.appendChild(el("div", null, `${n} de ${alvo} operações fechadas (mínimo para a taxa de acerto dizer algo) · ${e.abertas} aberta(s)`));
    c.appendChild(prog);
    if (!n) { c.appendChild(el("p", "nota", "Ainda não há operações fechadas. Registre as do treino e feche cada uma ao sair.")); return; }
    const k = el("div", "dia-kpis");
    k.appendChild(kpi("Taxa de acerto", pct(e.taxa, 0)));
    k.appendChild(kpi("Intervalo de confiança 95%", `${pct(e.ic[0], 0)} a ${pct(e.ic[1], 0)}`));
    k.appendChild(kpi("R médio por operação", fR(e.r_medio), cR(e.r_medio)));
    k.appendChild(kpi("R total", fR(e.r_total), cR(e.r_total)));
    k.appendChild(kpi("Fator de lucro", e.fator_lucro === null ? "n/d" : num(e.fator_lucro, 2)));
    k.appendChild(kpi("Maior sequência de perdas", String(e.maior_sequencia_perdas)));
    k.appendChild(kpi("Maior queda (em R)", "-" + num(e.maior_queda_r, 2) + "R", e.maior_queda_r > 0 ? "r" : ""));
    k.appendChild(kpi("Resultado em valor", num(e.pnl_total, 2), cR(e.pnl_total)));
    c.appendChild(k);
    c.appendChild(el("p", "nota", n < alvo
      ? `Amostra pequena (${n}). Com poucas operações a taxa de acerto oscila muito: veja o intervalo de confiança, ele é largo. Não tire conclusões antes de ${alvo}.`
      : "O R médio é o número que importa: positivo e estável por dezenas de operações, já descontando custos. Taxa de acerto sozinha engana (muitos ganhos pequenos e poucas perdas grandes dão taxa alta e R negativo)."));
  }

  function desenharParecerDiario(e) {
    const c = limpar($("d-parecer"));
    titulo(c, "O parecer ajudou?");
    const p = e.parecer || {};
    if (!e.fechadas) { c.appendChild(el("p", "nota", "Aparece quando houver operações fechadas registradas a partir de uma análise.")); return; }
    const t = el("table", "tab");
    const th = el("tr"); ["Quando você operou", "Ops", "Acerto", "R médio"].forEach((x, i) => th.appendChild(el("th", i ? "n" : "", x)));
    t.appendChild(th);
    const lin = (rot, g) => {
      const tr = el("tr"); tr.appendChild(el("td", null, rot));
      tr.appendChild(el("td", "n", String(g.n)));
      tr.appendChild(el("td", "n", g.taxa === null ? "-" : pct(g.taxa, 0)));
      tr.appendChild(el("td", "n " + (g.r_medio === null ? "" : cR(g.r_medio)), g.r_medio === null ? "-" : fR(g.r_medio)));
      t.appendChild(tr);
    };
    lin("A favor do parecer", p.a_favor); lin("Contra o parecer", p.contra);
    lin("Parecer dizia AGUARDAR", p.aguardar); lin("Sem parecer registrado", p.sem_parecer);
    ["ALTA", "MÉDIA", "BAIXA"].forEach((nv) => lin("  a favor, confiança " + nv, p.por_confianca[nv]));
    const rol = el("div", "rolagem"); rol.appendChild(t); c.appendChild(rol);
    if (p.direcao_total) c.appendChild(el("p", "nota", `Direção: em ${p.direcao_acertou} de ${p.direcao_total} operações o preço de saída ficou do lado que o parecer apontava (compara só entrada e saída, sem olhar stop).`));
    c.appendChild(el("p", "nota", "Com poucas operações em cada linha, as diferenças são ruído. Só vale comparar quando cada grupo tiver dezenas."));
  }

  function svgEl(tag, attrs) {
    const s = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(attrs || {}).forEach((k) => s.setAttribute(k, attrs[k]));
    return s;
  }

  function desenharCurva(e) {
    const c = limpar($("d-curva")); c.classList.add("dia-curva");
    titulo(c, "Curva de resultado (R acumulado)");
    const pts = e.curva || [];
    if (pts.length < 2) { c.appendChild(el("p", "nota", "Precisa de pelo menos 2 operações fechadas.")); return; }
    const W = 520, H = 220, m = { l: 44, r: 10, t: 10, b: 22 };
    const ys = [0].concat(pts.map((p) => p.r_acum));
    let lo = Math.min(...ys), hi = Math.max(...ys); if (hi === lo) { hi += 1; lo -= 1; }
    const X = (i) => m.l + (i / (pts.length - 1)) * (W - m.l - m.r);
    const Y = (v) => m.t + (1 - (v - lo) / (hi - lo)) * (H - m.t - m.b);
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Curva de R acumulado" });
    svg.appendChild(svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(0), y2: Y(0), stroke: cor("neutro"), "stroke-dasharray": "4 4" }));
    [lo, 0, hi].forEach((v) => { const t = svgEl("text", { x: m.l - 6, y: Y(v) + 4, "text-anchor": "end", fill: cor("mut"), "font-size": "11" }); t.textContent = num(v, 1); svg.appendChild(t); });
    const ultimo = pts[pts.length - 1].r_acum;
    svg.appendChild(svgEl("polyline", { points: pts.map((p, i) => `${X(i).toFixed(1)},${Y(p.r_acum).toFixed(1)}`).join(" "), fill: "none", stroke: ultimo >= 0 ? "#0ecb81" : "#f6465d", "stroke-width": "2" }));
    const tx = svgEl("text", { x: W - m.r, y: H - 6, "text-anchor": "end", fill: cor("mut"), "font-size": "11" }); tx.textContent = `operação 1 a ${pts.length}`; svg.appendChild(tx);
    c.appendChild(svg);
    c.appendChild(el("p", "nota", "Linha subindo de forma estável = método funcionando. Linha em zigue-zague sem direção, ou caindo, é o sinal para revisar antes de pensar em dinheiro real."));
  }

  function fmtData(s) { return s ? s.replace("T", " ").slice(5) : ""; }

  function desenharLista() {
    const c = limpar($("d-lista"));
    const topo = el("div", "dia-topo"); topo.appendChild(el("div", "card-tit", "Operações"));
    const exp = el("button", "botao-sec", "Exportar CSV"); exp.type = "button"; exp.addEventListener("click", exportarCsv);
    exp.disabled = !diarioOps.length; topo.appendChild(exp); c.appendChild(topo);
    if (!diarioOps.length) { c.appendChild(el("p", "nota", "Nenhuma operação registrada ainda.")); return; }
    const t = el("table", "tab");
    const th = el("tr");
    ["Entrada", "Ativo", "Lado", "Preço", "Stop", "Alvo", "Parecer", "Status", "Resultado", ""].forEach((x) => th.appendChild(el("th", null, x)));
    t.appendChild(th);
    diarioOps.forEach((o) => {
      const tr = el("tr");
      tr.appendChild(el("td", null, fmtData(o.data_entrada)));
      tr.appendChild(el("td", null, o.ticker + (o.intervalo ? " · " + o.intervalo : "")));
      tr.appendChild(el("td", o.lado === "compra" ? "v" : "r", o.lado === "compra" ? "▲ Compra" : "▼ Venda"));
      tr.appendChild(el("td", "n", num(o.entrada)));
      tr.appendChild(el("td", "n", num(o.stop)));
      tr.appendChild(el("td", "n", o.alvo ? num(o.alvo) : "-"));
      const s = o.snapshot || {};
      tr.appendChild(el("td", null, s.parecer_lado ? s.parecer_lado + (s.parecer_confianca ? " (" + s.parecer_confianca + ")" : "") : "-"));
      if (o.status === "fechada") {
        tr.appendChild(el("td", null, "Fechada " + (o.motivo || "")));
        tr.appendChild(el("td", "n " + cR(o.resultado.r), `${fR(o.resultado.r)} · ${num(o.resultado.pct_liq, 2)}%`));
      } else {
        tr.appendChild(el("td", null, "Aberta")); tr.appendChild(el("td", "n", "-"));
      }
      const ac = el("td"); const caixa = el("div", "dia-acoes");
      if (o.status === "aberta") {
        const bf = el("button", "botao-mini", "Fechar"); bf.type = "button";
        bf.addEventListener("click", () => abrirFechar(caixa, o));
        caixa.appendChild(bf);
      }
      const bx = el("button", "botao-mini perigo", "Apagar"); bx.type = "button";
      bx.addEventListener("click", async () => {
        if (!window.confirm("Apagar esta operação do diário? Não dá para desfazer.")) return;
        try { aplicarDiario(await api("/api/diario/apagar", { id: o.id })); } catch (e) { msgDiario(e.message, true); }
      });
      caixa.appendChild(bx); ac.appendChild(caixa); tr.appendChild(ac); t.appendChild(tr);
      if (o.notas) {
        const tn = el("tr"); const td = el("td", "mut", "Nota: " + o.notas); td.colSpan = 10; tn.appendChild(td); t.appendChild(tn);
      }
    });
    const rol = el("div", "rolagem"); rol.appendChild(t); c.appendChild(rol);
  }

  function abrirFechar(caixa, o) {
    limpar(caixa);
    const preco = el("input"); preco.type = "number"; preco.step = "any"; preco.min = "0"; preco.placeholder = "preço saída";
    preco.setAttribute("aria-label", "Preço de saída");
    const mot = el("select"); mot.setAttribute("aria-label", "Motivo da saída");
    [["manual", "manual"], ["alvo", "alvo"], ["stop", "stop"]].forEach(([v, t]) => { const op = el("option", null, t); op.value = v; mot.appendChild(op); });
    mot.addEventListener("change", () => { if (mot.value === "alvo" && o.alvo) preco.value = o.alvo; if (mot.value === "stop") preco.value = o.stop; });
    const ok = el("button", "botao-mini", "Confirmar"); ok.type = "button";
    const nao = el("button", "botao-mini", "Cancelar"); nao.type = "button";
    nao.addEventListener("click", desenharLista);
    ok.addEventListener("click", async () => {
      try { aplicarDiario(await api("/api/diario/fechar", { id: o.id, saida: preco.value, motivo: mot.value })); msgDiario(""); }
      catch (e) { msgDiario(e.message, true); }
    });
    [preco, mot, ok, nao].forEach((x) => caixa.appendChild(x));
    preco.focus();
  }

  function exportarCsv() {
    const cel = (v) => { let s = v === null || v === undefined ? "" : String(v); if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; return '"' + s.replace(/"/g, '""') + '"'; };
    const cab = ["entrada_em", "ticker", "intervalo", "lado", "entrada", "stop", "alvo", "qtd", "custo_pct", "saida", "saida_em", "motivo",
                 "pct_liq", "R", "pnl", "parecer", "confianca", "notas"];
    const linhas = [cab.join(";")];
    diarioOps.forEach((o) => {
      const s = o.snapshot || {}, r = o.resultado || {};
      linhas.push([o.data_entrada, o.ticker, o.intervalo, o.lado, o.entrada, o.stop, o.alvo, o.qtd, o.custo_pct, o.saida, o.data_saida, o.motivo,
                   r.pct_liq, r.r, r.pnl, s.parecer_lado, s.parecer_confianca, o.notas].map(cel).join(";"));
    });
    const blob = new Blob(["﻿" + linhas.join("\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "diario_operacoes.csv";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  // ======================================================================
  // PAINEL INTERATIVO: lista de tópicos à esquerda, gráfico do tópico à direita.
  // Só desenha o que o servidor já calculou. Os cartões detalhados continuam abaixo.
  // ======================================================================
  const NS_SVG = "http://www.w3.org/2000/svg";
  let painelSel = "visao";
  let painelItens = [];
  let painelRel = null;

  function sv(tag, attrs, cls) {
    const s = document.createElementNS(NS_SVG, tag);
    if (cls) s.setAttribute("class", cls);
    Object.keys(attrs || {}).forEach((k) => s.setAttribute(k, attrs[k]));
    return s;
  }
  function dica(no, texto) { no.setAttribute("data-tip", texto); return no; }
  const cVoto = (v) => (v === null || v === undefined ? "nd" : v > 0 ? "alta" : v < 0 ? "baixa" : "zero");
  const sgn = (x) => (x > 0 ? 1 : x < 0 ? -1 : 0);
  const textoVoto = (v) => (v === null || v === undefined ? "sem dado" : v > 0 ? "aponta alta" : v < 0 ? "aponta baixa" : "neutro");

  function pontos(votos) {                              // bolinhas coloridas, como as notas do MSN
    const s = el("span", "pts");
    votos.slice(0, 8).forEach((v) => s.appendChild(el("i", "pt-" + cVoto(v))));
    return s;
  }
  function crescer(no, prop, alvo) {                    // anima de 0 até o valor final
    no.style[prop] = "0";
    requestAnimationFrame(() => requestAnimationFrame(() => { no.style[prop] = alvo; }));
  }
  function subtit(txt) { return el("div", "sub-tit", txt); }
  function nota(txt) { return el("p", "nota", txt); }

  // barra empilhada: partes = [{pct, cls, tip}]
  function empilhada(partes) {
    const b = el("div", "emp");
    partes.forEach((p) => {
      const i = el("i", "emp-" + p.cls); dica(i, p.tip);
      b.appendChild(i); crescer(i, "width", Math.max(0, p.pct) + "%");
    });
    return b;
  }

  // barras divergentes (esquerda = baixa, direita = alta)
  function divergentes(itens) {
    const box = el("div", "dv");
    const cab = el("div", "dv-cab"); cab.appendChild(el("span", null, "← baixa")); cab.appendChild(el("span", null, "alta →"));
    box.appendChild(cab);
    itens.forEach((it) => {
      const l = el("div", "dv-linha"); dica(l, `${it.nome}: ${it.texto || textoVoto(it.voto)}`);
      l.appendChild(el("span", "dv-nome", it.nome));
      const tr = el("span", "dv-trilho"); tr.appendChild(el("u", "dv-centro"));
      if (it.voto === null || it.voto === undefined) tr.appendChild(el("em", "dv-nd", "sem dado"));
      else if (it.voto === 0) tr.appendChild(el("b", "dv-zero"));
      else { const b = el("i", "dv-bar " + (it.voto > 0 ? "alta" : "baixa")); tr.appendChild(b); crescer(b, "width", "50%"); }
      l.appendChild(tr); box.appendChild(l);
    });
    return box;
  }

  // medidor em 5 faixas (como o do MSN); o ponteiro anima até o valor
  function medidorFaixas(valor, rotulo) {
    const svg = sv("svg", { viewBox: "-50 -5 360 160", role: "img", "aria-label": `Medidor de tendência: ${rotulo}, ${num(valor, 0)} de -100 a +100` }, "p-gauge");
    const segs = [[-100, -60, "baixa", "Baixa forte"], [-60, -20, "baixa", "Baixa"], [-20, 20, "zero", "Neutro"], [20, 60, "alta", "Alta"], [60, 100, "alta", "Alta forte"]];
    const v = Math.max(-100, Math.min(100, valor));
    segs.forEach(([a, b, cls, nome], i) => {
      const ativo = v >= a && (v < b || (b === 100 && v <= 100));
      const forte = i === 0 || i === 4;
      const p = sv("path", { d: arco(130, 125, 100, a + 1.2, b - 1.2) }, `seg c-${cls}${forte ? " forte" : ""}${ativo ? " ativo" : ""}`);
      dica(p, `${nome} (${a} a ${b})`); svg.appendChild(p);
      const m = (a + b) / 2, ang = Math.PI * (1 - (m + 100) / 200);
      const x = 130 + 118 * Math.cos(ang), y = 125 - 118 * Math.sin(ang);
      const t = sv("text", { x: x.toFixed(1), y: (y + 3).toFixed(1), "text-anchor": m < -10 ? "end" : m > 10 ? "start" : "middle" }, "sv-rot" + (ativo ? " ativo" : ""));
      t.textContent = nome; svg.appendChild(t);
    });
    const ag = sv("line", { x1: 130, y1: 125, x2: 130, y2: 46 }, "agulha");
    ag.style.transform = "rotate(-90deg)";
    svg.appendChild(ag);
    svg.appendChild(sv("circle", { cx: 130, cy: 125, r: 7 }, "hub"));
    requestAnimationFrame(() => requestAnimationFrame(() => { ag.style.transform = `rotate(${(v / 100 * 90).toFixed(1)}deg)`; }));
    return svg;
  }

  // rosquinha compra x venda
  function rosquinha(pct, tit, rotA, rotB) {
    const C = 2 * Math.PI * 46;
    const caixa = el("div", "ros");
    const svg = sv("svg", { viewBox: "0 0 120 120", role: "img", "aria-label": `${tit}: ${rotA} ${pct}%, ${rotB} ${100 - pct}%` });
    svg.appendChild(sv("circle", { cx: 60, cy: 60, r: 46 }, "ros-fundo"));
    const arcoV = sv("circle", { cx: 60, cy: 60, r: 46, transform: "rotate(-90 60 60)" }, "ros-valor");
    arcoV.style.strokeDasharray = `0 ${C}`;
    dica(arcoV, `${tit}: ${rotA} ${pct}% · ${rotB} ${100 - pct}%`);
    svg.appendChild(arcoV);
    const t = sv("text", { x: 60, y: 66, "text-anchor": "middle" }, "ros-num"); t.textContent = pct + "%"; svg.appendChild(t);
    requestAnimationFrame(() => requestAnimationFrame(() => { arcoV.style.strokeDasharray = `${(pct / 100 * C).toFixed(1)} ${C}`; }));
    caixa.appendChild(svg);
    caixa.appendChild(el("div", "ros-tit", tit));
    const l = el("div", "ros-leg"); l.appendChild(el("span", "v", `${rotA} ${pct}%`)); l.appendChild(el("span", "r", `${rotB} ${100 - pct}%`)); caixa.appendChild(l);
    return caixa;
  }

  // régua horizontal de preços: marcas = [{valor, rot, cls}], faixas = [{de, ate, cls}]
  function regua(marcas, faixas, preco) {
    const W = 560, H = 96, m = 24;
    const vals = marcas.map((x) => x.valor).concat([preco]);
    let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * 0.12 || 1; lo -= pad; hi += pad;
    const X = (v) => m + ((v - lo) / (hi - lo)) * (W - 2 * m);
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Régua de preços" }, "p-regua");
    svg.appendChild(sv("line", { x1: m, x2: W - m, y1: 50, y2: 50 }, "reg-base"));
    faixas.forEach((f) => {
      const x1 = X(Math.min(f.de, f.ate)), x2 = X(Math.max(f.de, f.ate));
      const rc = sv("rect", { x: x1.toFixed(1), y: 42, height: 16, rx: 4 }, "reg-faixa " + f.cls);
      rc.setAttribute("width", "0"); dica(rc, f.tip || ""); svg.appendChild(rc);
      requestAnimationFrame(() => requestAnimationFrame(() => rc.setAttribute("width", (x2 - x1).toFixed(1))));
    });
    marcas.forEach((k, i) => {
      const x = X(k.valor);
      svg.appendChild(sv("line", { x1: x.toFixed(1), x2: x.toFixed(1), y1: 36, y2: 64 }, "reg-marca " + k.cls));
      const t = sv("text", { x: x.toFixed(1), y: i % 2 ? 84 : 28, "text-anchor": "middle" }, "sv-txt " + k.cls); t.textContent = `${k.rot} ${num(k.valor)}`; svg.appendChild(t);
    });
    const xp = X(preco);
    svg.appendChild(sv("path", { d: `M ${xp - 6} 10 L ${xp + 6} 10 L ${xp} 20 Z` }, "reg-preco"));
    const tp = sv("text", { x: xp.toFixed(1), y: 8, "text-anchor": "middle" }, "sv-txt forte"); tp.textContent = "preço " + num(preco); svg.appendChild(tp);
    return svg;
  }

  // ---------- conteúdo de cada tópico ----------
  function pVisao(r) {
    const d = el("div", "p-conteudo");
    const topo = el("div", "p-duas");
    const g = el("div", "p-gauge-caixa");
    g.appendChild(medidorFaixas(r.indice, r.indice_rotulo));
    g.appendChild(el("div", "p-grande " + sinal(r.indice), r.indice_rotulo));
    g.appendChild(el("div", "mut", `Índice de tendência ${num(r.indice, 0)} (de -100 a +100)`));
    const p = r.parecer;
    g.appendChild(el("div", "p-pill " + (p.lado_n > 0 ? "alta" : p.lado_n < 0 ? "baixa" : "zero"), `Parecer: ${p.lado} · confiança ${p.confianca}`));
    topo.appendChild(g);
    const f = el("div");
    f.appendChild(subtit("O que pesou no parecer"));
    f.appendChild(divergentes((p.fatores || []).map(([nome, voto]) => ({ nome, voto }))));
    topo.appendChild(f); d.appendChild(topo);
    d.appendChild(subtit("Placar dos 14 indicadores"));
    d.appendChild(empilhada([
      { pct: r.baixa * 100, cls: "baixa", tip: `Baixa ${pct(r.baixa)}` },
      { pct: r.neutra * 100, cls: "zero", tip: `Neutra ${pct(r.neutra)}` },
      { pct: r.alta * 100, cls: "alta", tip: `Alta ${pct(r.alta)}` }]));
    const leg = el("div", "emp-leg");
    leg.appendChild(el("span", "r", `▼ baixa ${pct(r.baixa)}`)); leg.appendChild(el("span", null, `＝ neutra ${pct(r.neutra)}`)); leg.appendChild(el("span", "v", `▲ alta ${pct(r.alta)}`));
    d.appendChild(leg);
    d.appendChild(nota(`${r.regime}. Checklist de confirmação: ${r.checklist}. ${p.frase}`));
    return d;
  }

  function pIntervalos(r) {
    const d = el("div", "p-conteudo");
    d.appendChild(subtit("Placar em cada intervalo de tempo"));
    const grade = el("div", "p-linhas");
    (r.detalhe_mtf || []).forEach((m) => {
      const l = el("div", "p-linha");
      l.appendChild(el("span", "p-rot", m.itv));
      l.appendChild(empilhada([
        { pct: m.baixa * 100, cls: "baixa", tip: `${m.itv}: baixa ${pct(m.baixa)}` },
        { pct: m.neutra * 100, cls: "zero", tip: `${m.itv}: neutra ${pct(m.neutra)}` },
        { pct: m.alta * 100, cls: "alta", tip: `${m.itv}: alta ${pct(m.alta)}` }]));
      const ch = el("span", "p-chip " + sinal(m.dir), `${glifo(m.dir)} ${m.dir > 0 ? "alta" : m.dir < 0 ? "baixa" : "neutro"}`);
      l.appendChild(ch);
      const adx = el("span", "p-adx"); dica(adx, `ADX ${num(m.adx, 0)}: abaixo de 20 costuma ser mercado lateral, acima de 25 há tendência`);
      adx.appendChild(el("small", null, "ADX")); adx.appendChild(el("b", "num", num(m.adx, 0)));
      l.appendChild(adx); grade.appendChild(l);
    });
    d.appendChild(grade);
    const leg = el("div", "emp-leg");
    leg.appendChild(el("span", "r", "▼ baixa")); leg.appendChild(el("span", null, "＝ neutra")); leg.appendChild(el("span", "v", "▲ alta")); d.appendChild(leg);
    d.appendChild(nota(`${r.mtf}. Intervalos que discordam entre si pedem mais cuidado.`));
    return d;
  }

  function pGatilhos(r) {
    const v = r.visao || {};
    const d = el("div", "p-conteudo");
    d.appendChild(subtit("Gatilhos (eventos recentes)"));
    const lista = el("div", "p-lista");
    (v.gatilhos || []).forEach((g) => {
      const l = el("div", "p-item-g" + (g.ativo ? " ativo" : "")); dica(l, g.texto);
      l.appendChild(el("i", "pt-" + cVoto(g.voto) + (g.ativo ? " pulsa" : "")));
      const c = el("div"); c.appendChild(el("b", null, g.nome)); c.appendChild(el("small", null, g.texto + (g.ativo ? "" : " (já passou)")));
      l.appendChild(c); lista.appendChild(l);
    });
    d.appendChild(lista);
    d.appendChild(subtit("Contexto das médias, volume e forma do gráfico"));
    d.appendChild(divergentes((v.contexto || []).map((c) => ({ nome: c.nome, voto: c.voto, texto: c.texto }))));
    if (v.nivel_compra && v.nivel_venda) {
      d.appendChild(subtit("Níveis de gatilho por rompimento"));
      d.appendChild(regua(
        [{ valor: v.nivel_venda, rot: "venda abaixo de", cls: "r" }, { valor: v.nivel_compra, rot: "compra acima de", cls: "v" }],
        [{ de: v.nivel_venda, ate: v.nivel_compra, cls: "neutra", tip: "Entre os dois níveis: sem rompimento" }], r.preco));
    }
    d.appendChild(nota("Só vale confirmar um gatilho com o fechamento da barra. Gatilho que já passou há muitas barras perde importância."));
    return d;
  }

  function pZonas(r) {
    const d = el("div", "p-conteudo");
    const zonas = r.zonas || [];
    const paredes = Array.isArray(r.paredes) ? r.paredes : [];
    if (!zonas.length) {
      d.appendChild(subtit("Zonas de preço"));
      d.appendChild(nota("Nenhuma zona com 2 ou mais toques perto do preço (ou histórico diário indisponível). Veja o cartão de zonas abaixo."));
      return d;
    }
    const W = 520, H = 340, esq = 64;
    let lo = r.preco, hi = r.preco;
    zonas.forEach((z) => { lo = Math.min(lo, z.baixo); hi = Math.max(hi, z.alto); });
    paredes.forEach((w) => { lo = Math.min(lo, w.baixo); hi = Math.max(hi, w.alto); });
    const pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
    const Y = (v) => 10 + (1 - (v - lo) / (hi - lo)) * (H - 20);
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Escada de preços com as zonas" }, "p-escada");
    for (let i = 0; i <= 4; i++) {
      const v = lo + ((hi - lo) * i) / 4, y = Y(v);
      svg.appendChild(sv("line", { x1: esq, x2: W - 6, y1: y.toFixed(1), y2: y.toFixed(1) }, "esc-grade"));
      const t = sv("text", { x: esq - 6, y: (y + 4).toFixed(1), "text-anchor": "end" }, "sv-txt"); t.textContent = num(v); svg.appendChild(t);
    }
    const bandas = [];
    zonas.forEach((z, i) => {
      const y1 = Y(z.alto), alt = Math.max(5, Y(z.baixo) - y1);
      const rc = sv("rect", { x: esq, y: y1.toFixed(1), width: W - esq - 6, height: alt.toFixed(1), rx: 4, tabindex: 0 }, "esc-faixa " + CLASSE_ZONA[z.tipo]);
      dica(rc, textoCurtoZona(z)); svg.appendChild(rc);
      const t = sv("text", { x: esq + 8, y: (y1 + Math.min(alt / 2 + 4, 15)).toFixed(1) }, "sv-txt forte " + CLASSE_ZONA[z.tipo]); t.textContent = `${z.toques} toques`; svg.appendChild(t);
      bandas.push(rc);
    });
    paredes.forEach((w) => {
      const y = Y((w.baixo + w.alto) / 2);
      const ln = sv("line", { x1: esq, x2: W - 6, y1: y.toFixed(1), y2: y.toFixed(1) }, "esc-parede");
      dica(ln, `Ordens de ${w.lado} agora · ${abrev(w.valor)} USDT`); svg.appendChild(ln);
    });
    const yp = Y(r.preco);
    svg.appendChild(sv("line", { x1: esq, x2: W - 6, y1: yp.toFixed(1), y2: yp.toFixed(1) }, "esc-preco"));
    const tp = sv("text", { x: W - 10, y: (yp - 5).toFixed(1), "text-anchor": "end" }, "sv-txt forte"); tp.textContent = "preço agora " + num(r.preco); svg.appendChild(tp);

    const corpo = el("div", "p-duas p-duas-zonas");
    const e = el("div"); e.appendChild(subtit("Escada de preços")); e.appendChild(svg); corpo.appendChild(e);
    const dir = el("div"); dir.appendChild(subtit("Como o preço reagiu depois de tocar cada zona"));
    const lista = el("div", "p-linhas");
    const linhas = [];
    zonas.forEach((z, i) => {
      const res = Math.max(1, z.altas + z.quedas + z.laterais);
      const l = el("div", "p-zona"); l.tabIndex = 0;
      const topo = el("div", "p-zona-topo");
      topo.appendChild(el("span", "tag-z " + CLASSE_ZONA[z.tipo], ROTULO_ZONA[z.tipo]));
      topo.appendChild(el("b", "num", `${num(z.baixo)} a ${num(z.alto)}`));
      topo.appendChild(el("small", null, `${z.toques} toques · força ${z.forca.toLowerCase()}`));
      l.appendChild(topo);
      l.appendChild(empilhada([
        { pct: z.altas / res * 100, cls: "alta", tip: `Subiu depois de ${z.altas} toque(s)` },
        { pct: z.laterais / res * 100, cls: "zero", tip: `Ficou de lado depois de ${z.laterais} toque(s)` },
        { pct: z.quedas / res * 100, cls: "baixa", tip: `Caiu depois de ${z.quedas} toque(s)` }]));
      l.appendChild(el("small", "mut", `▲ ${z.altas} subiu · ＝ ${z.laterais} lateral · ▼ ${z.quedas} caiu` + (z.resolvidos < 3 ? " · amostra pequena" : "")));
      const sel = () => { linhas.forEach((x, k) => { x.classList.toggle("sel", k === i); bandas[k].classList.toggle("sel", k === i); }); };
      l.addEventListener("click", sel); l.addEventListener("focus", sel); bandas[i].addEventListener("click", sel); bandas[i].addEventListener("focus", sel);
      linhas.push(l); lista.appendChild(l);
    });
    dir.appendChild(lista); corpo.appendChild(dir); d.appendChild(corpo);
    d.appendChild(nota("Frequência histórica não é previsão. Passe o mouse (ou toque) nas faixas para ver os detalhes; clique numa zona da lista para destacá-la na escada."));
    return d;
  }

  function pVivo(r) {
    const v = r.visao || {};
    const d = el("div", "p-conteudo");
    const ros = el("div", "p-roscas");
    if (r.tem_ao_vivo) {
      const rot = v.pressao > 0 ? "▲ Pressão COMPRADORA" : v.pressao < 0 ? "▼ Pressão VENDEDORA" : "＝ Pressão equilibrada";
      d.appendChild(el("div", "pressao " + sinal(v.pressao), rot));
      if (v.desequilibrio_livro !== null && v.desequilibrio_livro !== undefined) ros.appendChild(rosquinha(Math.round(50 + v.desequilibrio_livro / 2), "Livro de ordens (20 níveis)", "compra", "venda"));
      if (v.fluxo_trades !== null && v.fluxo_trades !== undefined) ros.appendChild(rosquinha(Math.round(v.fluxo_trades), "Últimos 500 trades", "comprando", "vendendo"));
      if (v.fluxo_atual !== null && v.fluxo_atual !== undefined) ros.appendChild(rosquinha(Math.round(v.fluxo_atual), "Barra em formação", "compras", "vendas"));
      d.appendChild(ros);
      if (v.preco_vivo) d.appendChild(nota("Preço agora: " + num(v.preco_vivo)));
      d.appendChild(nota("Ordens do livro podem ser retiradas a qualquer momento: use como pista, não como certeza."));
    } else {
      d.appendChild(subtit("Fluxo de compra e venda"));
      const fb = v.fluxo_barra;
      if (fb) { ros.appendChild(rosquinha(Math.round(fb.compra_pct), "Fluxo da barra analisada", "compras", "vendas")); d.appendChild(ros); }
      d.appendChild(nota("Livro de ordens, trades e 24h só existem em tempo real e só para cripto. Em análise de data passada, ou em outros ativos, esta parte não aparece."));
    }
    return d;
  }

  function pPlano(r) {
    const p = r.plano || {};
    const d = el("div", "p-conteudo");
    if (!p.qtd || !p.lado) {
      d.appendChild(subtit("Plano de risco"));
      d.appendChild(nota("Sem plano: o placar não tem direção clara ou o capital não cobre nem 1 unidade com este risco."));
      return d;
    }
    const compra = p.lado > 0;
    d.appendChild(subtit(`Plano de referência: ${compra ? "compra" : "venda"}`));
    d.appendChild(regua(
      [{ valor: p.stop, rot: "stop", cls: "r" }, { valor: r.preco, rot: "entrada", cls: "n" }, { valor: p.alvo, rot: "alvo", cls: "v" }],
      [{ de: p.stop, ate: r.preco, cls: "risco", tip: "Risco: do stop até a entrada" }, { de: r.preco, ate: p.alvo, cls: "ganho", tip: "Retorno: da entrada até o alvo" }], r.preco));
    const risco = Math.abs(r.preco - p.stop), ganho = Math.abs(p.alvo - r.preco);
    const tiles = el("div", "plano-grade");
    const cel = (rot, val, cls) => { const x = el("div"); x.appendChild(el("small", null, rot)); x.appendChild(el("b", (cls || "") + " num", val)); tiles.appendChild(x); };
    cel("Risco : retorno", risco > 0 ? `1 : ${(ganho / risco).toFixed(1).replace(".", ",")}` : "n/d");
    cel("Quantidade", num(p.qtd, p.qtd % 1 ? 4 : 0));
    cel("Perda se bater o stop (aprox.)", num(risco * p.qtd, 2), "r");
    cel("Ganho se bater o alvo (aprox.)", num(ganho * p.qtd, 2), "v");
    d.appendChild(tiles);
    d.appendChild(nota("Valores aproximados, sem custos e sem derrapagem. O plano segue o placar; o parecer final pode divergir. Defina sempre o stop ANTES de entrar."));
    return d;
  }

  function pPesquisa(r) {
    const p = r.pesquisa || {};
    const d = el("div", "p-conteudo");
    if (!p.disponivel) {
      d.appendChild(subtit("Pesquisa de notícias"));
      d.appendChild(nota("A pesquisa só roda em tempo real e fora do modo rápido: não aparece em data passada, em modo rápido nem em dados de teste."));
      return d;
    }
    const rs = p.resumo_noticias || { n: 0, positivas: 0, negativas: 0, neutras: 0 };
    const topo = el("div", "p-duas");
    const e = el("div"); e.appendChild(subtit(`Tom das ${rs.n} manchetes`));
    const t = rs.n || 1;
    e.appendChild(empilhada([
      { pct: rs.negativas / t * 100, cls: "baixa", tip: `${rs.negativas} negativas` },
      { pct: rs.neutras / t * 100, cls: "zero", tip: `${rs.neutras} neutras` },
      { pct: rs.positivas / t * 100, cls: "alta", tip: `${rs.positivas} positivas` }]));
    const leg = el("div", "emp-leg");
    leg.appendChild(el("span", "r", `▼ ${rs.negativas} negativas`)); leg.appendChild(el("span", null, `＝ ${rs.neutras} neutras`)); leg.appendChild(el("span", "v", `▲ ${rs.positivas} positivas`));
    e.appendChild(leg);
    if (rs.n < 5) e.appendChild(nota("Poucas manchetes: o tom não é confiável."));
    e.appendChild(subtit("Temas mais citados"));
    const cen = (p.cenarios || []).slice(0, 6), max = Math.max(1, ...cen.map((c) => c.mencoes));
    if (!cen.length) e.appendChild(nota("Nenhum tema relevante detectado."));
    cen.forEach((c) => {
      const l = el("div", "p-linha p-linha-tema"); dica(l, `▲ ALTA se ${c.alta_se} | ▼ BAIXA se ${c.baixa_se}`);
      l.appendChild(el("span", "p-rot", c.rotulo));
      const b = el("div", "emp"); const i = el("i", "emp-azul"); b.appendChild(i); crescer(i, "width", (c.mencoes / max * 100) + "%"); l.appendChild(b);
      l.appendChild(el("b", "num", String(c.mencoes))); e.appendChild(l);
    });
    topo.appendChild(e);
    const dir = el("div"); dir.appendChild(subtit("Ambiente macro (variação em 5 dias)"));
    if (p.macro) {
      dir.appendChild(divergentes(p.macro.itens.map((i) => ({ nome: i.nome, voto: i.voto, texto: `${i.var5d > 0 ? "+" : ""}${num(i.var5d, 1)}% em 5 dias` }))));
      dir.appendChild(nota(`Ambiente ${p.macro.rotulo.toLowerCase()}. ▲ favorece risco, ▼ pressiona risco.`));
    } else dir.appendChild(nota("Indisponível agora."));
    topo.appendChild(dir); d.appendChild(topo);
    d.appendChild(nota("Contexto, fora do parecer: não há histórico de notícias para medir se elas melhoram o acerto. Passe o mouse num tema para ver os cenários."));
    return d;
  }

  function pFerramentas(r) {
    const d = el("div", "p-conteudo");
    d.appendChild(subtit("Ferramentas de medição de tendência"));
    const grupos = {};
    (r.itens_tendencia || []).forEach((i) => { (grupos[i.grupo] = grupos[i.grupo] || []).push(i); });
    Object.keys(grupos).forEach((g) => {
      const l = el("div", "p-linha p-linha-q"); l.appendChild(el("span", "p-rot", g));
      const q = el("div", "quadros");
      grupos[g].forEach((i) => { const b = el("i", "q-" + cVoto(i.voto)); b.tabIndex = 0; dica(b, `${i.nome}: ${i.leitura}`); q.appendChild(b); });
      l.appendChild(q);
      const a = grupos[g].filter((i) => i.voto > 0).length, b = grupos[g].filter((i) => i.voto < 0).length;
      l.appendChild(el("small", "mut", `▲ ${a} · ▼ ${b}`)); d.appendChild(l);
    });
    const leg = el("div", "emp-leg"); leg.appendChild(el("span", "r", "■ aponta baixa")); leg.appendChild(el("span", null, "■ neutro")); leg.appendChild(el("span", "v", "■ aponta alta"));
    d.appendChild(leg);
    d.appendChild(nota("Cada quadradinho é uma ferramenta. Passe o mouse para ver o nome e a leitura."));
    return d;
  }

  // ---------- montagem do painel ----------
  function itensDoPainel(r) {
    const v = r.visao || {}, p = r.parecer || {}, mtf = r.detalhe_mtf || [], it = r.itens_tendencia || [];
    const zonas = r.zonas || [];
    const dirs = mtf.map((m) => m.dir), nA = dirs.filter((x) => x > 0).length, nB = dirs.filter((x) => x < 0).length;
    const ativos = (v.gatilhos || []).filter((g) => g.ativo).length;
    const vivo = [];
    if (r.tem_ao_vivo) {
      vivo.push(sgn(v.pressao));
      if (v.desequilibrio_livro != null) vivo.push(sgn(v.desequilibrio_livro));
      if (v.fluxo_trades != null) vivo.push(v.fluxo_trades > 55 ? 1 : v.fluxo_trades < 45 ? -1 : 0);
    }
    const pl = r.plano || {}, planoOk = pl.qtd && pl.lado;
    const rr = planoOk && Math.abs(r.preco - pl.stop) > 0 ? (Math.abs(pl.alvo - r.preco) / Math.abs(r.preco - pl.stop)).toFixed(1).replace(".", ",") : null;
    const ps = r.pesquisa || {};
    const rs = ps.resumo_noticias;
    const iA = it.filter((i) => i.voto > 0).length, iB = it.filter((i) => i.voto < 0).length;
    return [
      { id: "visao", tit: "Visão geral e parecer", leg: `${p.lado} · confiança ${p.confianca}`, votos: (p.fatores || []).map((f) => f[1]), card: "c-veredito", fn: pVisao },
      { id: "intervalos", tit: "Intervalos de tempo", leg: `${nA} alta · ${nB} baixa · ${dirs.length - nA - nB} neutro`, votos: dirs, card: "c-mtf", fn: pIntervalos },
      { id: "gatilhos", tit: "Gatilhos e médias", leg: ativos ? `${ativos} gatilho(s) ativo(s) agora` : "nenhum gatilho ativo agora", votos: (v.gatilhos || []).map((g) => g.voto), card: "c-gatilhos", fn: pGatilhos },
      { id: "zonas", tit: "Zonas de preço", leg: zonas.length ? `${zonas.length} zona(s) perto do preço` : "nenhuma zona perto", votos: zonas.map((z) => (z.tipo === "suporte" ? 1 : z.tipo === "resistência" ? -1 : 0)), card: "c-zonas", fn: pZonas },
      { id: "vivo", tit: "Fluxo ao vivo", leg: r.tem_ao_vivo ? (v.pressao > 0 ? "pressão compradora" : v.pressao < 0 ? "pressão vendedora" : "pressão equilibrada") : "só em tempo real (cripto)", votos: vivo, card: "c-vivo", fn: pVivo },
      { id: "plano", tit: "Plano de risco", leg: planoOk ? `${pl.lado > 0 ? "compra" : "venda"}${rr ? " · risco:retorno 1:" + rr : ""}` : "sem plano agora", votos: planoOk ? [pl.lado] : [], card: "c-plano", fn: pPlano },
      { id: "pesquisa", tit: "Pesquisa e notícias", leg: ps.disponivel ? `${rs ? rs.n : 0} manchetes` : "indisponível agora", votos: ps.disponivel ? [sgn(ps.vies_noticias || 0), ps.voto_macro == null ? null : ps.voto_macro] : [], card: "c-pesquisa", fn: pPesquisa },
      { id: "ferramentas", tit: "Ferramentas de tendência", leg: `${iA} ▲ · ${iB} ▼ de ${it.length}`, votos: it.map((i) => i.voto), card: "c-ferramentas", fn: pFerramentas },
    ];
  }

  function miniGrafico(r) {
    const velas = (r.grafico && r.grafico.velas) || [];
    const caixa = el("div", "p-mini");
    if (velas.length < 3) return caixa;
    const cs = velas.slice(-80).map((x) => x.close);
    const ini = cs[0], fim = cs[cs.length - 1], var_ = (fim / ini - 1) * 100, sobe = fim >= ini;
    const topo = el("div", "p-mini-topo");
    topo.appendChild(el("b", null, r.ativo));
    const pr = el("div", "p-mini-preco"); pr.appendChild(el("span", "num", num(r.preco)));
    pr.appendChild(el("span", "num " + (sobe ? "alta" : "baixa"), `${sobe ? "+" : ""}${num(var_, 2)}%`)); topo.appendChild(pr);
    caixa.appendChild(topo);
    const W = 260, H = 54, lo = Math.min(...cs), hi = Math.max(...cs);
    const X = (i) => (i / (cs.length - 1)) * W, Y = (v) => 4 + (1 - (v - lo) / (hi - lo || 1)) * (H - 8);
    const pts = cs.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": "Preço nas últimas barras" }, "spark " + (sobe ? "alta" : "baixa"));
    svg.appendChild(sv("polygon", { points: `0,${H} ${pts} ${W},${H}` }, "spark-area"));
    svg.appendChild(sv("polyline", { points: pts }, "spark-linha"));
    caixa.appendChild(svg);
    caixa.appendChild(el("small", "mut", `últimas ${cs.length} barras de ${r.intervalo_nome}`));
    return caixa;
  }

  function mostrarTopico(id, focar) {
    painelSel = id;
    const it = painelItens.find((x) => x.id === id) || painelItens[0];
    $("p-nav").querySelectorAll(".p-item").forEach((b) => {
      const on = b.dataset.id === it.id;
      b.classList.toggle("on", on); b.setAttribute("aria-selected", on ? "true" : "false"); b.tabIndex = on ? 0 : -1;
      if (on && focar) b.focus();
    });
    const det = limpar($("p-det"));
    det.setAttribute("aria-labelledby", "pi-" + it.id);
    const cab = el("div", "p-cab");
    cab.appendChild(el("h2", null, it.tit));
    const ir = el("button", "botao-mini", "Ver cartão completo abaixo ↓"); ir.type = "button";
    ir.addEventListener("click", () => { const c = $(it.card); if (c) c.scrollIntoView({ behavior: "smooth", block: "start" }); });
    cab.appendChild(ir); det.appendChild(cab);
    const corpo = it.fn(painelRel);
    det.appendChild(corpo);
  }

  function desenharPainel(r) {
    painelRel = r;
    painelItens = itensDoPainel(r);
    const c = limpar($("c-painel"));
    const grade = el("div", "painel-grade");
    const nav = el("div", "painel-nav"); nav.id = "p-nav"; nav.setAttribute("role", "tablist"); nav.setAttribute("aria-orientation", "vertical"); nav.setAttribute("aria-label", "Tópicos da análise");
    nav.appendChild(miniGrafico(r));
    painelItens.forEach((it) => {
      const b = el("button", "p-item"); b.type = "button"; b.dataset.id = it.id; b.id = "pi-" + it.id; b.setAttribute("role", "tab");
      const t = el("span", "p-item-txt");
      t.appendChild(el("b", null, it.tit)); t.appendChild(el("small", null, it.leg));
      if (it.votos.length) t.appendChild(pontos(it.votos));
      b.appendChild(t); b.appendChild(el("span", "p-seta", "›"));
      b.addEventListener("click", () => mostrarTopico(it.id));
      b.addEventListener("keydown", (ev) => {
        const k = painelItens.findIndex((x) => x.id === it.id);
        const dir = ev.key === "ArrowDown" || ev.key === "ArrowRight" ? 1 : ev.key === "ArrowUp" || ev.key === "ArrowLeft" ? -1 : 0;
        if (!dir) return;
        ev.preventDefault();
        mostrarTopico(painelItens[(k + dir + painelItens.length) % painelItens.length].id, true);
      });
      nav.appendChild(b);
    });
    grade.appendChild(nav);
    const det = el("div", "painel-det"); det.id = "p-det"; det.setAttribute("role", "tabpanel"); grade.appendChild(det);
    c.appendChild(grade);
    const tip = el("div", "p-tip"); tip.id = "p-tip"; tip.hidden = true; tip.setAttribute("role", "tooltip"); c.appendChild(tip);
    mostrarTopico(painelItens.some((x) => x.id === painelSel) ? painelSel : "visao");
  }

  function ligarDicas() {                                  // uma caixinha de dicas para todo o painel
    const c = $("c-painel");
    const tip = () => $("p-tip");
    const mostrar = (alvo, x, y) => {
      const t = tip(); if (!t) return;
      t.textContent = alvo.getAttribute("data-tip"); t.hidden = false;
      const r = c.getBoundingClientRect();
      let left = x - r.left + 14, top = y - r.top + 16;
      if (left + t.offsetWidth > r.width - 8) left = Math.max(8, x - r.left - t.offsetWidth - 14);
      t.style.left = left + "px"; t.style.top = top + "px";
    };
    c.addEventListener("mousemove", (ev) => { const a = ev.target.closest && ev.target.closest("[data-tip]"); if (a) mostrar(a, ev.clientX, ev.clientY); else if (tip()) tip().hidden = true; });
    c.addEventListener("mouseleave", () => { if (tip()) tip().hidden = true; });
    c.addEventListener("focusin", (ev) => { const a = ev.target.closest && ev.target.closest("[data-tip]"); if (a) { const b = a.getBoundingClientRect(); mostrar(a, b.left + b.width / 2, b.bottom); } });
    c.addEventListener("focusout", () => { if (tip()) tip().hidden = true; });
  }

  // ---------- tema claro / escuro ----------
  function temaAtual() { return document.documentElement.getAttribute("data-tema") === "dark" ? "dark" : "light"; }
  function rotuloTema() {
    const b = $("tema"), escuro = temaAtual() === "dark";
    b.textContent = escuro ? "Tema claro" : "Tema escuro"; b.setAttribute("aria-pressed", escuro ? "true" : "false");
  }
  function alternarTema() {
    const novo = temaAtual() === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-tema", novo);
    guardar("tema", novo);
    rotuloTema();
    if (ultimaResposta) { desenharMedidor(ultimaResposta); if (!$("resultado").hidden) desenharGrafico(ultimaResposta); }
    if (ultimasStats) desenharCurva(ultimasStats);
  }

  // ---------- início ----------
  document.addEventListener("DOMContentLoaded", () => {
    montarFormulario();
    $("ativo").addEventListener("input", aoDigitar);
    $("ativo").addEventListener("blur", () => setTimeout(esconderSugestoes, 150));
    $("formulario").addEventListener("submit", enviar);
    $("baixar").addEventListener("click", baixar);
    if ($("atualizar")) $("atualizar").addEventListener("click", () => enviar());
    $("tema").addEventListener("click", alternarTema); rotuloTema(); ligarDicas();
    $("registrar").addEventListener("click", registrarDaAnalise);
    $("t-analise").addEventListener("click", () => trocarAba("analise"));
    $("t-diario").addEventListener("click", () => trocarAba("diario"));
    $("d-form").addEventListener("submit", salvarNova);
    api("/api/diario").then((d) => { diarioOps = d.operacoes || []; $("t-diario-n").textContent = diarioOps.length ? String(diarioOps.length) : ""; }).catch(() => {});
  });
})();
