/* rsl·tool — SPA estática, sem dependências.
 * Roteador por hash, helper h() para criar elementos, wrapper de fetch com X-Revisor.
 * Toda a interface em português (Brasil).
 */
'use strict';

/* =========================================================================
 * Utilidades
 * ========================================================================= */

const $ = (sel, root = document) => root.querySelector(sel);

/** Cria um elemento. attrs: class, style(obj), on*, props (value/checked/...), demais viram atributos. */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k === 'html') el.innerHTML = v;
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === 'value' || k === 'checked' || k === 'selected' || k === 'indeterminate') el[k] = v;
      else el.setAttribute(k, v === true ? '' : String(v));
    }
  }
  append(el, kids);
  return el;
}
function append(el, kids) {
  for (const k of kids) {
    if (k == null || k === false || k === true) continue;
    if (Array.isArray(k)) append(el, k);
    else el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}

/** append/replaceChildren que ignoram null/false e achatam arrays. */
const add = (el, ...kids) => append(el, kids);
const put = (el, ...kids) => { el.replaceChildren(); return append(el, kids); };

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);
const reEsc = (s) => s.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&');
const fold = (s) => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const nf = new Intl.NumberFormat('pt-BR');
const fmtN = (n) => (n == null || n === '' ? '—' : nf.format(n));
const pct = (a, b) => (b ? Math.round((a / b) * 1000) / 10 : 0);
const clone = (o) => JSON.parse(JSON.stringify(o ?? null));

const p2 = (n) => String(n).padStart(2, '0');
function fmtDate(s, withTime = true) {
  if (!s) return '—';
  const str = String(s);
  // Carimbos com hora vêm do backend em UTC sem fuso (CONTRATO §3): exibe no fuso local.
  if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(str)) {
    const dt = new Date(str.replace(' ', 'T') + (/(Z|[+-]\d{2}:?\d{2})$/.test(str) ? '' : 'Z'));
    if (!Number.isNaN(dt.getTime())) {
      const d = `${p2(dt.getDate())}/${p2(dt.getMonth() + 1)}/${dt.getFullYear()}`;
      return withTime ? `${d} ${p2(dt.getHours())}:${p2(dt.getMinutes())}` : d;
    }
  }
  const m = str.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : str;
}
/** Data local (não UTC) no formato AAAA-MM-DD. */
const today = () => { const d = new Date(); return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`; };
const isTyping = (t) => !!t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

const DEC_LABEL = { incluir: 'Incluído', excluir: 'Excluído', duvida: 'Dúvida' };

/* =========================================================================
 * Preferências locais
 * ========================================================================= */

const store = {
  get(k, d = null) { try { const v = localStorage.getItem('rsl.' + k); return v == null ? d : v; } catch { return d; } },
  set(k, v) { try { localStorage.setItem('rsl.' + k, v); } catch { /* ignora */ } },
};
/** Cabeçalhos HTTP só aceitam Latin-1; caracteres fora disso viram "?". */
const revisor = () => (store.get('revisor', '') || '').replace(/[^ -ÿ]/g, '?').trim();

/* =========================================================================
 * Toast e API
 * ========================================================================= */

function toast(msg, kind = 'info', ms = 3800) {
  const box = $('#toasts');
  const t = h('div', { class: 'toast' + (kind === 'erro' ? ' erro' : ''), role: kind === 'erro' ? 'alert' : null }, msg);
  add(box, t);
  while (box.children.length > 3) box.firstElementChild.remove();
  setTimeout(() => t.remove(), kind === 'erro' ? ms + 2400 : ms);
}

class ApiError extends Error {
  constructor(msg, status) { super(msg); this.status = status; }
}

function detailText(d) {
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) return d.map((x) => (x && x.msg ? `${(x.loc || []).slice(1).join('.')}: ${x.msg}` : JSON.stringify(x))).join('; ');
  return JSON.stringify(d);
}

/**
 * fetch com X-Revisor; erros {detail} viram toast (a menos que quiet).
 * opts: method, body (JSON), form (FormData), text (resposta como texto), quiet
 */
async function api(path, opts = {}) {
  const { method = 'GET', body, form, text = false, quiet = false } = opts;
  const headers = {};
  const rev = revisor();
  if (rev) headers['X-Revisor'] = rev;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  let res;
  try {
    res = await fetch(path, { method, headers, body: payload, cache: 'no-store' });
  } catch (e) {
    const err = new ApiError('Sem conexão com o servidor local. O comando "rsl serve" está rodando?', 0);
    if (!quiet) toast(err.message, 'erro');
    throw err;
  }
  if (!res.ok) {
    let msg = `Erro ${res.status} em ${path}`;
    try { const j = await res.json(); if (j && j.detail != null) msg = detailText(j.detail); } catch { /* corpo não JSON */ }
    const err = new ApiError(msg, res.status);
    if (!quiet) toast(msg, 'erro');
    throw err;
  }
  if (text) return res.text();
  if (res.status === 204) return null;
  const ct = res.headers.get('content-type') || '';
  return ct.includes('json') ? res.json() : res.text();
}

/* =========================================================================
 * Componentes pequenos
 * ========================================================================= */

const btn = (label, attrs = {}, ...kids) => h('button', { type: 'button', class: 'btn', ...attrs }, label, ...kids);
const kbd = (k) => h('kbd', null, k);
const tag = (txt, cls = '') => h('span', { class: 'tag ' + cls }, txt);
const empty = (title, text, ...actions) =>
  h('div', { class: 'empty' }, h('strong', null, title), text ? h('p', null, text) : null, actions.length ? h('div', { class: 'row' }, actions) : null);
const okMark = (ok) => (ok ? h('span', { class: 'ok-mark', 'aria-label': 'ok' }, '✓') : h('span', { class: 'fail-mark', 'aria-label': 'falhou' }, '✗'));
const errBox = (e) => h('div', { class: 'err-box' }, e && e.message ? e.message : String(e));

function table(head, rows, opts = {}) {
  return h('div', { class: 'table-wrap' },
    h('table', null,
      opts.caption ? h('caption', { class: 'sr-only' }, opts.caption) : null,
      h('thead', null, h('tr', null, head.map((c) => (typeof c === 'string' ? h('th', { scope: 'col' }, c) : h('th', { scope: 'col', class: c.cls }, c.t))))),
      h('tbody', null, rows)));
}

function pageShell(title, sub, ...right) {
  return h('header', { class: 'page-head' },
    h('div', null, h('h1', null, title), sub ? h('p', { class: 'sub' }, sub) : null),
    right.length ? h('div', { class: 'row' }, right) : null);
}

function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name });
  add(document.body, a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/* =========================================================================
 * Casca: navegação, revisor, tema
 * ========================================================================= */

const NAV = [
  { path: '', label: 'Visão geral' },
  { path: 'protocolo', label: 'Protocolo' },
  { path: 'buscas', label: 'Buscas' },
  { path: 'duplicatas', label: 'Duplicatas', count: 'suspeitas_pendentes' },
  { path: 'triagem', label: 'Triagem', count: 'pendentes_ta' },
  { path: 'prisma', label: 'PRISMA' },
  { path: 'controles', label: 'Controles' },
  { path: 'auditoria', label: 'Auditoria' },
];

function buildNav() {
  $('#nav').replaceChildren(...NAV.map((n) =>
    h('li', null, h('a', { href: '#/' + n.path, 'data-path': n.path },
      h('span', null, n.label), n.count ? h('span', { class: 'count', 'data-count': n.count }) : null))));
}

let statusCache = null;
async function refreshCounts() {
  try {
    statusCache = await api('/api/status', { quiet: true });
    const c = statusCache.contagens || {};
    for (const el of document.querySelectorAll('[data-count]')) {
      const v = c[el.dataset.count];
      el.textContent = v ? fmtN(v) : '';
    }
    if (!store.get('revisor') && statusCache.review && statusCache.review.revisor_principal) {
      $('#revisor').placeholder = statusCache.review.revisor_principal;
    }
  } catch { /* servidor fora do ar: o toast aparece na página */ }
}
let countsTimer = 0;
const refreshCountsSoon = () => { clearTimeout(countsTimer); countsTimer = setTimeout(refreshCounts, 900); };

function setupShell() {
  buildNav();
  const rev = $('#revisor');
  rev.value = store.get('revisor', '');
  rev.addEventListener('change', () => {
    store.set('revisor', rev.value.trim());
    toast(rev.value.trim() ? `Revisor: ${rev.value.trim()}` : 'Revisor: padrão do projeto');
  });
  rev.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === 'Escape') rev.blur(); });

  const tema = $('#tema');
  const sync = () => {
    const dark = document.documentElement.dataset.theme === 'escuro';
    tema.textContent = dark ? 'Tema claro' : 'Tema escuro';
    tema.setAttribute('aria-pressed', String(dark));
  };
  tema.addEventListener('click', () => {
    const dark = document.documentElement.dataset.theme !== 'escuro';
    if (dark) document.documentElement.dataset.theme = 'escuro'; else delete document.documentElement.dataset.theme;
    store.set('tema', dark ? 'escuro' : 'claro');
    sync();
  });
  sync();
  $('#skip').addEventListener('click', () => $('#main').focus());
}

/* =========================================================================
 * Roteador
 * ========================================================================= */

const routes = {};
let current = { token: 0, keys: null, cleanup: null };

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [p, qs] = raw.split('?');
  return { path: (p || '').split('/')[0], params: new URLSearchParams(qs || '') };
}

async function route() {
  if (current.cleanup) { try { current.cleanup(); } catch { /* ignora */ } }
  const token = current.token + 1;
  current = { token, keys: null, cleanup: null };
  const { path, params } = parseHash();
  for (const a of document.querySelectorAll('#nav a')) {
    if (a.dataset.path === path) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  }
  const label = (NAV.find((n) => n.path === path) || {}).label;
  document.title = label ? `${label} · rsl·tool` : 'rsl·tool';
  const main = $('#main');
  const root = h('div', { class: path === 'triagem' ? '' : 'page' });
  put(main, h('p', { class: 'loading' }, 'Carregando…'));
  const ctx = {
    root, params,
    alive: () => current.token === token,
    onKey: (fn) => { if (current.token === token) current.keys = fn; },
    onLeave: (fn) => { if (current.token === token) current.cleanup = fn; },
  };
  const page = routes[path] || pageNotFound;
  try {
    await page(ctx);
    if (!ctx.alive()) return;
    put(main, root);
  } catch (e) {
    if (!ctx.alive()) return;
    put(main, h('div', { class: 'page' }, pageShell(label || 'Erro'), errBox(e)));
  }
  window.scrollTo(0, 0);
  refreshCounts();
}

document.addEventListener('keydown', (e) => {
  if (!current.keys) return;
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  current.keys(e);
});

async function pageNotFound({ root }) {
  add(root, pageShell('Página não encontrada'), empty('Este endereço não existe.', null, h('a', { class: 'btn', href: '#/' }, 'Ir para a visão geral')));
}

/* =========================================================================
 * 1. Visão geral
 * ========================================================================= */

routes[''] = async function pageVisao({ root }) {
  const [st, pr] = await Promise.all([api('/api/status'), api('/api/prisma', { quiet: true }).catch((e) => e)]);
  const c = st.contagens || {};
  const triados = (c.ativos || 0) - (c.pendentes_ta || 0);
  const tiles = [
    ['Identificados', c.identificados, 'registros importados', '#/buscas'],
    ['Duplicatas', c.duplicatas, 'removidas', '#/duplicatas'],
    ['Triados / ativos', c.ativos, 'registros após deduplicação', '#/triagem?filtro=todos'],
    ['Pendentes', c.pendentes_ta, 'sem decisão (TA)', '#/triagem'],
    ['Incluídos', c.incluidos_ta, 'triagem TA', '#/triagem?filtro=incluidos'],
    ['Excluídos', c.excluidos_ta, 'triagem TA', '#/triagem?filtro=excluidos'],
    ['Dúvidas', c.duvidas_ta, 'vão ao texto completo', '#/triagem?filtro=duvidas'],
    ['Suspeitas pendentes', c.suspeitas_pendentes, 'pares a revisar', '#/duplicatas'],
  ];
  const prot = st.protocolo || {};

  add(root, 
    pageShell('Visão geral', (st.review && st.review.titulo) || 'Revisão sistemática',
      h('span', { class: 'tag mono' }, `protocolo v${prot.numero ?? '—'}`)),
    h('section', { class: 'tiles', 'aria-label': 'Contagens' },
      tiles.map(([k, v, hint, href]) => h('div', { class: 'tile' },
        h('a', { href }, h('div', { class: 'k' }, k), h('div', { class: 'v num' }, fmtN(v ?? 0)), h('div', { class: 'h' }, hint))))),
  );

  // progresso
  const p = pct(triados, c.ativos || 0);
  add(root, h('section', { class: 'section' },
    h('div', { class: 'section-head' }, h('h2', null, 'Progresso da triagem por título e resumo'),
      h('span', { class: 'muted num' }, `${fmtN(triados)} de ${fmtN(c.ativos || 0)} · ${String(p).replace('.', ',')}%`)),
    h('div', { class: 'progress', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': p, 'aria-label': 'Progresso da triagem' },
      h('i', { style: { width: p + '%' } }))));

  // invariantes + próximos passos
  let invNode;
  if (pr instanceof Error) invNode = errBox(pr);
  else {
    const inv = pr.invariantes || [];
    const nok = inv.filter((i) => !i.ok).length;
    invNode = h('div', { class: 'stack' },
      h('p', { class: nok ? 'bad' : 'muted' }, inv.length ? (nok ? `${nok} de ${inv.length} invariantes falham.` : `Todas as ${inv.length} invariantes do PRISMA conferem.`) : 'Nenhuma invariante calculada.'),
      invariantsList(inv));
  }
  const steps = [];
  if (!c.identificados) steps.push(h('li', null, h('span', null, h('a', { href: '#/buscas' }, 'Importe o arquivo exportado da base'), ' (BibTeX, RIS ou CSV) na execução de busca correspondente.')));
  if (c.suspeitas_pendentes) steps.push(h('li', null, h('span', null, h('a', { href: '#/duplicatas' }, `Revise ${fmtN(c.suspeitas_pendentes)} duplicata(s) suspeita(s)`), ' antes de avançar na triagem.')));
  if (c.pendentes_ta) steps.push(h('li', null, h('span', null, h('a', { href: '#/triagem' }, `Continue a triagem: ${fmtN(c.pendentes_ta)} registro(s) pendente(s)`), '.')));
  if (c.identificados && !c.pendentes_ta) steps.push(h('li', null, h('span', null, 'Triagem concluída. ', h('a', { href: '#/prisma' }, 'Confira o diagrama PRISMA'), ' e exporte o log em ', h('a', { href: '#/auditoria' }, 'Auditoria'), '.')));
  steps.push(h('li', null, h('span', null, h('a', { href: '#/controles' }, 'Verifique o recall dos artigos de controle'), ' por base.')));
  steps.push(h('li', null, h('span', null, 'Faça um ', h('a', { href: '/api/export/backup.zip', download: '' }, 'backup completo (.zip)'), ' ao fim de cada sessão.')));

  add(root, h('div', { class: 'two-col' },
    h('section', { class: 'section' }, h('div', { class: 'section-head' }, h('h2', null, 'Invariantes do PRISMA'), h('a', { href: '#/prisma', class: 'small' }, 'ver diagrama')), invNode),
    h('section', { class: 'section' }, h('h2', null, 'Próximos passos'), h('ol', { class: 'steps' }, steps),
      h('p', { class: 'muted small' }, `Protocolo vigente v${prot.numero ?? '—'}, de ${fmtDate(prot.criado_em, false)}.`))));
};

function invariantsList(inv) {
  if (!inv.length) return null;
  return h('ul', { class: 'inv-list' }, inv.map((i) =>
    h('li', { class: i.ok ? '' : 'fail' },
      okMark(i.ok), h('span', { class: 'name' }, i.nome),
      h('span', { class: 'expr' }, i.expressao || ''),
      i.detalhe ? h('span', { class: 'det ' + (i.ok ? 'muted' : 'bad') }, i.detalhe) : null)));
}

/* =========================================================================
 * 2. Protocolo
 * ========================================================================= */

const PICOC = [['populacao', 'População'], ['intervencao', 'Intervenção'], ['comparacao', 'Comparação'], ['resultado', 'Resultado (outcome)'], ['contexto', 'Contexto']];

routes['protocolo'] = async function pageProtocolo(ctx) {
  const { root, params } = ctx;
  const vParam = params.get('v');
  const editing = params.get('editar') === '1';
  const [vigente, versoes] = await Promise.all([api('/api/protocolo'), api('/api/protocolo/versoes')]);
  let shown = vigente;
  if (vParam && Number(vParam) !== vigente.numero) shown = await api('/api/protocolo/versoes/' + encodeURIComponent(vParam));
  const isOld = shown.numero !== vigente.numero;

  const hist = h('aside', { class: 'stack', 'aria-label': 'Histórico de versões' },
    h('h3', null, 'Versões'),
    h('ul', { class: 'versions' }, versoes.map((v) =>
      h('li', null, h('a', { href: v.numero === vigente.numero ? '#/protocolo' : `#/protocolo?v=${v.numero}`, 'aria-current': v.numero === shown.numero && !editing ? 'true' : null },
        h('span', { class: 'vn' }, `v${v.numero}`), ' ', h('span', { class: 'muted small' }, fmtDate(v.criado_em)),
        v.numero === vigente.numero ? h('span', { class: 'muted small' }, ' · vigente') : null,
        h('span', { class: 'vj' }, v.justificativa || '—'))))));

  if (editing) {
    add(root, pageShell('Editar protocolo', `Partindo da versão v${vigente.numero}. Salvar cria a versão v${vigente.numero + 1}.`,
      h('a', { class: 'btn', href: '#/protocolo' }, 'Cancelar')));
    add(root, h('div', { class: 'proto' }, protocolEditor(vigente), hist));
    return;
  }

  add(root, pageShell(
    (shown.conteudo && shown.conteudo.titulo) || 'Protocolo',
    `Versão v${shown.numero} · ${fmtDate(shown.criado_em)}${shown.justificativa ? ' · ' + shown.justificativa : ''}`,
    isOld ? h('a', { class: 'btn', href: '#/protocolo' }, 'Ver vigente') : h('a', { class: 'btn primary', href: '#/protocolo?editar=1' }, 'Editar protocolo')));
  if (isOld) add(root, h('p', { class: 'notice' }, `Visualizando a versão v${shown.numero} (somente leitura). A versão vigente é v${vigente.numero}.`));
  add(root, h('div', { class: 'proto' }, protocolView(shown.conteudo || {}), hist));
};

