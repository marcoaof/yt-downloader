"use strict";

/* ------------------------------------------------------------------ utilidades */

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];
const semMovimento = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

async function api(caminho, opcoes = {}) {
  let resp;
  try {
    resp = await fetch("/api/" + caminho, {
      ...opcoes,
      headers: { "X-VideoConvert": "1", "Content-Type": "application/json" },
    });
  } catch (_) {
    throw new Error("O programa não respondeu. Feche esta janela e abra o Video Convert de novo.");
  }
  let dados = {};
  try { dados = await resp.json(); } catch (_) { /* resposta sem corpo */ }
  if (!resp.ok) throw new Error(dados.erro || `O programa respondeu com erro ${resp.status}.`);
  return dados;
}
const post = (caminho, corpo) => api(caminho, { method: "POST", body: JSON.stringify(corpo || {}) });
const avisar = (e) => alert(e.message);

function el(tag, attrs = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  e.append(...filhos.filter((f) => f != null));
  return e;
}

const botaoLink = (rotulo, acao) => el("button", { type: "button", class: "link", onclick: acao }, rotulo);
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

function formatarBytes(n) {
  const mb = n / 1048576;
  const [valor, unidade] = mb >= 1024 ? [mb / 1024, "GB"] : [mb, "MB"];
  return `${valor.toLocaleString("pt-BR", { maximumFractionDigits: valor < 100 ? 1 : 0 })} ${unidade}`;
}