function protocolView(p) {
  const sec = (title, ...body) => h('section', null, h('h2', null, title), ...body);
  const deflist = (items, extra) => (items && items.length
    ? h('div', { class: 'deflist' }, items.flatMap((it) => [h('div', { class: 'k' }, it.codigo || it.id), h('div', { class: 'v' }, it.texto, extra ? extra(it) : null)]))
    : h('p', { class: 'muted' }, 'Nada cadastrado.'));
  const q = p.qualidade || {};
  const termos = p.termos || {};
  return h('div', { class: 'proto-body' },
    p.objetivo ? sec('Objetivo', h('p', { class: 'lead' }, p.objetivo)) : null,
    sec('Questões de pesquisa', deflist(p.rqs)),
    sec('PICOC', table(['Elemento', 'Definição'], PICOC.map(([k, l]) => h('tr', null, h('td', { class: 'nowrap' }, l), h('td', null, (p.picoc || {})[k] || '—'))))),
    sec('Bases de dados', (p.bases || []).length
      ? table(['Base', 'Status', 'Observação'], p.bases.map((b) => h('tr', null, h('td', null, b.nome), h('td', null, tag(b.status || '—', b.status === 'executada' ? 'solid' : '')), h('td', { class: 'muted' }, b.observacao || ''))))
      : h('p', { class: 'muted' }, 'Nenhuma base cadastrada.')),
    sec('Critérios de inclusão', deflist(p.criterios_inclusao)),
    sec('Critérios de exclusão', deflist(p.criterios_exclusao, (it) => (it.pendente ? [' ', tag('pendente', 'bad')] : null))),
    sec('Avaliação de qualidade',
      h('p', { class: 'muted' }, 'Sim = 1, Parcial = 0,5, Não = 0. Ponto de corte: ', h('strong', { class: 'num', style: { color: 'var(--fg)' } }, q.corte != null ? `≥ ${String(q.corte).replace('.', ',')}` : 'a definir'),
        q.itens ? ` de ${q.itens.length}.` : '.'),
      deflist(q.itens)),
    sec('Formulário de extração', (p.extracao || []).length
      ? table(['Campo', 'Tipo', 'Opções', 'RQ'], p.extracao.map((f) => h('tr', null, h('td', null, f.campo), h('td', { class: 'mono nowrap' }, f.tipo || ''), h('td', { class: 'muted' }, (f.opcoes || []).join(', ') || '—'), h('td', { class: 'mono nowrap' }, f.rq || '—'))))
      : h('p', { class: 'muted' }, 'Nenhum campo cadastrado.')),
    sec('Termos destacados na triagem',
      h('div', null, h('p', { class: 'label', style: { marginBottom: '6px' } }, 'Inclusão'), (termos.inclusao || []).map((t) => h('span', { class: 'chip inc' }, t))),
      h('div', null, h('p', { class: 'label', style: { marginBottom: '6px' } }, 'Exclusão'), (termos.exclusao || []).map((t) => h('span', { class: 'chip exc' }, t)))),
    sec('Artigos de controle', (p.controles || []).length
      ? table(['Código', 'Referência', 'Título', 'Ano'], p.controles.map((c) => h('tr', null, h('td', { class: 'code' }, c.codigo), h('td', null, c.referencia), h('td', { class: 'muted' }, c.titulo || ''), h('td', { class: 'num' }, c.ano || ''))))
      : h('p', { class: 'muted' }, 'Nenhum controle cadastrado.')),
  );
}