function formatarTempo(s) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h} h ${m} min` : m ? `${m} min` : `${s} s`;
}

/* ------------------------------------------------------------------ configurações */

let cfg = null;
const janela = $("#config");

function aplicarConfig(nova) {
  cfg = nova;
  document.documentElement.dataset.tema = cfg.tema;
  $("#pasta").textContent = cfg.pasta;
  $(".mostra-pasta").textContent = cfg.pasta;
  for (const campo of janela.querySelectorAll("[name]")) {
    const valor = cfg[campo.name];
    if (campo.type === "radio") campo.checked = campo.value === valor;
    else if (campo.type === "checkbox") campo.checked = valor;
    else campo.value = String(valor);
  }
}

function erroConfig(texto) {
  $("#config-erro").textContent = texto;
  $("#config-erro").hidden = !texto;
}

async function salvarConfig(mudancas) {
  erroConfig("");
  try { aplicarConfig(await post("config", mudancas)); }
  catch (e) { erroConfig(e.message); aplicarConfig(cfg); }
}

janela.addEventListener("change", (ev) => {
  const c = ev.target;
  if (!c.name) return;
  const valor = c.type === "checkbox" ? c.checked : "numero" in c.dataset ? Number(c.value) : c.value;
  salvarConfig({ [c.name]: valor });
});
$("#config-restaurar").addEventListener("click", () => salvarConfig({ restaurar: true }));
$("#btn-config").addEventListener("click", () => { erroConfig(""); janela.showModal(); });
$("#config-ok").addEventListener("click", () => janela.close());
$(".janela-fechar").addEventListener("click", () => janela.close());
// Clique fora da janela fecha. O alvo só é o próprio <dialog> no fundo ou na moldura.
janela.addEventListener("mousedown", (ev) => {
  const r = janela.getBoundingClientRect();
  const fora = ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom;
  if (ev.target === janela && fora) janela.close();
});

for (const btn of $$(".trocar-pasta")) {
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try { aplicarConfig({ ...cfg, pasta: (await post("pasta")).pasta }); }
    catch (e) { avisar(e); }
    finally { btn.disabled = false; }
  });
}

/* ------------------------------------------------------------------ análise do link */

let info = null;
let formato = "mp4";
let escolha = { mp4: null, mp3: null };
let analisando = false;

const campoLink = $("#link");
const btnAnalisar = $("#btn-analisar");
const GIRO = ["|", "/", "-", "\\"];
let giroTimer = null;

function mostrarAviso(texto) {
  $("#aviso-link").textContent = texto;
  $("#aviso-link").hidden = !texto;
}

function setAnalisando(sim) {
  analisando = sim;
  btnAnalisar.disabled = sim;
  campoLink.readOnly = sim;
  clearInterval(giroTimer);
  btnAnalisar.textContent = sim ? "Analisando..." : "Analisar";
  if (sim && !semMovimento) {
    let i = 0;
    giroTimer = setInterval(() => { btnAnalisar.textContent = `Analisando ${GIRO[i++ % 4]}`; }, 130);
  }
}

async function analisar(url) {
  if (analisando) return;
  if (!url) { mostrarAviso("Cole o link de um vídeo ou de uma playlist."); campoLink.focus(); return; }
  mostrarAviso("");
  setAnalisando(true);
  try {
    if (!cfg) aplicarConfig(await api("config"));
    info = await post("analisar", { url });
    campoLink.value = info.url;
    mostrarResultado();
  } catch (e) {
    mostrarAviso(e.message);
  } finally {
    setAnalisando(false);
  }
}

$("#form-link").addEventListener("submit", (ev) => { ev.preventDefault(); analisar(campoLink.value.trim()); });
campoLink.addEventListener("paste", () => {
  setTimeout(() => { if (/youtube\.com\/|youtu\.be\/|^https?:/i.test(campoLink.value)) analisar(campoLink.value.trim()); }, 30);
});
$("#abrir-playlist").addEventListener("click", () => analisar(info.playlist_url));

/* ------------------------------------------------------------------ escolha de itens, formato e qualidade */

const ehPlaylist = () => info.tipo === "playlist";
const caixas = () => $$("#itens input");
const marcados = () => caixas().filter((c) => c.checked).map((c) => info.itens[c.value]);

/** A maior opção que não passa da preferida; se todas passam, a menor. */
function maisProxima(opcoes, preferida) {
  const valores = opcoes.map((o) => o.valor);
  return Math.max(...valores.filter((v) => v <= preferida), Math.min(...valores));
}

function mostrarResultado() {
  $("#resultado").hidden = false;
  $("#baixar-retorno").textContent = "";
  $("#capa").hidden = !info.miniatura;
  if (info.miniatura) $("#capa").src = info.miniatura;
  $("#titulo").textContent = info.titulo;
  $("#detalhes").textContent = [
    info.canal,
    ehPlaylist() ? plural(info.itens.length, "vídeo", "vídeos") : info.duracao,
  ].filter(Boolean).join(", ");
  $("#aviso-playlist").hidden = !info.playlist_url;
  $("#bloco-itens").hidden = !ehPlaylist();
  $("#itens").replaceChildren(...(ehPlaylist() ? info.itens.map(linhaItem) : []));
  $("#itens").scrollTop = 0;

  formato = info.video.length ? cfg.formato : "mp3";
  escolha = {
    mp4: info.video.length ? maisProxima(info.video, cfg.qualidade_mp4) : null,
    mp3: maisProxima(info.audio, cfg.qualidade_mp3),
  };
  for (const r of $$('input[name="formato"][type="radio"]')) {
    r.checked = r.value === formato;
    r.disabled = r.value === "mp4" && !info.video.length;
  }
  montarQualidades();
}

function linhaItem(item, i) {
  const caixa = el("input", { type: "checkbox", value: i });
  caixa.checked = item.disponivel;
  caixa.disabled = !item.disponivel;
  return el("li", {}, el("label", { class: item.disponivel ? "" : "fora", title: item.titulo },
    caixa,
    el("span", { class: "numero" }, item.posicao),
    el("span", { class: "nome" }, item.titulo),
    el("span", { class: "tempo" }, item.disponivel ? item.duracao : "indisponível")));
}

function marcarTodos(sim) {
  for (const c of caixas()) if (!c.disabled) c.checked = sim;
  montarQualidades();
}
$("#marcar-todos").addEventListener("click", () => marcarTodos(true));
$("#marcar-nenhum").addEventListener("click", () => marcarTodos(false));
$("#itens").addEventListener("change", montarQualidades);

for (const r of $$('.formatos input')) {
  r.addEventListener("change", () => { formato = r.value; montarQualidades(); });
}

function montarQualidades() {
  let segundos = 0;
  if (ehPlaylist()) {
    const itens = marcados();
    segundos = itens.reduce((s, i) => s + i.segundos, 0);
    $("#itens-contagem").textContent =
      `${itens.length} de ${info.itens.length} marcados${segundos ? `, ${formatarTempo(segundos)}` : ""}`;
  }
  $("#qualidades-legenda").textContent = ehPlaylist() && formato === "mp4" ? "Qualidade máxima de cada vídeo" : "Qualidade";

  const opcoes = formato === "mp4" ? info.video : info.audio;
  $("#qualidades").replaceChildren(...opcoes.map((o) => {
    const radio = el("input", { type: "radio", name: "qualidade", value: o.valor });
    radio.checked = escolha[formato] === o.valor;
    radio.addEventListener("change", () => { escolha[formato] = o.valor; atualizarEscolha(); });
    const tamanho = o.tamanho || (formato === "mp3" && segundos ? formatarBytes(segundos * o.valor * 125) : "");
    const detalhe = [o.apelido, o.fps && `${o.fps} fps`, tamanho].filter(Boolean).join(", ");
    return el("label", { class: "bloco" }, radio, el("b", {}, o.rotulo), detalhe ? el("small", {}, detalhe) : null);
  }));
  atualizarEscolha();
}

function atualizarEscolha() {
  const valor = escolha[formato];
  const notas = [];
  if (formato === "mp4") {
    if (ehPlaylist() && valor < 4320) notas.push("Vídeos que não chegam a essa resolução vêm na maior que tiverem.");
    if (valor > 1080) notas.push("Acima de 1080p o arquivo pode não abrir em players antigos; o VLC abre qualquer um.");
  } else if (valor > 192) {
    notas.push("O áudio do YouTube tem no máximo cerca de 160 kbps: acima de 192 o arquivo cresce, mas o som não melhora.");
  }
  $("#nota-qualidade").textContent = notas.join(" ");
  $("#nota-qualidade").hidden = !notas.length;

  const n = ehPlaylist() ? marcados().length : 1;
  btnBaixar.disabled = !n;
  btnBaixar.textContent = !n ? "Marque um vídeo"
    : ehPlaylist() ? `Baixar ${plural(n, "vídeo", "vídeos")} em ${formato.toUpperCase()}`
    : `Baixar ${formato.toUpperCase()} em ${formato === "mp4" ? `${valor}p` : `${valor} kbps`}`;
}

/* ------------------------------------------------------------------ iniciar o download */

const btnBaixar = $("#btn-baixar");

btnBaixar.addEventListener("click", async () => {
  const retorno = $("#baixar-retorno");
  const base = { titulo: info.titulo, formato, qualidade: escolha[formato] };
  btnBaixar.disabled = true;
  retorno.textContent = "";
  try {
    if (ehPlaylist()) {
      const itens = marcados().map(({ url, titulo, posicao }) => ({ url, titulo, posicao }));
      await post("baixar-playlist", { ...base, itens, total: info.itens.length });
    } else {
      const opcao = formato === "mp4" ? info.video.find((o) => o.valor === escolha.mp4) : null;
      await post("baixar", { ...base, url: info.url, formato_id: opcao ? opcao.formato_id : "" });
    }
    retorno.textContent = "Na fila. Acompanhe em Downloads.";
    await vigiarDownloads();
    $("#downloads").scrollIntoView({ behavior: semMovimento ? "auto" : "smooth", block: "nearest" });
  } catch (e) {
    retorno.textContent = e.message;
  } finally {
    atualizarEscolha();
  }
});

/* ------------------------------------------------------------------ lista de downloads */

const LARGURA = 30;
const ATIVOS = ["na fila", "baixando", "processando"];
let quadro = 0;
let ultimaLista = [];
const linhas = new Map();   // id -> <li>
const abertas = new Set();  // playlists com a lista de vídeos à mostra

const span = (classe, texto) => el("span", { class: classe }, texto);

function desenharBarra(pre, d) {
  const inteira = (ch, rotulo) => ["", ch.repeat(LARGURA), rotulo];
  let cheio = "", resto = "", rotulo = "";
  if (d.estado === "pronto") [cheio, rotulo] = ["#".repeat(LARGURA), d.pulado ? "já existia" : "pronto"];
  else if (d.estado === "erro" && d.tipo === "video") [cheio, resto, rotulo] = inteira("x", "falhou");
  else if (d.estado === "cancelado" && d.tipo === "video") [cheio, resto, rotulo] = inteira("-", "cancelado");
  else if (d.estado === "na fila") [cheio, resto, rotulo] = inteira(".", "na fila");
  else if (d.progresso == null) {
    // ainda sem porcentagem: um bloco corre pela barra
    const bloco = 6, pos = semMovimento ? 0 : (quadro % (LARGURA + bloco)) - bloco;
    const ini = Math.max(pos, 0), fim = Math.min(Math.max(pos + bloco, 0), LARGURA);
    pre.replaceChildren("[", span("resto", ".".repeat(ini)), span("cheio", "#".repeat(fim - ini)),
      span("resto", ".".repeat(LARGURA - fim)), "]");
    return;
  } else {
    // Numa playlist encerrada com falhas, a parte que não veio fica marcada.
    const parou = !ATIVOS.includes(d.estado);
    const pct = parou ? (100 * d.prontos) / d.total : d.progresso;
    const n = Math.round((pct / 100) * LARGURA);
    cheio = "#".repeat(n);
    resto = (parou ? "x" : ".").repeat(LARGURA - n);
    rotulo = parou ? `${d.prontos} de ${d.total}` : `${Math.floor(pct)}%`;
    if (d.estado === "processando" && !semMovimento) rotulo += " " + GIRO[quadro % 4];
  }
  pre.replaceChildren("[", span("cheio", cheio), span("resto", resto), "] ", rotulo);
}

function textoVideo(d) {
  if (d.estado === "pronto") return [el("code", {}, d.arquivo || "arquivo"), d.tamanho ? ` ${d.tamanho}` : ""];
  if (d.estado === "erro") return [d.erro];
  if (!ATIVOS.includes(d.estado)) return [];
  return [[d.etapa, d.tamanho && d.estado === "baixando" && `de ${d.tamanho}`, d.velocidade,
    d.restante && `faltam ${d.restante}`].filter(Boolean).join(", ")];
}

function textoPlaylist(d) {
  const partes = [`${d.prontos} de ${d.total} prontos`];
  if (d.pulados) partes.push(`${d.pulados} já ${d.pulados === 1 ? "existia" : "existiam"}`);
  if (d.erros) partes.push(plural(d.erros, "falhou", "falharam"));
  if (d.cancelados) partes.push(plural(d.cancelados, "cancelado", "cancelados"));
  return [partes.join(", ")];
}

function acoesDe(d) {
  const agir = (caminho, corpo) => () => post(caminho, corpo).then(vigiarDownloads).catch(avisar);
  const acoes = [];
  if (d.tipo === "playlist") {
    const aberta = abertas.has(d.id);
    const b = botaoLink(aberta ? "esconder vídeos" : "ver vídeos", () => {
      if (!abertas.delete(d.id)) abertas.add(d.id);
      vigiarDownloads();
    });
    b.setAttribute("aria-expanded", aberta);
    acoes.push(b);
  }
  if (ATIVOS.includes(d.estado)) acoes.push(botaoLink(d.tipo === "playlist" ? "cancelar tudo" : "cancelar", agir(`cancelar/${d.id}`)));
  else if (d.estado !== "pronto") acoes.push(botaoLink(d.tipo === "playlist" ? "tentar os que faltam" : "tentar de novo", agir(`repetir/${d.id}`)));
  if (d.tipo === "playlist" ? d.prontos : d.estado === "pronto") acoes.push(botaoLink("mostrar na pasta", agir("abrir", { id: d.id })));
  return acoes;
}

function criarLinha() {
  const li = el("li");
  li._titulo = el("p", { class: "dl-titulo" });
  li._barra = el("pre", { class: "barra", "aria-hidden": "true" });
  li._texto = el("span", { class: "dl-texto" });
  li._acoes = el("span", { class: "dl-acoes" });
  li._agora = el("ul", { class: "agora" });
  li._sub = el("ul", { class: "sub", hidden: "" });
  li.append(li._titulo, li._barra, li._agora, el("div", { class: "dl-estado" }, li._texto, li._acoes), li._sub);
  return li;
}

function preencherLinha(li, d) {
  const playlist = d.tipo === "playlist";
  li.className = d.estado.replace(" ", "-");
  li._titulo.replaceChildren(el("b", {}, d.titulo), " ",
    el("small", {}, `${playlist ? "playlist, " : ""}${d.formato.toUpperCase()}, ${d.qualidade}`));
  desenharBarra(li._barra, d);
  li._texto.replaceChildren(...(playlist ? textoPlaylist(d) : textoVideo(d)));
  li._agora.replaceChildren(...(playlist ? d.agora : []).map((a) =>
    el("li", {}, `${a.titulo}: ${[a.etapa, a.velocidade].filter(Boolean).join(", ")}`)));

  // Os botões só são refeitos quando mudam: refazer a cada atualização (600 ms)
  // fazia cliques se perderem entre o apertar e o soltar do mouse.
  const chave = [d.estado, abertas.has(d.id), playlist && d.prontos > 0].join();
  if (li._chave !== chave) {
    li._chave = chave;
    const foco = [...li._acoes.children].indexOf(document.activeElement);
    li._acoes.replaceChildren(...acoesDe(d));
    if (foco >= 0) (li._acoes.children[foco] || li._acoes.lastChild)?.focus();
  }

  li._sub.hidden = !d.itens;
  if (d.itens) {
    if (li._sub.children.length !== d.itens.length) {
      li._sub.replaceChildren(...d.itens.map((i) => el("li", {},
        span("numero", i.posicao), el("span", { class: "nome", title: i.titulo }, i.titulo), span("situacao", ""))));
    }
    d.itens.forEach((i, n) => {
      const linha = li._sub.children[n];
      const texto = i.estado === "erro" ? i.erro : i.pulado ? "já existia"
        : i.estado === "baixando" && i.progresso != null ? `${Math.floor(i.progresso)}%`
        : ATIVOS.includes(i.estado) && i.estado !== "na fila" ? i.etapa : i.estado;
      if (linha.lastChild.textContent !== texto) linha.lastChild.textContent = texto;
      linha.className = i.estado === "erro" ? "erro" : "";
    });
  }
}

function atualizarLista(lista) {
  ultimaLista = lista;
  const ul = $("#lista");
  const ids = new Set(lista.map((d) => d.id));
  for (const [id, li] of linhas) if (!ids.has(id)) { li.remove(); linhas.delete(id); abertas.delete(id); }
  lista.forEach((d, i) => {
    let li = linhas.get(d.id);
    if (!li) { li = criarLinha(); linhas.set(d.id, li); }
    preencherLinha(li, d);
    if (ul.children[i] !== li) ul.insertBefore(li, ul.children[i] || null);
  });
  $("#sem-downloads").hidden = lista.length > 0;
  $("#limpar").hidden = lista.every((d) => ATIVOS.includes(d.estado));
}

$("#limpar").addEventListener("click", () => post("limpar").then(vigiarDownloads).catch(avisar));
$("#abrir-pasta").addEventListener("click", () => post("abrir").catch(avisar));

let vigiaTimer = null;
let vigiaVez = 0;
async function vigiarDownloads() {
  const vez = ++vigiaVez;   // só a consulta mais nova desenha e agenda a próxima
  clearTimeout(vigiaTimer);
  let espera = 3000;
  try {
    const { downloads, ativos } = await api(`downloads?abertas=${[...abertas].join()}`);
    if (vez !== vigiaVez) return;
    atualizarLista(downloads);
    espera = ativos ? 600 : 0;
  } catch (_) { /* tenta de novo daqui a pouco */ }
  if (espera && vez === vigiaVez) vigiaTimer = setTimeout(vigiarDownloads, espera);
}

// Anima as barras sem porcentagem e o giro do "processando" sem depender da rede.
if (!semMovimento) {
  setInterval(() => {
    quadro++;
    for (const d of ultimaLista) {
      if (d.estado === "processando" || (d.estado === "baixando" && d.progresso == null)) {
        const li = linhas.get(d.id);
        if (li) desenharBarra(li._barra, d);
      }
    }
  }, 140);
}

/* ------------------------------------------------------------------ presença (o .exe fecha junto com a janela) */

const idPagina = Math.random().toString(36).slice(2, 12);
const pingar = () => api(`ping?p=${idPagina}`).catch(() => {});
setInterval(pingar, 5000);
pingar();
window.addEventListener("pagehide", () => {
  fetch("/api/tchau", {
    method: "POST", keepalive: true,
    headers: { "X-VideoConvert": "1", "Content-Type": "application/json" },
    body: JSON.stringify({ p: idPagina }),
  }).catch(() => {});
});
// Voltou do cache de navegação (botão voltar): volta a avisar que está aberta.
window.addEventListener("pageshow", (ev) => { if (ev.persisted) pingar(); });

/* ------------------------------------------------------------------ início */

api("config").then(aplicarConfig).catch((e) => mostrarAviso(e.message));
vigiarDownloads();