/** Editor de lista genérico: fields = [{key,label,type:'text'|'area'|'check'|'number'|'csv',w}] */
function listEditor(arr, fields, blank, onChange) {
  const wrap = h('div', { class: 'editor-list' });
  const cols = fields.map((f) => f.w || (f.type === 'check' ? 'auto' : 'minmax(0,1fr)')).join(' ') + ' auto';
  const render = () => {
    put(wrap, 
      ...arr.map((item, i) => h('div', { class: 'editor-row', style: { gridTemplateColumns: cols } },
        fields.map((f) => fieldInput(item, f, i)),
        btn('Remover', { class: 'btn ghost sm rm', 'aria-label': `Remover item ${i + 1}`, onclick: () => { arr.splice(i, 1); render(); onChange && onChange(); } }))),
      h('div', null, btn('+ Adicionar', { class: 'btn sm', onclick: () => { arr.push(blank(arr)); render(); onChange && onChange(); const ins = wrap.querySelectorAll('input,textarea'); const last = ins[ins.length - fields.length] || ins[ins.length - 1]; last && last.focus(); } })));
  };
  const fieldInput = (item, f, i) => {
    const lab = `${f.label} (item ${i + 1})`;
    if (f.type === 'check') return h('label', { class: 'check', style: { height: '32px' } }, h('input', { type: 'checkbox', checked: !!item[f.key], onchange: (e) => { item[f.key] = e.target.checked; } }), f.label);
    if (f.type === 'area') return h('textarea', { rows: 1, 'aria-label': lab, placeholder: f.label, value: item[f.key] || '', oninput: (e) => { item[f.key] = e.target.value; autoGrow(e.target); } });
    if (f.type === 'number') return h('input', { type: 'number', 'aria-label': lab, placeholder: f.label, value: item[f.key] ?? '', oninput: (e) => { item[f.key] = e.target.value === '' ? null : Number(e.target.value); } });
    if (f.type === 'csv') return h('input', { type: 'text', 'aria-label': lab, placeholder: f.label + ' (separadas por vírgula)', value: (item[f.key] || []).join(', '), oninput: (e) => { item[f.key] = splitCsv(e.target.value); } });
    return h('input', { type: 'text', class: f.mono ? 'mono' : '', 'aria-label': lab, placeholder: f.label, value: item[f.key] ?? '', oninput: (e) => { item[f.key] = e.target.value; } });
  };
  render();
  requestAnimationFrame(() => wrap.querySelectorAll('textarea').forEach(autoGrow));
  return wrap;
}
const splitCsv = (s) => s.split(',').map((x) => x.trim()).filter(Boolean);
function autoGrow(t) { t.style.height = 'auto'; t.style.height = Math.max(32, t.scrollHeight + 2) + 'px'; }
const nextCode = (arr, key, prefix) => {
  let max = 0;
  for (const it of arr) { const m = String(it[key] || '').match(/(\d+)$/); if (m) max = Math.max(max, Number(m[1])); }
  return prefix + (max + 1);
};

function protocolEditor(vig) {
  let draft = clone(vig.conteudo || {});
  const norm = () => {
    for (const k of ['rqs', 'bases', 'criterios_inclusao', 'criterios_exclusao', 'extracao', 'controles']) if (!Array.isArray(draft[k])) draft[k] = [];
    draft.picoc = draft.picoc || {};
    draft.qualidade = draft.qualidade || { itens: [], corte: null };
    if (!Array.isArray(draft.qualidade.itens)) draft.qualidade.itens = [];
    draft.termos = draft.termos || { inclusao: [], exclusao: [] };
  };
  norm();
  const body = h('div', { class: 'proto-body', style: { gap: '0' } });
  const block = (title, hint, ...kids) => h('section', { class: 'editor-block' }, h('h2', null, title), hint ? h('p', { class: 'muted small' }, hint) : null, ...kids);

  const renderAll = () => {
    put(body, 
      block('Identificação', null,
        h('div', { class: 'form-grid' },
          h('label', { class: 'field wide' }, h('span', null, 'Título'), h('input', { type: 'text', value: draft.titulo || '', oninput: (e) => { draft.titulo = e.target.value; } })),
          h('label', { class: 'field wide' }, h('span', null, 'Objetivo'), h('textarea', { rows: 3, value: draft.objetivo || '', oninput: (e) => { draft.objetivo = e.target.value; } })))),
      block('Questões de pesquisa', null, listEditor(draft.rqs, [{ key: 'id', label: 'ID', w: '72px', mono: true }, { key: 'texto', label: 'Questão', type: 'area' }], (a) => ({ id: nextCode(a, 'id', 'RQ'), texto: '' }))),
      block('PICOC', null, h('div', { class: 'form-grid' }, PICOC.map(([k, l]) =>
        h('label', { class: 'field wide' }, h('span', null, l), h('input', { type: 'text', value: draft.picoc[k] || '', oninput: (e) => { draft.picoc[k] = e.target.value; } }))))),
      block('Bases de dados', null, listEditor(draft.bases, [{ key: 'nome', label: 'Base', w: '180px' }, { key: 'status', label: 'Status', w: '130px' }, { key: 'observacao', label: 'Observação' }], () => ({ nome: '', status: 'pendente', observacao: '' }))),
      block('Critérios de inclusão', null, listEditor(draft.criterios_inclusao, [{ key: 'codigo', label: 'Código', w: '72px', mono: true }, { key: 'texto', label: 'Critério', type: 'area' }], (a) => ({ codigo: nextCode(a, 'codigo', 'IC'), texto: '' }))),
      block('Critérios de exclusão', 'São os motivos de exclusão da triagem. As teclas 1–9 seguem esta ordem.',
        listEditor(draft.criterios_exclusao, [{ key: 'codigo', label: 'Código', w: '72px', mono: true }, { key: 'texto', label: 'Critério', type: 'area' }, { key: 'pendente', label: 'pendente', type: 'check' }], (a) => ({ codigo: nextCode(a, 'codigo', 'EC'), texto: '', pendente: false }))),
      block('Avaliação de qualidade', null,
        h('label', { class: 'field', style: { maxWidth: '200px' } }, h('span', null, 'Ponto de corte'), h('input', { type: 'number', step: '0.5', min: '0', value: draft.qualidade.corte ?? '', oninput: (e) => { draft.qualidade.corte = e.target.value === '' ? null : Number(e.target.value); } })),
        listEditor(draft.qualidade.itens, [{ key: 'codigo', label: 'Código', w: '72px', mono: true }, { key: 'texto', label: 'Pergunta', type: 'area' }], (a) => ({ codigo: nextCode(a, 'codigo', 'QA'), texto: '' }))),
      block('Formulário de extração', null, listEditor(draft.extracao, [{ key: 'campo', label: 'Campo', w: 'minmax(0,1.2fr)' }, { key: 'tipo', label: 'Tipo', w: '110px', mono: true }, { key: 'opcoes', label: 'Opções', type: 'csv', w: 'minmax(0,1.6fr)' }, { key: 'rq', label: 'RQ', w: '72px', mono: true }], () => ({ campo: '', tipo: 'texto', opcoes: [], rq: '' }))),
      block('Termos destacados', 'Separados por vírgula. Sem distinção de maiúsculas.',
        h('div', { class: 'form-grid' },
          h('label', { class: 'field wide' }, h('span', null, 'Inclusão (verde)'), h('textarea', { rows: 3, value: (draft.termos.inclusao || []).join(', '), oninput: (e) => { draft.termos.inclusao = splitCsv(e.target.value); } })),
          h('label', { class: 'field wide' }, h('span', null, 'Exclusão (vermelho)'), h('textarea', { rows: 3, value: (draft.termos.exclusao || []).join(', '), oninput: (e) => { draft.termos.exclusao = splitCsv(e.target.value); } })))),
      block('Artigos de controle', null, listEditor(draft.controles, [{ key: 'codigo', label: 'Código', w: '64px', mono: true }, { key: 'referencia', label: 'Referência' }, { key: 'titulo', label: 'Título' }, { key: 'doi', label: 'DOI', w: '140px', mono: true }, { key: 'ano', label: 'Ano', type: 'number', w: '80px' }], (a) => ({ codigo: nextCode(a, 'codigo', 'C'), referencia: '', titulo: '', doi: '', ano: null }))),
      advanced,
    );
  };

  // avançado (JSON)
  const jsonArea = h('textarea', { class: 'mono', rows: 18, spellcheck: 'false', 'aria-label': 'Conteúdo do protocolo em JSON' });
  const advanced = h('details', { class: 'editor-block', ontoggle: (e) => { if (e.target.open) jsonArea.value = JSON.stringify(draft, null, 2); } },
    h('summary', { style: { cursor: 'pointer' } }, h('h2', { style: { display: 'inline' } }, 'Avançado (JSON)')),
    h('p', { class: 'muted small' }, 'Edição direta do conteúdo completo. "Aplicar" substitui os campos acima.'),
    jsonArea,
    h('div', null, btn('Aplicar JSON', { onclick: () => {
      try {
        const v = JSON.parse(jsonArea.value);
        if (!v || typeof v !== 'object' || Array.isArray(v)) throw new Error('o conteúdo deve ser um objeto JSON');
        draft = v; norm(); renderAll(); toast('JSON aplicado ao rascunho.');
      } catch (e) { toast('JSON inválido: ' + e.message, 'erro'); }
    } })));

  const just = h('textarea', { rows: 2, placeholder: 'Justificativa da mudança (obrigatória)', 'aria-label': 'Justificativa', 'aria-required': 'true' });
  const save = btn('Salvar nova versão', { class: 'btn primary', disabled: true });
  just.addEventListener('input', () => { save.disabled = !just.value.trim(); });
  save.addEventListener('click', async () => {
    if (!just.value.trim()) { just.focus(); return; }
    if (advanced.open) {
      try { const v = JSON.parse(jsonArea.value); if (JSON.stringify(v) !== JSON.stringify(draft)) { toast('O JSON avançado tem alterações não aplicadas. Clique em "Aplicar JSON" ou feche a seção.', 'erro'); return; } } catch { toast('O JSON avançado está inválido.', 'erro'); return; }
    }
    save.disabled = true;
    try {
      const r = await api('/api/protocolo', { method: 'POST', body: { conteudo: draft, justificativa: just.value.trim() } });
      toast(`Protocolo salvo como v${r.numero ?? ''}.`);
      if (parseHash().path === 'protocolo') location.hash = '#/protocolo';
    } catch { save.disabled = false; }
  });

  renderAll();
  return h('div', { class: 'stack', style: { gap: '0' } }, body,
    h('div', { class: 'savebar' }, h('label', { class: 'field grow' }, h('span', null, 'Justificativa'), just), save));
}

/* =========================================================================
 * 3. Buscas
 * ========================================================================= */

routes['buscas'] = async function pageBuscas(ctx) {
  const { root } = ctx;
  const [fontes, buscas, strings] = await Promise.all([api('/api/fontes'), api('/api/buscas'), api('/api/strings')]);
  const resultBox = h('div');

  const reload = () => route();

  // ---- execuções
  const fileInput = h('input', { type: 'file', accept: '.bib,.ris,.csv,.txt', class: 'sr-only', tabindex: '-1', 'aria-hidden': 'true' });
  let targetRun = null;
  fileInput.addEventListener('change', async () => {
    const f = fileInput.files && fileInput.files[0];
    if (!f || !targetRun) return;
    const run = targetRun;
    put(resultBox, h('div', { class: 'panel soft' }, `Importando ${f.name}…`));
    const fd = new FormData(); fd.append('arquivo', f, f.name);
    try {
      const r = await api(`/api/buscas/${run.id}/importar`, { method: 'POST', form: fd, quiet: true });
      put(resultBox, importResult(r, run, f.name));
      toast(`${fmtN(r.importados)} registro(s) importado(s).`);
      const fresh = await api('/api/buscas');
      put(runsHolder, runsTable(fresh));
      refreshCounts();
    } catch (e) {
      const msg = e.status === 409 ? `Arquivo já importado. ${e.message}` : e.message;
      put(resultBox, h('div', { class: 'err-box', role: 'alert' }, h('strong', null, e.status === 409 ? 'Arquivo já importado' : 'Falha na importação'), h('p', null, msg)));
      if (e.status !== 409) toast(e.message, 'erro');
    } finally { fileInput.value = ''; }
  });

  const runsTable = (list) => {
    if (!list.length) return empty('Nenhuma execução de busca registrada.', 'Registre abaixo a busca feita na interface da base (string exata, data e total informado). Depois importe o arquivo exportado.');
    return table(['Fonte', 'Data', { t: 'Informado', cls: 'n' }, { t: 'Importado', cls: 'n' }, '', 'Arquivo', 'SHA-256', 'Protocolo', ''],
      list.map((b) => h('tr', null,
        h('td', null, h('strong', { style: { fontWeight: 600 } }, b.fonte), b.filtros ? h('div', { class: 'muted small' }, b.filtros) : null),
        h('td', { class: 'nowrap' }, fmtDate(b.executado_em, false)),
        h('td', { class: 'n' }, fmtN(b.total_informado)),
        h('td', { class: 'n' }, b.arquivo_nome ? fmtN(b.total_importado) : '—'),
        h('td', null, b.arquivo_nome && b.divergencia ? h('span', { class: 'tag bad', title: 'Total importado difere do informado pela base' }, 'divergente') : (b.arquivo_nome ? h('span', { class: 'muted', title: 'Total confere' }, '✓') : null)),
        h('td', { class: 'mono small' }, b.arquivo_nome || h('span', { class: 'muted' }, 'sem arquivo')),
        h('td', { class: 'mono small', title: b.arquivo_sha256 || '' }, b.arquivo_sha256 ? b.arquivo_sha256.slice(0, 12) : '—'),
        h('td', { class: 'mono small' }, b.protocolo_numero != null ? 'v' + b.protocolo_numero : '—'),
        h('td', { class: 'n' }, b.arquivo_nome
          ? h('span', { class: 'muted small' }, b.formato || 'importado')
          : btn('Importar arquivo', { class: 'btn sm', onclick: () => { targetRun = b; fileInput.click(); } })))));
  };
  const runsHolder = h('div', null, runsTable(buscas));

  // ---- nova execução
  const runForm = (() => {
    const f = { fonte_id: h('select', { required: true }, fontes.map((x) => h('option', { value: x.id }, x.nome))),
      executado_em: h('input', { type: 'date', value: today(), required: true }),
      total_informado: h('input', { type: 'number', min: '0', required: true, placeholder: 'ex.: 596' }),
      filtros: h('input', { type: 'text', placeholder: 'ex.: 2015–2026; artigos e conferências; COMP' }),
      string: h('textarea', { class: 'mono', rows: 4, required: true, spellcheck: 'false', placeholder: 'String exatamente como executada na base' }) };
    const fill = () => {
      const fid = Number(f.fonte_id.value);
      // versão mais recente = a registrada por último (maior id); rótulos como "final" × "v5" não ordenam como texto
      const last = strings.filter((s) => s.fonte_id === fid).sort((a, b) => b.id - a.id)[0];
      if (last && !f.string.value) f.string.value = last.string;
    };
    f.fonte_id.addEventListener('change', () => { f.string.value = ''; fill(); });
    fill();
    const form = h('form', { class: 'panel stack', style: { gap: '12px' }, onsubmit: async (e) => {
      e.preventDefault();
      try {
        await api('/api/buscas', { method: 'POST', body: { fonte_id: Number(f.fonte_id.value), string: f.string.value.trim(), executado_em: f.executado_em.value, total_informado: Number(f.total_informado.value), filtros: f.filtros.value.trim() } });
        toast('Execução de busca registrada.'); reload();
      } catch { /* toast já exibido */ }
    } },
      h('div', { class: 'form-grid' },
        h('label', { class: 'field' }, h('span', null, 'Fonte'), f.fonte_id),
        h('label', { class: 'field' }, h('span', null, 'Data de execução'), f.executado_em),
        h('label', { class: 'field' }, h('span', null, 'Total informado pela base'), f.total_informado),
        h('label', { class: 'field wide' }, h('span', null, 'Filtros aplicados'), f.filtros),
        h('label', { class: 'field wide' }, h('span', null, 'String de busca'), f.string)),
      h('div', null, h('button', { type: 'submit', class: 'btn primary' }, 'Registrar execução')));
    return h('details', { class: 'form' }, h('summary', { class: 'btn' }, '+ Nova execução de busca'), form);
  })();

  // ---- strings por fonte
  const sourceBlock = (fonte) => {
    const list = strings.filter((s) => s.fonte_id === fonte.id);
    const f = {
      versao: h('input', { type: 'text', class: 'mono', placeholder: 'ex.: v6', required: true }),
      executado_em: h('input', { type: 'date', value: today() }),
      resultados: h('input', { type: 'number', min: '0', placeholder: 'nº de resultados' }),
      observacao: h('input', { type: 'text', placeholder: 'Mudança principal' }),
      string: h('textarea', { class: 'mono', rows: 4, required: true, spellcheck: 'false' }),
    };
    const form = h('form', { class: 'panel stack', style: { gap: '12px' }, onsubmit: async (e) => {
      e.preventDefault();
      try {
        await api('/api/strings', { method: 'POST', body: { fonte_id: fonte.id, versao: f.versao.value.trim(), string: f.string.value.trim(), executado_em: f.executado_em.value || null, resultados: f.resultados.value === '' ? null : Number(f.resultados.value), observacao: f.observacao.value.trim() } });
        toast(`Versão ${f.versao.value.trim()} registrada para ${fonte.nome}.`); reload();
      } catch { /* toast */ }
    } },
      h('div', { class: 'form-grid' },
        h('label', { class: 'field' }, h('span', null, 'Versão'), f.versao),
        h('label', { class: 'field' }, h('span', null, 'Data'), f.executado_em),
        h('label', { class: 'field' }, h('span', null, 'Resultados'), f.resultados),
        h('label', { class: 'field wide' }, h('span', null, 'Observação'), f.observacao),
        h('label', { class: 'field wide' }, h('span', null, 'String'), f.string)),
      h('div', null, h('button', { type: 'submit', class: 'btn primary' }, 'Salvar versão')));
    return h('div', { class: 'source-block' },
      h('div', { class: 'section-head' }, h('h2', null, fonte.nome, fonte.origem === 'outros' ? h('span', { class: 'muted small', style: { fontWeight: 400 } }, ' · outros métodos') : null),
        h('span', { class: 'muted small' }, list.length ? `${list.length} versão(ões)` : '')),
      list.length
        ? table(['Versão', 'Data', { t: 'Resultados', cls: 'n' }, 'Observação e string'], list.map((s) => h('tr', null,
          h('td', { class: 'code nowrap' }, s.versao),
          h('td', { class: 'nowrap' }, fmtDate(s.executado_em, false)),
          h('td', { class: 'n' }, fmtN(s.resultados)),
          h('td', { style: { width: '62%' } }, h('details', { class: 'str' },
            h('summary', null, s.observacao || h('span', { class: 'muted' }, 'sem observação'), ' ', h('span', { class: 'preview' }, s.string)),
            h('div', { class: 'str-text' }, s.string))))))
        : h('p', { class: 'muted' }, `Nenhuma string registrada para ${fonte.nome}.`),
      h('details', { class: 'form' }, h('summary', { class: 'btn sm' }, '+ Nova versão da string'), form));
  };

  // ---- nova fonte
  const novaFonte = (() => {
    const nome = h('input', { type: 'text', required: true, placeholder: 'ex.: Google Scholar' });
    const origem = h('select', null, h('option', { value: 'bases' }, 'bases de dados'), h('option', { value: 'outros' }, 'outros métodos'));
    return h('details', { class: 'form' }, h('summary', { class: 'btn sm' }, '+ Nova fonte'),
      h('form', { class: 'row', onsubmit: async (e) => { e.preventDefault(); try { await api('/api/fontes', { method: 'POST', body: { nome: nome.value.trim(), origem: origem.value } }); toast('Fonte adicionada.'); reload(); } catch { /* toast */ } } },
        nome, origem, h('button', { type: 'submit', class: 'btn primary' }, 'Adicionar')));
  })();

  add(root, 
    pageShell('Buscas', 'Registro de cada execução por base, com string exata, total informado e arquivo importado.'),
    h('section', { class: 'section' },
      h('div', { class: 'section-head' }, h('h2', null, 'Execuções de busca'), h('span', { class: 'muted small' }, 'Formatos aceitos: .bib, .ris, .csv, .txt')),
      resultBox, runsHolder, runForm, fileInput),
    h('section', { class: 'section' },
      h('div', { class: 'section-head' }, h('h2', null, 'Strings por base'), novaFonte),
      fontes.length ? h('div', { class: 'stack', style: { gap: '22px' } }, fontes.map(sourceBlock)) : empty('Nenhuma fonte cadastrada.', 'Adicione uma fonte (ex.: Scopus) para registrar strings e buscas.')),
  );
};

function importResult(r, run, nome) {
  const item = (k, v, cls) => h('div', null, h('div', { class: 'k' }, k), h('div', { class: 'v num ' + (cls || '') }, v));
  return h('div', { class: 'panel stack', style: { gap: '14px' }, role: 'status' },
    h('div', { class: 'section-head' }, h('h2', null, `Importação concluída — ${run.fonte}`), h('span', { class: 'mono small muted' }, nome)),
    h('div', { class: 'result-grid' },
      item('Importados', fmtN(r.importados)),
      item('Informado pela base', fmtN(r.total_informado)),
      item('Divergência', r.divergencia ? 'sim' : 'não', r.divergencia ? 'bad' : ''),
      item('Duplicatas automáticas', fmtN(r.duplicatas_automaticas)),
      item('Suspeitas', fmtN(r.suspeitas)),
      item('Controles marcados', fmtN(r.controles_marcados))),
    r.divergencia ? h('p', { class: 'bad' }, `O total importado (${fmtN(r.importados)}) difere do total informado pela base (${fmtN(r.total_informado)}). Confira a exportação.`) : null,
    (r.avisos || []).length ? h('div', null, h('p', { class: 'label' }, 'Avisos'), h('ul', { class: 'plain small' }, r.avisos.map((a) => h('li', null, a)))) : null,
    h('div', { class: 'row' },
      r.suspeitas ? h('a', { class: 'btn', href: '#/duplicatas' }, 'Revisar suspeitas') : null,
      h('a', { class: r.suspeitas ? 'btn' : 'btn primary', href: '#/triagem' }, 'Ir para a triagem')));
}

/* =========================================================================
 * 4. Duplicatas
 * ========================================================================= */

routes['duplicatas'] = async function pageDuplicatas(ctx) {
  const { root } = ctx;
  let [fila, links] = await Promise.all([api('/api/duplicatas/fila'), api('/api/duplicatas/links')]);
  const total0 = fila.length;
  let busy = false;
  const queueBox = h('section', { class: 'section', 'aria-live': 'polite' });
  const linksBox = h('section', { class: 'section' });

  const FIELDS = [['titulo', 'Título'], ['autores', 'Autores'], ['ano', 'Ano'], ['venue', 'Venue'], ['doi', 'DOI'], ['tipo', 'Tipo'], ['resumo', 'Resumo']];
  const normCmp = (v) => fold(v).replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

  const renderQueue = () => {
    if (!fila.length) {
      put(queueBox, empty(total0 ? 'Todas as suspeitas foram resolvidas.' : 'Nenhuma duplicata suspeita pendente.',
        total0 ? 'As contagens do PRISMA já refletem as decisões.' : 'Suspeitas aparecem aqui após importar arquivos com títulos parecidos (similaridade entre 0,85 e 0,95).',
        h('a', { class: 'btn primary', href: '#/triagem' }, 'Ir para a triagem')));
      return;
    }
    const c = fila[0];
    const cells = [];
    cells.push(h('div', { class: 'hdr' }, h('span', { class: 'muted small' }, 'Campo')),
      h('div', { class: 'hdr' }, h('span', null, 'A ', h('span', { class: 'muted small', style: { fontWeight: 400 } }, `#${c.a.id}`)), c.a.is_controle ? tag('controle') : null),
      h('div', { class: 'hdr side-b' }, h('span', null, 'B ', h('span', { class: 'muted small', style: { fontWeight: 400 } }, `#${c.b.id}`)), c.b.is_controle ? tag('controle') : null));
    for (const [k, l] of FIELDS) {
      let va = c.a[k], vb = c.b[k];
      const differs = normCmp(va) !== normCmp(vb);
      const show = (v) => {
        if (v == null || v === '') return h('span', { class: 'muted' }, '—');
        if (k === 'resumo') { const s = String(v); return h('span', { class: 'abs' }, s.length > 420 ? s.slice(0, 420).trimEnd() + '…' : s); }
        if (k === 'doi') return h('span', { class: 'mono' }, v);
        if (k === 'titulo') return h('strong', { style: { fontWeight: 600 } }, v);
        return String(v);
      };
      cells.push(h('div', { class: 'lab' + (differs ? ' diff-lab' : '') }, l),
        h('div', { class: differs ? 'diff' : '' }, show(va)),
        h('div', { class: 'side-b' + (differs ? ' diff' : '') }, show(vb)));
    }
    put(queueBox, 
      h('div', { class: 'section-head' },
        h('h2', null, 'Par suspeito'),
        h('span', { class: 'muted num' }, `${total0 - fila.length + 1} de ${total0}`, ' · similaridade ', h('strong', { style: { color: 'var(--fg)' } }, Number(c.score).toLocaleString('pt-BR', { maximumFractionDigits: 3 })), c.motivo ? ` · ${c.motivo}` : '')),
      h('div', { class: 'compare' }, cells),
      h('div', { class: 'row' },
        btn('Manter A', { class: 'btn primary', onclick: () => act('A') }, kbd('A')),
        btn('Manter B', { class: 'btn primary', onclick: () => act('B') }, kbd('B')),
        btn('São distintos', { onclick: () => act('D') }, kbd('D')),
        h('span', { class: 'muted small', style: { marginLeft: '8px' } }, 'Manter = mesclar o outro registro neste. Nada é apagado; dá para desfazer abaixo.')));
  };

  const act = async (k) => {
    if (busy || !fila.length) return;
    const c = fila[0];
    busy = true;
    try {
      if (k === 'D') await api(`/api/duplicatas/${c.id}/distintos`, { method: 'POST' });
      else await api(`/api/duplicatas/${c.id}/mesclar`, { method: 'POST', body: { manter_id: k === 'A' ? c.a.id : c.b.id } });
      toast(k === 'D' ? 'Marcados como distintos.' : `Mesclado: mantido ${k} (#${k === 'A' ? c.a.id : c.b.id}).`);
      fila.shift();
      renderQueue();
    } catch { return; /* toast */ } finally { busy = false; }
    // libera o teclado antes de recarregar a lista de mesclagens (senão a próxima tecla se perde)
    refreshCountsSoon();
    try { links = await api('/api/duplicatas/links'); renderLinks(); } catch { /* toast */ }
  };

  const renderLinks = () => {
    put(linksBox, 
      h('div', { class: 'section-head' }, h('h2', null, 'Mesclagens'), h('span', { class: 'muted small' }, `${links.filter((l) => !l.desfeito_em).length} ativa(s)`)),
      links.length ? table(['Mantido', 'Removido', 'Método', { t: 'Score', cls: 'n' }, 'Quando', ''], links.map((l) => h('tr', null,
        h('td', null, h('span', { class: 'muted small mono' }, `#${l.mantido.id} `), l.mantido.titulo),
        h('td', { class: l.desfeito_em ? 'muted' : '' }, h('span', { class: 'muted small mono' }, `#${l.removido.id} `), l.removido.titulo),
        h('td', { class: 'mono small nowrap' }, l.metodo),
        h('td', { class: 'n' }, l.score != null ? Number(l.score).toLocaleString('pt-BR', { maximumFractionDigits: 3 }) : '—'),
        h('td', { class: 'nowrap small' }, fmtDate(l.decidido_em)),
        h('td', { class: 'n' }, l.desfeito_em ? h('span', { class: 'muted small' }, 'desfeito ' + fmtDate(l.desfeito_em, false)) : btn('Desfazer', { class: 'btn sm', onclick: async (e) => {
          e.target.disabled = true;
          try { await api(`/api/duplicatas/links/${l.id}/desfazer`, { method: 'POST' }); toast('Mesclagem desfeita.'); links = await api('/api/duplicatas/links'); renderLinks(); refreshCountsSoon(); } catch { e.target.disabled = false; }
        } }))))) : h('p', { class: 'muted' }, 'Nenhuma mesclagem até agora.'));
  };

  ctx.onKey((e) => {
    if (isTyping(e.target)) return;
    const k = e.key.toUpperCase();
    if (k === 'A' || k === 'B' || k === 'D') { e.preventDefault(); act(k); }
  });

  renderQueue(); renderLinks();
  add(root, pageShell('Duplicatas', 'Pares com similaridade intermediária aguardando decisão manual.'), queueBox, linksBox);
};

/* =========================================================================
 * 5. Triagem
 * ========================================================================= */

/** Realce de termos: trabalha no texto cru e escapa cada pedaço (seguro para "I/O", "&" etc.). */
function makeHighlighter(termos) {
  const seen = new Set();
  const list = [];
  const push = (arr, cls, label) => { for (const raw of arr || []) { const t = String(raw).trim(); const k = t.toLowerCase(); if (t && !seen.has(k)) { seen.add(k); list.push({ t, k, cls, label }); } } };
  push(termos && termos.inclusao, 'hl-inc', 'termo de inclusão');
  push(termos && termos.exclusao, 'hl-exc', 'termo de exclusão');
  if (!list.length) return (s) => esc(s);
  list.sort((a, b) => b.t.length - a.t.length);
  const re = new RegExp(`(?<![\\p{L}\\p{N}])(?:${list.map((x) => reEsc(x.t)).join('|')})(?:e?s)?(?![\\p{L}\\p{N}])`, 'giu');
  const pick = (m) => { const low = m.toLowerCase(); return list.find((x) => low === x.k || low === x.k + 's' || low === x.k + 'es') || list.find((x) => low.startsWith(x.k)); };
  return (s) => {
    s = String(s ?? '');
    let out = '', last = 0;
    for (const m of s.matchAll(re)) {
      const x = pick(m[0]);
      out += esc(s.slice(last, m.index));
      out += x ? `<mark class="${x.cls}" title="${esc(x.label)}: ${esc(x.t)}">${esc(m[0])}</mark>` : esc(m[0]);
      last = m.index + m[0].length;
    }
    return out + esc(s.slice(last));
  };
}

const FILTERS = [
  ['pendentes', 'Pendentes', (r) => !r.decisao],
  ['todos', 'Todos', () => true],
  ['incluidos', 'Incluídos', (r) => r.decisao === 'incluir'],
  ['excluidos', 'Excluídos', (r) => r.decisao === 'excluir'],
  ['duvidas', 'Dúvidas', (r) => r.decisao === 'duvida'],
];

routes['triagem'] = async function pageTriagem(ctx) {
  const { root, params } = ctx;
  const [prot, fila] = await Promise.all([api('/api/protocolo'), api('/api/triagem/fila?fase=TA')]);
  const conteudo = prot.conteudo || {};
  const ecs = (conteudo.criterios_exclusao || []).slice(0, 9);
  const ecByCode = new Map(ecs.map((e) => [e.codigo, e]));
  const hl = makeHighlighter(conteudo.termos);

  if (!fila.length) {
    root.className = 'page';
    add(root, pageShell('Triagem', 'Título e resumo'),
      empty('Nenhum registro importado.', 'Vá em Buscas e importe o BibTeX do Scopus.', h('a', { class: 'btn primary', href: '#/buscas' }, 'Ir para Buscas')));
    return;
  }

  // ---------- estado
  const S = {
    fila,
    row: new Map(fila.map((r) => [r.id, r])),
    order: new Map(fila.map((r, i) => [r.id, i])),
    filtro: params.get('filtro') || store.get('triagem.filtro', 'pendentes'),
    view: [], pos: 0,
    cache: new Map(), inflight: new Map(),
    busy: false, overlay: null, last: null,
  };
  if (!FILTERS.some((f) => f[0] === S.filtro) && !/^ec:/.test(S.filtro)) S.filtro = 'pendentes';
  const filterFn = (key) => {
    if (key.startsWith('ec:')) { const code = key.slice(3); return (r) => r.decisao === 'excluir' && r.motivo === code; }
    return (FILTERS.find((f) => f[0] === key) || FILTERS[0])[2];
  };
  const computeView = () => { const fn = filterFn(S.filtro); S.view = S.fila.filter(fn).map((r) => r.id); };
  const curId = () => S.view[S.pos];
  const ensureInView = (id) => {
    let i = S.view.indexOf(id);
    if (i >= 0) return i;
    const ord = S.order.get(id);
    i = S.view.findIndex((x) => S.order.get(x) > ord);
    if (i < 0) i = S.view.length;
    S.view.splice(i, 0, id);
    return i;
  };

  // ---------- dados
  const fetchDetail = (id) => {
    if (S.cache.has(id)) return Promise.resolve(S.cache.get(id));
    if (S.inflight.has(id)) return S.inflight.get(id);
    const p = api('/api/estudos/' + id, { quiet: true }).then((d) => { S.cache.set(id, d); S.inflight.delete(id); return d; })
      .catch((e) => { S.inflight.delete(id); throw e; });
    S.inflight.set(id, p);
    return p;
  };
  const nextPendingId = (fromId) => {
    const start = S.order.get(fromId) ?? -1;
    for (let i = 1; i <= S.fila.length; i++) { const r = S.fila[(start + i) % S.fila.length]; if (!r.decisao) return r.id; }
    return null;
  };
  const prefetch = () => {
    const ids = [S.view[S.pos + 1], S.view[S.pos + 2], S.view[S.pos - 1], nextPendingId(curId())];
    for (const id of ids) if (id != null && !S.cache.has(id)) fetchDetail(id).catch(() => {});
  };

  // ---------- elementos fixos
  const search = h('input', { type: 'search', placeholder: 'Buscar título', 'aria-label': 'Buscar nos títulos (atalho /)', autocomplete: 'off', spellcheck: 'false' });
  const rec = h('article', { class: 'rec', 'aria-live': 'polite' });
  const status = h('div', { class: 'tri-status' });
  const progressBox = h('div');
  const countsBox = h('div');
  const reasonsBox = h('div');
  const posBox = h('div', { class: 'muted small' });
  const note = h('textarea', { id: 'nota', rows: 4, placeholder: 'Nota livre sobre este registro', 'aria-label': 'Nota do registro (atalho N)' });
  const noteState = h('div', { class: 'note-state' });
  const filterSel = h('select', { 'aria-label': 'Filtro da lista' },
    FILTERS.map(([k, l]) => h('option', { value: k }, l)),
    ecs.length ? h('optgroup', { label: 'Excluídos por motivo' }, ecs.map((e) => h('option', { value: 'ec:' + e.codigo }, `${e.codigo}`))) : null);
  filterSel.value = S.filtro;

  const bInc = btn('Incluir', { class: 'btn primary', onclick: () => decide('incluir') }, kbd('I'));
  const bExc = btn('Excluir…', { class: 'btn primary', onclick: () => openPicker() }, kbd('E'));
  const bDuv = btn('Dúvida', { class: 'btn', onclick: () => decide('duvida') }, kbd('D'));
  const bPrev = btn('', { class: 'btn ghost', onclick: () => go(-1), 'aria-label': 'Registro anterior', title: 'Registro anterior' }, kbd('←'));
  const bNext = btn('', { class: 'btn ghost', onclick: () => go(1), 'aria-label': 'Próximo registro', title: 'Próximo registro' }, kbd('→'));
  const bUndo = btn('Desfazer', { class: 'btn ghost', onclick: () => undo() }, kbd('U'));
  const bHelp = btn('', { class: 'btn ghost', onclick: () => openHelp(), 'aria-label': 'Atalhos de teclado', title: 'Atalhos de teclado' }, kbd('?'));

  root.className = 'tri';
  add(root, 
    h('div', { class: 'tri-main' },
      h('div', { class: 'tri-top' },
        h('div', null, h('h1', { style: { fontSize: '15px' } }, 'Triagem'), h('div', { class: 'crumb' }, 'Título e resumo · fase TA · protocolo v' + prot.numero)),
        h('div', { class: 'tri-search' }, search, kbd('/'))),
      rec,
      h('footer', { class: 'tri-foot' },
        h('div', { class: 'tri-actions' }, bInc, bExc, bDuv, h('span', { class: 'spacer' }), bPrev, bNext, bUndo, bHelp),
        status)),
    h('aside', { class: 'tri-side', 'aria-label': 'Progresso e nota' },
      h('div', null, h('h3', null, 'Progresso'), progressBox),
      h('div', null, h('h3', null, 'Decisões'), countsBox),
      h('div', null, h('h3', null, 'Exclusões por motivo'), reasonsBox),
      h('div', null, h('h3', null, h('label', { for: 'nota' }, 'Nota')), note, noteState),
      h('div', null, h('h3', null, 'Lista'), filterSel, h('div', { style: { marginTop: '8px' } }, posBox))));

  // ---------- renderização
  const renderSide = () => {
    const n = S.fila.length;
    let inc = 0, exc = 0, duv = 0;
    const byReason = new Map(ecs.map((e) => [e.codigo, 0]));
    for (const r of S.fila) {
      if (r.decisao === 'incluir') inc++;
      else if (r.decisao === 'excluir') { exc++; byReason.set(r.motivo, (byReason.get(r.motivo) || 0) + 1); }
      else if (r.decisao === 'duvida') duv++;
    }
    const done = inc + exc + duv;
    const p = pct(done, n);
    put(progressBox, 
      h('div', { class: 'big-progress' }, h('span', { class: 'v num' }, fmtN(done)), h('span', { class: 't num' }, '/ ' + fmtN(n)), h('span', { class: 'p num' }, String(p).replace('.', ',') + '%')),
      h('div', { class: 'progress', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': n, 'aria-valuenow': done, 'aria-label': 'Registros triados' }, h('i', { style: { width: p + '%' } })));
    const kv = (k, v) => [h('span', { class: 'k' }, k), h('span', { class: 'v' + (v ? '' : ' zero') }, fmtN(v))];
    put(countsBox, h('div', { class: 'kv' }, kv('Incluídos', inc), kv('Excluídos', exc), kv('Dúvidas', duv), kv('Pendentes', n - done)));
    put(reasonsBox, ecs.length
      ? h('div', { class: 'kv' }, [...byReason].flatMap(([code, v]) => [h('span', { class: 'k', title: (ecByCode.get(code) || {}).texto || '' }, h('span', { class: 'code' }, code), h('span', { class: 'muted small' }, truncate((ecByCode.get(code) || {}).texto || 'motivo fora do protocolo vigente', 26))), h('span', { class: 'v' + (v ? '' : ' zero') }, fmtN(v))]))
      : h('p', { class: 'muted small' }, 'Sem critérios de exclusão no protocolo.'));
    const label = filterSel.selectedOptions[0] ? filterSel.selectedOptions[0].textContent : '';
    posBox.textContent = S.view.length ? `${fmtN(S.pos + 1)} de ${fmtN(S.view.length)} · ${label.toLowerCase()}${curId() != null ? ' · #' + curId() : ''}` : `Nenhum registro em “${label.toLowerCase()}”.`;
  };

  const decisionPill = (d) => {
    if (!d || !d.decisao) return h('span', { class: 'decision-pill' }, 'Sem decisão');
    return h('span', { class: 'decision-pill is-' + d.decisao }, DEC_LABEL[d.decisao] || d.decisao, d.motivo ? h('span', { class: 'code' }, d.motivo) : null);
  };

  const renderRecord = () => {
    const id = curId();
    if (id == null) {
      const anyPending = S.fila.some((r) => !r.decisao);
      rec.className = 'rec';
      put(rec, empty(
        anyPending ? 'Nenhum registro neste filtro.' : 'Triagem concluída.',
        anyPending ? 'Troque o filtro na barra lateral para ver outros registros.' : `Todos os ${fmtN(S.fila.length)} registros têm decisão. Confira o diagrama PRISMA.`,
        anyPending ? btn('Mostrar pendentes', { class: 'btn primary', onclick: () => setFilter('pendentes') }) : h('a', { class: 'btn primary', href: '#/prisma' }, 'Ver PRISMA'),
        btn('Mostrar todos', { onclick: () => setFilter('todos') })));
      note.value = ''; note.disabled = true; noteState.textContent = '';
      renderSide();
      return;
    }
    history.replaceState(null, '', '#/triagem?id=' + id);
    const r = S.row.get(id);
    const d = S.cache.get(id);
    note.disabled = false;
    if (!d) {
      rec.className = 'rec loading-rec';
      put(rec, 
        h('div', { class: 'rec-flags' }, decisionPill(r)),
        h('h2', { class: 'rec-title' }, r.titulo),
        h('div', { class: 'rec-meta' }, r.ano || ''),
        h('div', { class: 'rec-abs' }, 'Carregando resumo…'));
      note.value = ''; noteState.textContent = '';
      fetchDetail(id).then(() => { if (curId() === id && ctx.alive()) renderRecord(); }).catch((e) => { if (curId() === id) add(rec, errBox(e)); });
      renderSide();
      return;
    }
    const ta = (d.decisoes && d.decisoes.TA) || (r.decisao ? { decisao: r.decisao, motivo: r.motivo } : null);
    const meta = [d.autores || h('span', { class: 'muted' }, 'autores não informados'), d.ano, d.venue].filter((x) => x != null && x !== '');
    const kw = Array.isArray(d.palavras_chave) ? d.palavras_chave.join('; ') : d.palavras_chave;
    const doi = d.doi ? String(d.doi).replace(/^https?:\/\/(dx\.)?doi\.org\//i, '') : '';
    rec.className = 'rec';
    put(rec, 
      h('div', { class: 'rec-flags' },
        decisionPill(ta),
        ta && ta.decisao === 'excluir' && ta.motivo && ecByCode.get(ta.motivo) ? h('span', { class: 'muted small' }, truncate(ecByCode.get(ta.motivo).texto, 70)) : null,
        d.is_controle ? h('span', { class: 'tag solid', title: 'Artigo de controle da validação da string' }, 'controle') : null,
        d.tipo ? tag(d.tipo) : null,
        (d.fontes || []).length ? h('span', { class: 'muted small' }, d.fontes.join(' · ')) : null),
      h('h2', { class: 'rec-title' }, d.titulo),
      h('div', { class: 'rec-meta' }, meta.flatMap((m, i) => (i ? [h('span', { class: 'sep', 'aria-hidden': 'true' }, '·'), m] : [m]))),
      doi ? h('div', null, h('a', { class: 'rec-doi', href: 'https://doi.org/' + doi, target: '_blank', rel: 'noopener noreferrer' }, 'doi:' + doi)) : null,
      kw ? h('div', { class: 'rec-kw' }, h('b', null, 'Palavras-chave'), h('span', { html: hl(kw) })) : null,
      d.resumo ? h('div', { class: 'rec-abs', html: hl(d.resumo) }) : h('div', { class: 'rec-abs none' }, 'Registro sem resumo. Decida pelo título ou marque dúvida.'),
    );
    if (document.activeElement !== note) { note.value = d.nota || ''; noteState.textContent = ''; }
    renderSide();
    prefetch();
  };

  const truncate = (s, n) => (s && s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s || '');

  // ---------- navegação
  const showPos = (i) => { S.pos = Math.max(0, Math.min(i, S.view.length - 1)); renderRecord(); window.scrollTo({ top: 0 }); };
  const go = (delta) => {
    if (!S.view.length) return;
    const i = S.pos + delta;
    if (i < 0) { setStatus('Início da lista.'); return; }
    if (i >= S.view.length) { setStatus('Fim da lista.'); return; }
    showPos(i);
  };
  const goToId = (id) => { showPos(ensureInView(id)); };
  const setFilter = (key) => {
    S.filtro = key; filterSel.value = key; store.set('triagem.filtro', key);
    const keep = curId();
    computeView();
    const i = keep != null ? S.view.indexOf(keep) : -1;
    if (i >= 0) S.pos = i;
    else {
      const ord = keep != null ? S.order.get(keep) : -1;
      const j = S.view.findIndex((x) => S.order.get(x) > ord);
      S.pos = j >= 0 ? j : 0;
    }
    renderRecord();
  };
  filterSel.addEventListener('change', () => { setFilter(filterSel.value); filterSel.blur(); });

  const advance = (fromId) => {
    // próximo pendente dentro da lista atual (a partir da posição), senão em toda a fila
    for (let i = S.pos + 1; i < S.view.length; i++) if (!S.row.get(S.view[i]).decisao) return showPos(i);
    for (let i = 0; i < S.pos; i++) if (!S.row.get(S.view[i]).decisao) return showPos(i);
    const nid = nextPendingId(fromId);
    if (nid == null) { renderRecord(); setStatus('Todos os registros têm decisão.'); return; }
    if (S.filtro !== 'pendentes' && S.filtro !== 'todos') { S.filtro = 'pendentes'; filterSel.value = 'pendentes'; store.set('triagem.filtro', 'pendentes'); computeView(); }
    goToId(nid);
  };

  let statusTimer = 0;
  const setStatus = (msg, keep = false) => {
    clearTimeout(statusTimer);
    put(status, ...(Array.isArray(msg) ? msg : [msg]));
    if (!keep) statusTimer = setTimeout(() => { if (S.last) showLast(); else status.textContent = ''; }, 2600);
  };
  const showLast = () => {
    const l = S.last;
    if (!l) { status.textContent = ''; return; }
    put(status, 'Última decisão: ', h('span', { class: 'mono' }, '#' + l.id), ' ', DEC_LABEL[l.decisao].toLowerCase(), l.motivo ? ` (${l.motivo})` : '', ' — ', kbd('U'), ' desfaz');
  };

  // ---------- decisões
  const decide = async (decisao, motivo = null) => {
    const id = curId();
    if (id == null || S.busy) return;
    if (decisao === 'excluir' && !(motivo && ecByCode.has(motivo))) { openPicker(); return; }
    S.busy = true;
    try {
      await saveNote();
      const r = await api('/api/decisoes', { method: 'POST', body: { study_id: id, fase: 'TA', decisao, motivo: decisao === 'excluir' ? motivo : null } });
      const row = S.row.get(id);
      row.decisao = r.decisao || decisao; row.motivo = r.motivo ?? (decisao === 'excluir' ? motivo : null);
      const d = S.cache.get(id);
      if (d) { d.decisoes = d.decisoes || {}; d.decisoes.TA = { decisao: row.decisao, motivo: row.motivo, revisor: revisor(), decidido_em: new Date().toISOString() }; }
      S.last = { id, decisao: row.decisao, motivo: row.motivo };
      showLast();
      advance(id);
      refreshCountsSoon();
    } catch { /* toast já exibido (inclusive 422) */ } finally { S.busy = false; }
  };

  const undo = async () => {
    if (S.busy) return;
    S.busy = true;
    try {
      await saveNote();
      const r = await api('/api/decisoes/desfazer', { method: 'POST', body: { fase: 'TA' }, quiet: true });
      const row = S.row.get(r.study_id);
      const vig = r.decisao_vigente;
      if (row) { row.decisao = vig ? vig.decisao : null; row.motivo = vig ? vig.motivo : null; }
      S.cache.delete(r.study_id);
      S.last = null;
      if (row) goToId(r.study_id);
      fetchDetail(r.study_id).then(() => { if (curId() === r.study_id) renderRecord(); }).catch(() => {});
      setStatus(['Desfeito: ', h('span', { class: 'mono' }, '#' + r.study_id), vig ? ` volta a ${DEC_LABEL[vig.decisao].toLowerCase()}${vig.motivo ? ' (' + vig.motivo + ')' : ''}.` : ' volta a pendente.']);
      refreshCountsSoon();
    } catch (e) {
      if (e.status === 404) setStatus('Nada a desfazer.');
      else toast(e.message, 'erro');
    } finally { S.busy = false; }
  };

  // ---------- nota
  let noteSaving = null;
  const saveNote = async () => {
    const id = curId();
    const d = id != null ? S.cache.get(id) : null;
    if (!d) return;
    const v = note.value;
    if ((d.nota || '') === v) return;
    noteState.textContent = 'Salvando…';
    try {
      noteSaving = api(`/api/estudos/${id}/nota`, { method: 'PUT', body: { nota: v } });
      await noteSaving;
      d.nota = v;
      if (curId() === id) noteState.textContent = 'Nota salva.';
    } catch { noteState.textContent = 'Nota não salva.'; }
  };
  note.addEventListener('blur', saveNote);
  note.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); note.blur(); } });

  // ---------- busca
  const runSearch = () => {
    const q = fold(search.value.trim());
    if (!q) { search.blur(); return; }
    const start = S.order.get(curId()) ?? -1;
    let hit = null;
    for (let i = 1; i <= S.fila.length; i++) { const r = S.fila[(start + i) % S.fila.length]; if (fold(r.titulo).includes(q)) { hit = r; break; } }
    if (!hit) { setStatus(`Nenhum título contém “${search.value.trim()}”.`); return; }
    search.blur();
    goToId(hit.id);
    setStatus(['Encontrado ', h('span', { class: 'mono' }, '#' + hit.id), '. Enter na busca vai para a próxima ocorrência.']);
  };
  search.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); runSearch(); }
    else if (e.key === 'Escape') { e.preventDefault(); search.blur(); }
  });

  // ---------- sobreposições
  const closeOverlay = () => { if (S.overlay) { S.overlay.el.remove(); const f = S.overlay.returnFocus; S.overlay = null; if (f && f.focus) f.focus(); } };
  const openOverlay = (kind, dialog) => {
    closeOverlay();
    const el = h('div', { class: 'overlay', onclick: (e) => { if (e.target === el) closeOverlay(); } }, dialog);
    add(document.body, el);
    S.overlay = { kind, el, returnFocus: document.activeElement };
  };
  const openPicker = () => {
    if (curId() == null) return;
    if (!ecs.length) { toast('O protocolo não tem critérios de exclusão. Cadastre-os em Protocolo.', 'erro'); return; }
    const list = h('ul', { class: 'reasons' }, ecs.map((e, i) => h('li', null,
      h('button', { type: 'button', onclick: () => { closeOverlay(); decide('excluir', e.codigo); } },
        kbd(String(i + 1)), h('span', { class: 'code' }, e.codigo),
        h('span', { class: 'txt' }, e.texto, e.pendente ? tag('pendente', 'bad') : null)))));
    openOverlay('picker', h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'pk-t' },
      h('div', { class: 'dialog-head' }, h('h2', { id: 'pk-t' }, 'Motivo da exclusão'), h('span', { class: 'muted small' }, kbd('1'), '–', kbd(String(ecs.length)), ' escolhe · ', kbd('Esc'), ' cancela')),
      list));
    const first = list.querySelector('button'); if (first) first.focus();
  };
  const openHelp = () => {
    const rows = [['I', 'Incluir'], ['E', 'Excluir (abre a lista de motivos)'], ['1–9', 'Excluir direto com o motivo EC correspondente'], ['D', 'Dúvida (vai para o texto completo)'],
      ['N', 'Focar a nota · Esc sai do campo'], ['← →', 'Registro anterior / próximo'], ['U', 'Desfazer a última decisão'], ['/', 'Buscar nos títulos · Enter vai à ocorrência'], ['?', 'Mostrar/ocultar esta ajuda']];
    openOverlay('help', h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'hp-t', tabindex: '-1' },
      h('div', { class: 'dialog-head' }, h('h2', { id: 'hp-t' }, 'Atalhos de teclado'), h('span', { class: 'muted small' }, kbd('Esc'), ' fecha')),
      h('div', { class: 'shortcuts' }, rows.flatMap(([k, t]) => [h('span', null, k.split(' ').map((x, i) => [i ? ' ' : '', kbd(x)])), h('span', null, t)])),
      h('p', { class: 'muted small', style: { marginTop: '16px' } }, 'Os atalhos não funcionam enquanto você digita num campo. Após cada decisão, o próximo registro pendente é aberto.')));
    S.overlay.el.querySelector('.dialog').focus();
  };

  // ---------- teclado
  ctx.onKey((e) => {
    const k = e.key;
    if (S.overlay) {
      if (k === 'Escape' || (S.overlay.kind === 'help' && k === '?')) { e.preventDefault(); closeOverlay(); return; }
      if (S.overlay.kind === 'picker') {
        if (/^[1-9]$/.test(k)) { e.preventDefault(); const ec = ecs[Number(k) - 1]; if (ec) { closeOverlay(); decide('excluir', ec.codigo); } return; }
        if (k === 'ArrowDown' || k === 'ArrowUp') {
          e.preventDefault();
          const bs = [...S.overlay.el.querySelectorAll('.reasons button')];
          const i = bs.indexOf(document.activeElement);
          bs[(i + (k === 'ArrowDown' ? 1 : -1) + bs.length) % bs.length].focus();
        }
        if (k === 'Tab') { // mantém o foco dentro do diálogo
          const bs = [...S.overlay.el.querySelectorAll('.reasons button')];
          const i = bs.indexOf(document.activeElement);
          if (e.shiftKey ? i <= 0 : i === bs.length - 1) { e.preventDefault(); bs[e.shiftKey ? bs.length - 1 : 0].focus(); }
        }
      }
      return;
    }
    if (isTyping(e.target)) return;
    const K = k.length === 1 ? k.toUpperCase() : k;
    const map = {
      I: () => decide('incluir'), E: () => openPicker(), D: () => decide('duvida'), U: () => undo(),
      N: () => { if (!note.disabled) note.focus(); }, ArrowLeft: () => go(-1), ArrowRight: () => go(1),
      '/': () => { search.focus(); search.select(); }, '?': () => openHelp(),
    };
    if (map[K]) { e.preventDefault(); map[K](); return; }
    if (/^[1-9]$/.test(k)) { e.preventDefault(); const ec = ecs[Number(k) - 1]; if (ec) decide('excluir', ec.codigo); else setStatus(`Não há motivo ${k} no protocolo.`); }
  });
  ctx.onLeave(() => { closeOverlay(); saveNote(); });

  // ---------- início
  computeView();
  const want = Number(params.get('id'));
  if (want && S.row.has(want)) S.pos = ensureInView(want);
  else if (!S.view.length && S.filtro === 'pendentes') { S.filtro = 'todos'; filterSel.value = 'todos'; computeView(); S.pos = 0; }
  else S.pos = 0;
  const first = curId();
  if (first != null) { try { await fetchDetail(first); } catch { /* exibido no registro */ } }
  renderRecord();
};

/* =========================================================================
 * 6. PRISMA
 * ========================================================================= */

/** Converte texto SVG em nó seguro (sem <script> e sem atributos on*). */
function safeSvg(text) {
  const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
  const svg = doc.documentElement;
  if (!svg || svg.nodeName.toLowerCase() !== 'svg' || doc.querySelector('parsererror')) throw new Error('O SVG do PRISMA não pôde ser lido.');
  svg.querySelectorAll('script, foreignObject').forEach((n) => n.remove());
  for (const el of [svg, ...svg.querySelectorAll('*')]) {
    for (const a of [...el.attributes]) {
      if (/^on/i.test(a.name) || (/href$/i.test(a.name) && /^\s*javascript:/i.test(a.value))) el.removeAttribute(a.name);
    }
  }
  return document.importNode(svg, true);
}

function svgSize(svg) {
  const vb = (svg.getAttribute('viewBox') || '').split(/[\s,]+/).map(Number);
  let w = parseFloat(svg.getAttribute('width')), hgt = parseFloat(svg.getAttribute('height'));
  if (!(w > 0) && vb.length === 4) w = vb[2];
  if (!(hgt > 0) && vb.length === 4) hgt = vb[3];
  return { w: w || 1000, h: hgt || 800 };
}

async function svgToPng(svgText, scale = 2) {
  const svg = new DOMParser().parseFromString(svgText, 'image/svg+xml').documentElement;
  const { w, h: ht } = svgSize(svg);
  svg.setAttribute('width', w); svg.setAttribute('height', ht);
  if (!svg.getAttribute('xmlns')) svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  const blob = new Blob([new XMLSerializer().serializeToString(svg)], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  try {
    const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error('Falha ao rasterizar o SVG.')); i.src = url; });
    const c = document.createElement('canvas');
    c.width = Math.round(w * scale); c.height = Math.round(ht * scale);
    const g = c.getContext('2d');
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, c.width, c.height);
    g.setTransform(scale, 0, 0, scale, 0, 0);
    g.drawImage(img, 0, 0, w, ht);
    return await new Promise((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error('Falha ao gerar PNG.'))), 'image/png'));
  } finally { URL.revokeObjectURL(url); }
}

routes['prisma'] = async function pagePrisma(ctx) {
  const { root } = ctx;
  const [pr, svgText] = await Promise.all([api('/api/prisma'), api('/api/prisma.svg', { text: true }).catch((e) => e)]);
  const stamp = today();
  const frame = h('div', { class: 'svg-frame', role: 'img', 'aria-label': 'Diagrama de fluxo PRISMA 2020' });
  if (svgText instanceof Error) put(frame, errBox(svgText));
  else { try { put(frame, safeSvg(svgText)); } catch (e) { put(frame, errBox(e)); } }
  const hasSvg = !(svgText instanceof Error);

  const inv = pr.invariantes || [];
  const nok = inv.filter((i) => !i.ok).length;
  const t = pr.triagem || {}, id = pr.identificacao || {}, inc = pr.incluidos || {};

  add(root, 
    pageShell('Diagrama PRISMA 2020', 'Cada caixa é calculada de forma independente a partir dos dados; as invariantes conferem a soma.',
      btn('Baixar SVG', { disabled: !hasSvg, onclick: () => downloadBlob(new Blob([svgText], { type: 'image/svg+xml' }), `prisma-${stamp}.svg`) }),
      btn('Baixar PNG', { disabled: !hasSvg, onclick: async (e) => { e.target.disabled = true; try { downloadBlob(await svgToPng(svgText, 2), `prisma-${stamp}.png`); } catch (err) { toast(err.message, 'erro'); } finally { e.target.disabled = false; } } }),
      h('a', { class: 'btn', href: '/api/export/prisma.csv', download: `prisma-${stamp}.csv` }, 'Baixar CSV')),
    h('div', { class: 'state-line' },
      h('span', { class: 'dot' + (pr.final_ok ? '' : ' off'), 'aria-hidden': 'true' }),
      pr.final_ok
        ? h('span', null, h('strong', null, 'Pronto para versão final.'), h('span', { class: 'muted' }, ' Todas as invariantes conferem e não há registros sem decisão.'))
        : h('span', null, h('strong', null, 'Ainda não é final.'), h('span', { class: 'muted' }, ' O diagrama reflete o estado atual; veja os avisos abaixo.'))),
    frame,
    h('div', { class: 'two-col' },
      h('section', { class: 'section' },
        h('div', { class: 'section-head' }, h('h2', null, 'Invariantes'), h('span', { class: nok ? 'bad small' : 'muted small' }, inv.length ? (nok ? `${nok} falha(s)` : 'todas conferem') : '')),
        inv.length ? invariantsList(inv) : h('p', { class: 'muted' }, 'Nenhuma invariante calculada.')),
      h('section', { class: 'section' },
        h('h2', null, 'Avisos'),
        (pr.avisos || []).length ? h('ul', { class: 'plain' }, pr.avisos.map((a) => h('li', null, a))) : h('p', { class: 'muted' }, 'Nenhum aviso.'),
        h('h2', { style: { marginTop: '12px' } }, 'Resumo'),
        h('div', { class: 'kv' },
          ...Object.entries(id.por_base || {}).flatMap(([b, n]) => [h('span', { class: 'k' }, `Identificados · ${b}`), h('span', { class: 'v' }, fmtN(n))]),
          h('span', { class: 'k' }, 'Duplicatas removidas'), h('span', { class: 'v' }, fmtN(id.duplicatas)),
          h('span', { class: 'k' }, 'Triados'), h('span', { class: 'v' }, fmtN(t.triados)),
          h('span', { class: 'k' }, 'Excluídos na triagem'), h('span', { class: 'v' }, fmtN(t.excluidos)),
          h('span', { class: 'k' }, 'Pendentes na triagem'), h('span', { class: 'v' }, fmtN(t.pendentes)),
          h('span', { class: 'k' }, 'Incluídos (total)'), h('span', { class: 'v' }, fmtN(inc.total))))),
  );
};

/* =========================================================================
 * 7. Controles
 * ========================================================================= */

routes['controles'] = async function pageControles(ctx) {
  const { root } = ctx;
  const r = await api('/api/controles');
  const ctrl = r.controles || [];
  const found = ctrl.filter((c) => c.encontrado).length;
  const rec = Object.entries(r.recall_por_base || {});
  add(root, 
    pageShell('Artigos de controle', 'Validação da string: quantos controles cada base recuperou.',
      ctrl.length ? h('span', { class: 'tag mono' }, `${found}/${ctrl.length} encontrados`) : null),
    ctrl.length
      ? table(['Código', 'Referência', { t: 'Encontrado', cls: 'c' }, 'Bases'], ctrl.map((c) => h('tr', null,
        h('td', { class: 'code' }, c.codigo),
        h('td', null, h('div', null, c.referencia), c.titulo ? h('div', { class: 'muted small' }, c.titulo) : null,
          c.study_id ? h('a', { class: 'small', href: '#/triagem?id=' + c.study_id }, `abrir #${c.study_id} na triagem`) : null),
        h('td', { class: 'c' }, c.encontrado ? h('span', { class: 'ok-mark', 'aria-label': 'encontrado' }, '✓') : h('span', { class: 'muted', 'aria-label': 'não encontrado' }, '—')),
        h('td', null, (c.bases || []).length ? c.bases.join(', ') : h('span', { class: 'muted' }, '—')))))
      : empty('Nenhum artigo de controle cadastrado.', 'Cadastre os controles no Protocolo (seção "Artigos de controle").', h('a', { class: 'btn', href: '#/protocolo?editar=1' }, 'Editar protocolo')),
    h('section', { class: 'section' },
      h('h2', null, 'Recall por base'),
      rec.length
        ? h('div', { class: 'recall' }, rec.map(([b, v]) => {
          const p = pct(v.recuperados, v.total);
          return h('div', { class: 'recall-row' }, h('span', null, b),
            h('div', { class: 'progress', role: 'progressbar', 'aria-label': `Recall ${b}`, 'aria-valuemin': 0, 'aria-valuemax': v.total, 'aria-valuenow': v.recuperados }, h('i', { style: { width: p + '%' } })),
            h('span', { class: 'num', style: { textAlign: 'right' } }, `${v.recuperados}/${v.total}`));
        }))
        : h('p', { class: 'muted' }, 'Sem dados de recall. Importe o arquivo de ao menos uma base em Buscas.')),
  );
};

/* =========================================================================
 * 8. Auditoria
 * ========================================================================= */

routes['auditoria'] = async function pageAuditoria(ctx) {
  const { root } = ctx;
  const log = await api('/api/auditoria?limite=200');
  const filtro = h('input', { type: 'search', placeholder: 'Filtrar por entidade, ação ou usuário', 'aria-label': 'Filtrar log', style: { width: '300px' } });
  const tbody = h('tbody');
  const pretty = (v) => (v == null ? '—' : typeof v === 'string' ? v : JSON.stringify(v, null, 2));
  const render = () => {
    const q = fold(filtro.value.trim());
    const rows = [];
    for (const e of log) {
      if (q && !fold(`${e.entidade} ${e.acao} ${e.usuario} ${e.entidade_id}`).includes(q)) continue;
      const exp = h('tr', { class: 'expand', hidden: true }, h('td', { colspan: 5 },
        h('div', { class: 'json-pair' },
          h('div', null, h('p', { class: 'label', style: { marginBottom: '4px' } }, 'Antes'), h('pre', null, pretty(e.antes))),
          h('div', null, h('p', { class: 'label', style: { marginBottom: '4px' } }, 'Depois'), h('pre', null, pretty(e.depois))))));
      const toggle = h('button', { type: 'button', class: 'btn ghost sm', 'aria-expanded': 'false' }, 'ver');
      toggle.addEventListener('click', () => { exp.hidden = !exp.hidden; toggle.setAttribute('aria-expanded', String(!exp.hidden)); toggle.textContent = exp.hidden ? 'ver' : 'ocultar'; });
      rows.push(h('tr', null,
        h('td', { class: 'nowrap num' }, fmtDate(e.momento)),
        h('td', null, e.usuario || '—'),
        h('td', null, h('span', { class: 'mono small' }, e.entidade), e.entidade_id != null ? h('span', { class: 'muted small' }, ' #' + e.entidade_id) : null),
        h('td', { class: 'mono small' }, e.acao),
        h('td', { class: 'n' }, toggle)), exp);
    }
    put(tbody, ...(rows.length ? rows : [h('tr', null, h('td', { colspan: 5, class: 'muted' }, q ? 'Nenhuma entrada corresponde ao filtro.' : 'Nenhuma entrada no log.'))]));
  };
  filtro.addEventListener('input', render);
  render();
  const dl = (href, label) => h('a', { class: 'btn', href, download: '' }, label);
  add(root, 
    pageShell('Auditoria', 'Toda escrita relevante gera uma entrada com o estado antes e depois. Nada é apagado.'),
    h('section', { class: 'section' },
      h('h2', null, 'Exportar'),
      h('div', { class: 'row' }, dl('/api/export/log.csv', 'Log (CSV)'), dl('/api/export/log.json', 'Log (JSON)'), dl('/api/export/decisoes.csv', 'Decisões (CSV)'),
        h('a', { class: 'btn primary', href: '/api/export/backup.zip', download: '' }, 'Backup completo (.zip)')),
      h('p', { class: 'muted small' }, 'O backup inclui o banco SQLite e os arquivos importados; restaure com ', h('code', null, 'rsl restaurar backup.zip --dir ./data'), '.')),
    h('section', { class: 'section' },
      h('div', { class: 'section-head' }, h('h2', null, `Últimas ${fmtN(log.length)} entradas`), filtro),
      log.length
        ? h('div', { class: 'table-wrap' }, h('table', null,
          h('thead', null, h('tr', null, ['Momento', 'Usuário', 'Entidade', 'Ação', ''].map((c) => h('th', { scope: 'col' }, c)))), tbody))
        : empty('Nenhuma entrada no log ainda.', 'As ações de importação, deduplicação, triagem e protocolo aparecerão aqui.')),
  );
};

/* =========================================================================
 * Início
 * ========================================================================= */

setupShell();
window.addEventListener('hashchange', route);
route();
