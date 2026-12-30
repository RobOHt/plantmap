/* The dashboard. It only reads the exported cases, so it needs no server. */
{
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
// Text from a case file. [words](https://...) becomes a link, everything else stays plain text.
const rich = s => esc(s).replace(/\[([^\]]+)\]\((https:\/\/[^\s)]+)\)/g, '<a href="$2">$1</a>');
const root = document.documentElement;
const INDEX = window.PLANTMAP_INDEX || [];
const cases = window.PLANTMAP || {};
const load = async id => cases[id] ??= await (await fetch(`data/${id}.json`)).json();
const S = { id: '', d: null, view: 0, t: 0, pick: null, tab: '', file: '', aim: 0, timer: 0 };

// Only on claude.ai: solving a case live. Everywhere else this is null and nothing changes.
const live = window.PLANTMAP_LIVE ? window.PLANTMAP_LIVE({ S, esc, INDEX, cases, load, clock: (t, u) => clock(t, u), ticks: (...a) => ticks(...a), open: id => open(id), drawCases: () => drawCases(), drawSide: () => drawSide(), point: (...a) => point(...a), verdict: a => verdict(a), truth: a => truth(a) }) : null;
const thing = id => S.d.things.find(t => t.id === id);
const model = m => ({ 'claude-opus-5-6': 'Claude Opus 5.6', 'claude-sonnet-5-6': 'Claude Sonnet 5.6', 'claude-haiku-5-5': 'Claude Haiku 5.5' })[m] || m;
const dark = () => root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme:dark)').matches;

/* ---- time and numbers. Dates are the plant's own clock, kept as UTC so nothing shifts. ---- */
const D = t => new Date(t * 1000), two = n => String(n).padStart(2, '0');
const MON = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
const clock = (t, unit = S.v.unit) => { if (unit === 's') return t.toFixed(1) + ' s'; const d = D(t); return `${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}, ${two(d.getUTCHours())}:${two(d.getUTCMinutes())}` };
const fmt = v => { if (v == null) return ''; const a = Math.abs(v), n = a >= 100 ? 0 : a >= 10 ? 1 : 2, r = +v.toFixed(n); return a >= 1000 ? Math.round(v).toLocaleString('en-US') : (Object.is(r, -0) ? 0 : r).toFixed(n) };
function ticks(a, b, want, unit = S.v.unit) {
  const span = b - a, day = 86400, out = [];
  if (unit === 's') { const s = [1, 2, 5, 10, 20, 30, 50, 100, 200, 300, 600].find(s => span / s <= want) || 1200; for (let t = Math.ceil(a / s) * s; t <= b; t += s) out.push([t, t + ' s']); return out }
  const s = [600, 1800, 3600, 7200, 10800, 21600, 43200, day, 2 * day, 3 * day, 7 * day, 14 * day].find(s => span / s <= want);
  if (!s) { const d = D(a), every = span / day / 30 > want * 2 ? 3 : span / day / 30 > want ? 2 : 1; for (let y = d.getUTCFullYear(), m = d.getUTCMonth() + 1; ; m++) { const t = Date.UTC(y, m, 1) / 1000; if (t > b) return out; const x = D(t); if (x.getUTCMonth() % every === 0) out.push([t, MON[x.getUTCMonth()] + (x.getUTCMonth() === 0 || !out.length ? ' ' + x.getUTCFullYear() : '')]) } }
  for (let t = Math.ceil(a / s) * s; t <= b; t += s) { const x = D(t); out.push([t, x.getUTCHours() || x.getUTCMinutes() ? `${two(x.getUTCHours())}:${two(x.getUTCMinutes())}` : `${x.getUTCDate()} ${MON[x.getUTCMonth()]}`]) }
  return out;
}

/* ---- the value of a signal at the time of the pen ---- */
function at(lane, t) {
  if (lane.kind === 'step') { let v = null; for (const [s, x] of lane.points) { if (s > t) break; v = x } return v ?? lane.points[0]?.[1] ?? null }
  if (lane.on) return lane.on.some(([a, b]) => t >= a && t < b) ? 1 : 0;
  const i = Math.min(Math.max(Math.floor((t - S.v.from) / S.v.step), 0), (lane.share || lane.mean).length - 1);
  return (lane.share || lane.mean)[i];
}
const laneOf = tag => S.v.lanes.find(l => l.tag === tag);
function reading(t) {
  const lane = t.tag && laneOf(t.tag), v = lane ? at(lane, S.t) : null;
  if (v == null) return { text: 'no reading', none: true };
  if (lane.kind !== 'switch') return { text: fmt(v), v };
  const words = t.words || (t.kind === 'alarm' ? ['QUIET', 'ALARM'] : ['OFF', 'ON']), act = t.active ?? 1, share = act ? v : 1 - v;
  return { v: v >= .5 ? 1 : 0, text: share > .02 && share < .98 ? `${Math.round(share * 100)}% ${words[act]}` : words[v >= .5 ? 1 : 0] };
}

/* ---- cases ---- */
const STATE = { solved: ['ok', 'Solved'], solving: ['wait', 'Solving now'], open: ['', 'Not solved yet'] };
function drawCases() {
  $('cases').innerHTML = INDEX.map(c => { const [lamp, words] = STATE[live ? live.state(c.id) : c.state]; return `<button data-case="${c.id}"${c.id === S.id ? ' aria-current="page"' : ''}><i class="lamp ${lamp}"></i><b>${esc(c.name)}</b><span>${words}</span></button>` }).join('');
}
async function open(id) {
  if (!INDEX.some(c => c.id === id)) id = INDEX[0].id;
  stop(); S.id = id; drawCases(); $('work').setAttribute('aria-busy', 'true');
  let d = await load(id); if (S.id !== id) return;
  if (live) { await live.ready; if (S.id !== id) return; d = live.dress(id, d) }
  S.d = d; S.pick = null; S.tab = d.insight ? 'insight' : live ? 'solve' : 'links'; S.file = (d.files.find(f => f.cited.length) || d.files[0]).name; S.aim = 0;
  const here = $('cases').querySelector('[aria-current]'), bar = $('cases'); if (here && bar.scrollWidth > bar.clientWidth) bar.scrollLeft = here.offsetLeft - bar.offsetLeft - 40;
  drawJob(); drawFiles(); view(0); drawSide(); $('sheet').scrollTop = 0; $('left').scrollTop = 0; $('work').setAttribute('aria-busy', 'false');
}
function drawJob() {
  const d = S.d;
  const rows = [...d.origin.rows, ['Claude’s task', d.find_out], ['Real or not', d.real], ['Changed before Claude saw it', d.changed.join(' ')], ['License', d.source.license + '.']];
  $('job').innerHTML = `<p class="where">${esc(d.machine)}, ${esc(d.place)}</p><h1>${esc(d.problem)}</h1>${d.story.map(p => `<p>${esc(p)}</p>`).join('')}<div class="from"><b>Where this problem comes from</b><p>${rich(d.origin.line)}</p>
<details><summary>More about the source</summary><dl>${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${rich(v)}</dd></div>`).join('')}</dl></details></div>`;
}

/* ---- raw files ---- */
function drawFiles() {
  $('filelist').innerHTML = S.d.files.map(f => `<li><button data-file="${esc(f.name)}" aria-pressed="${f.name === S.file}">${esc(f.name)}</button></li>`).join('');
  const f = S.d.files.find(f => f.name === S.file), hit = new Set(f.cited); let last = 0, h = '';
  for (const [n, text] of f.lines) { if (n > last + 1) h += `<div class="cut">${(n - last - 1).toLocaleString('en-US')} lines not shown here</div>`; h += `<div class="${n === S.aim ? 'aim' : hit.has(n) ? 'hit' : ''}" data-n="${n}"><i>${n}</i>${esc(text) || ' '}</div>`; last = n }
  if (last < f.count) h += `<div class="cut">${(f.count - last).toLocaleString('en-US')} more lines not shown here</div>`;
  $('raw').innerHTML = h; $('filenote').textContent = `${f.count.toLocaleString('en-US')} lines`; $('filekey').hidden = !f.cited.length;
  const row = $('raw').querySelector(S.aim ? '.aim' : '.hit'); $('raw').scrollTop = row ? row.offsetTop - (S.aim ? 60 : 24) : 0; $('raw').scrollLeft = 0;
}

/* ---- the map, drawn like a process diagram: thick pipes for flow, dashed lines for signals ---- */
const CODES = { PT: 'a pressure sensor', PDT: 'a sensor for a pressure difference', TT: 'a temperature sensor', FT: 'a flow sensor', AT: 'a sensor that analyses the water', IT: 'a current sensor', LS: 'a level switch', YS: 'an on or off feedback', PA: 'a pressure alarm', PAL: 'a low pressure alarm', PC: 'pressure control', TC: 'temperature control' };
const SIZE = { tank: [18, 18, 26, 24], pump: [22, 22, 22, 22], motor: [22, 22, 22, 22], compressor: [23, 23, 23, 23], valve: [21, 21, 22, 13], 'heat exchanger': [23, 23, 23, 23], filter: [20, 20, 20, 20], towers: [22, 22, 24, 23], source: [25, 25, 15, 15], consumer: [25, 25, 15, 15], machine: [23, 23, 23, 23], sensor: [21, 21, 21, 21], setting: [21, 21, 21, 21], controller: [21, 21, 21, 21], alarm: [24, 24, 21, 21], status: [22, 22, 15, 15], light: [20, 20, 20, 20], pipe: [28, 28, 14, 14] };
const code = t => `<text class="code" y="5.5">${esc(t.code || '')}</text>`;
const SHAPE = {
  tank: () => '<path class="sym" d="M-18-18a18 8 0 0 1 36 0V16a18 8 0 0 1-36 0z"/><path class="sym no" stroke-width="1.3" d="M-18-18h36M-18 16h36"/>',
  towers: () => '<path class="sym" d="M-22-15a9 9 0 0 1 18 0V14a9 9 0 0 1-18 0zM4-15a9 9 0 0 1 18 0V14a9 9 0 0 1-18 0z"/><path class="sym no" d="M-4 0h8"/>',
  pump: () => '<circle class="sym" r="22"/><path class="sym no" d="M-11-19 22 0-11 19"/>',
  compressor: () => '<circle class="sym" r="23"/><path class="sym no" d="M-19-13 21-8M-19 13 21 8"/>',
  motor: () => '<circle class="sym" r="22"/><text class="code" y="6">M</text>',
  valve: () => '<path class="sym" d="M-21-13 21 13V-13L-21 13z"/><path class="sym no" d="M0 0V-13"/><path class="sym" d="M-10-13h20a10 9 0 0 0-20 0z"/>',
  'heat exchanger': () => '<circle class="sym" r="23"/><path class="sym no" d="M-23 0H-13L-5-12 5 12 13 0H23"/>',
  filter: () => '<path class="sym" d="M-20-20h40v40h-40z"/><path class="sym no" stroke-dasharray="4 4" d="M0-20V20"/>',
  source: () => '<path class="sym" d="M-25-15H9L25 0 9 15H-25z"/>',
  consumer: () => '<path class="sym" d="M-25-15H25V15H-25L-12 0z"/>',
  machine: () => '<path class="sym no" d="M-23 0h7M16 0h7M0-23v7M0 16v7M-23-9V9M23-9V9M-9-23H9M-9 23H9"/><path class="sym" d="M-16-16h32v32h-32z"/><circle class="sym no" r="7"/>',
  sensor: t => '<circle class="sym" r="21"/>' + code(t),
  setting: t => '<path class="sym" d="M-21-21h42v42h-42z"/><circle class="sym no" r="21"/>' + code(t),
  alarm: t => '<path class="sym" d="M-12-21H12L24 0 12 21H-12L-24 0z"/>' + code(t),
  status: () => '<rect class="sym" x="-22" y="-15" width="44" height="30" rx="15"/><circle class="sym bulb" r="10"/>',
  light: () => '<circle class="sym bulb" r="20"/><path class="sym no" d="M-14-14 14 14M14-14-14 14"/>',
  pipe: (t, n) => `<path class="sym" d="M${-n.l} -11H${n.r}V11H${-n.l}z"/><path class="sym no" d="M${-n.l}-15V15M${n.r}-15V15"/>${t.span ? `<text y="5">${esc(t.name)}</text>` : ''}`,
};
SHAPE.controller = SHAPE.setting;
const wrap = (s, max) => { if (s.length <= max || !s.includes(' ')) return [s]; const w = s.split(' '); let best = null; for (let i = 1; i < w.length; i++) { const a = w.slice(0, i).join(' '), b = w.slice(i).join(' '), m = Math.max(a.length, b.length); if (!best || m < best[0]) best = [m, a, b] } return best.slice(1) };
const lcd = text => text.length * 7.9 + 14;

function geometry() {
  const d = S.d, g = d.grid, box = $('canvas'), used = d.links.map(k => k.route).join(' ');
  const N = {}, up = Array(g.rows).fill(0), down = Array(g.rows).fill(0);
  const first = used.includes('g0') ? 30 : 12, last = used.includes('g' + g.rows) ? 30 : 10, least = 26;
  const sizes = d.things.map(t => {
    const kind = t.symbol || t.kind, s = [...SIZE[kind]];
    if (t.rot) s.unshift(...(t.rot === 90 ? [13, 22, 21, 21] : [15, 15, 25, 25]));
    const n = N[t.id] = { t, kind, r: t.at[1], l: s[0], r_: s[1], u: s[2], b: s[3], lines: t.span ? [] : wrap(t.name, t.label ? 9 : 13) };
    n.under = t.label || t.span ? 0 : 4 + n.lines.length * 17 + (t.tag ? 25 : 0);
    up[n.r] = Math.max(up[n.r], n.u); down[n.r] = Math.max(down[n.r], n.b + n.under); return n;
  });
  const body = up.reduce((a, b) => a + b) + down.reduce((a, b) => a + b), need = body + first + last + least * (g.rows - 1), k = Math.min(1, Math.max(.8, box.clientHeight / need));
  const W = Math.max(box.clientWidth / k, g.cols * 104 + (g.left || 0)), view = box.clientHeight / k, L = 60 + (g.left || 0), pitch = (W - L - 60) / (g.cols - 1), X = c => L + pitch * c;
  for (const n of sizes) { n.x = X(n.t.at[0]); if (n.t.span) n.l = n.r_ = pitch * n.t.span / 2 }
  const gap = Math.min(Math.max((view - body - first - last) / (g.rows - 1), least), 92), H = Math.max(view, body + first + last + gap * (g.rows - 1));
  let y = (H - body - first - last - gap * (g.rows - 1)) / 2 + first; const Y = [], G = [y - first * .5];
  for (let r = 0; r < g.rows; r++) { Y[r] = y + up[r]; y = Y[r] + down[r]; G[r + 1] = y + (r < g.rows - 1 ? gap / 2 : last * .45); y += gap }
  for (const n of Object.values(N)) n.y = Y[n.r];
  return { N, X, Y, G, W, H, k };
}
function port(M, n, text) {
  const [, side, col, off] = text.match(/^([LRTB])(?:@(\d+))?([+-]\d+)?$/), o = +(off || 0), x = col ? M.X(+col) : n.x;
  return side === 'L' ? [n.x - n.l, n.y + o] : side === 'R' ? [n.x + n.r_, n.y + o] : side === 'T' ? [x + o, n.y - n.u] : [x + o, n.y + n.b + n.under];
}
function route(M, k) {
  const words = k.route.split(' '), a = words[0], z = words.at(-1), p = [port(M, M.N[k.source], a)], end = port(M, M.N[k.target], z);
  for (const w of words.slice(1, -1)) {
    const [, axis, kind, num, off] = w.match(/^([xy]):([mg]?)(\d+)([+-]\d+)?$/), [cx, cy] = p.at(-1);
    if (axis === 'x') p.push([(kind === 'm' ? (M.X(+num) + M.X(+num + 1)) / 2 : M.X(+num)) + +(off || 0), cy]); else p.push([cx, (kind === 'g' ? M.G[+num] : M.Y[+num]) + +(off || 0)]);
  }
  const [cx, cy] = p.at(-1);
  if (/[TB]/.test(z) && Math.abs(cx - end[0]) > .5) p.push([end[0], cy]); else if (/[LR]/.test(z) && Math.abs(cy - end[1]) > .5) p.push([cx, end[1]]);
  p.push(end); return p;
}
const line = (p, r) => p.map((q, i) => {
  if (!i) return `M${q[0]} ${q[1]}`; const n = p[i + 1]; if (!n) return `L${q[0]} ${q[1]}`;
  const cut = (a, b) => { const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, k = Math.min(r, len / 2) / len; return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k] }, a = cut(q, p[i - 1]), b = cut(q, n);
  return `L${a[0]} ${a[1]}Q${q[0]} ${q[1]} ${b[0]} ${b[1]}`;
}).join('');
const head = (p, d, big) => { const a = p.at(-2), b = p.at(-1), ang = Math.atan2(b[1] - a[1], b[0] - a[0]) * 180 / Math.PI; return `<path class="${big ? 'pa' : 'sa'}" transform="translate(${d[0]} ${d[1]}) rotate(${ang})" d="${big ? 'M-8-8.5 9 0-8 8.5z' : 'M1 0-9.5-5.2V5.2z'}"/>` };
function drawLink(M, k) {
  const p = route(M, k), cls = `link ${S.pick?.link === k.id ? 'pick' : ''}`, title = `<title>${esc(k.claim)}</title>`;
  if (k.verb === 'feeds') {
    const d = line(p, 9); let best = 0; for (let i = 1; i < p.length; i++) if (Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]) > Math.hypot(p[best + 1][0] - p[best][0], p[best + 1][1] - p[best][1]) + .5) best = i - 1;
    const seg = [p[best], p[best + 1]], mid = [(seg[0][0] + seg[1][0]) / 2, (seg[0][1] + seg[1][1]) / 2];
    return `<g class="${cls}" data-link="${k.id}">${title}<path class="grab" d="${d}"/><path class="p0" d="${d}"/><path class="p1" d="${d}"/>${head(seg, mid, true)}</g>`;
  }
  const d = line(p, 7);
  return `<g class="${cls}" data-link="${k.id}">${title}<path class="grab" d="${d}"/><path class="s0" d="${d}"/><path class="s1" d="${d}"/>${head(p, p.at(-1))}${k.verb === 'should match' ? head([...p].reverse(), p[0]) : ''}</g>`;
}
function drawNode(n) {
  const t = n.t, side = t.label === 'left', x0 = side ? -n.l - 12 : 0, block = n.lines.length * 17 + (t.tag ? 24 : 0), y0 = side ? -block / 2 + 13 : n.b + 17;
  const names = n.lines.map((s, i) => `<text x="${x0}" y="${y0 + i * 17}"${side ? ' style="text-anchor:end"' : ''}>${esc(s)}</text>`).join('');
  const cy = y0 + (n.lines.length - 1) * 17 + 7;
  const val = t.tag && !t.span ? `<g class="read" data-side="${side ? 1 : ''}" transform="translate(${x0} ${cy})"><rect class="lcd" height="20" rx="2"/><text class="val" y="14.5"></text></g>` : '';
  const hw = Math.max(n.l, n.r_, 44);
  return `<g class="node" data-thing="${t.id}" transform="translate(${n.x} ${n.y})"><title>${esc(t.what)}</title><rect class="ring" x="${side ? -n.l - 84 : -Math.max(hw, 30) - 4}" y="${-n.u - 6}" width="${side ? n.l + 84 + n.r_ + 6 : 2 * Math.max(hw, 30) + 8}" height="${n.u + n.b + n.under + 10}" fill="none" pointer-events="all" rx="3"/><g${t.rot ? ` transform="rotate(${t.rot})"` : ''}>${(SHAPE[n.kind] || SHAPE.machine)(t, { l: n.l, r: n.r_ })}</g>${names}${val}</g>`;
}
function drawMap() {
  const M = geometry(), svg = $('draw'), links = [...S.d.links].sort((a, b) => (a.verb === 'feeds') - (b.verb === 'feeds') || (S.pick?.link === a.id) - (S.pick?.link === b.id));
  svg.setAttribute('viewBox', `0 0 ${M.W} ${M.H}`); svg.style.height = M.H * M.k + 'px'; svg.style.width = M.W * M.k + 'px';
  svg.innerHTML = links.map(k => drawLink(M, k)).join('') + Object.values(M.N).map(drawNode).join('');
  drawReadings(); drawBlock(); drawFace();
}
function drawReadings() {
  for (const g of $('draw').querySelectorAll('.node')) {
    const t = thing(g.dataset.thing), r = reading(t), box = g.querySelector('.read');
    g.classList.toggle('hot', t.kind === 'alarm' && r.v === 1); g.classList.toggle('live', t.kind !== 'alarm' && r.v === 1 && !r.none); g.classList.toggle('none', !!r.none);
    g.classList.toggle('pick', S.pick?.thing === t.id);
    const bulb = g.querySelector('.bulb'); if (bulb && t.kind === 'status') bulb.setAttribute('cx', r.v === 1 ? 7 : -7);
    if (!box) continue; const w = lcd(r.text), side = box.dataset.side; box.querySelector('text').textContent = r.text; const b = box.querySelector('rect'); b.setAttribute('width', w); b.setAttribute('x', side ? -w : -w / 2); box.querySelector('text').setAttribute('x', side ? -w / 2 : 0);
  }
  $('when').textContent = `Readings at ${clock(S.t)}${new Set(S.d.views.map(v => v.recording)).size > 1 ? ', ' + name(S.v.recording) : ''}`;
}
function drawBlock() {
  $('block').innerHTML = `<div>This map comes with the case</div><div>${S.d.things.length} things, ${S.d.links.length} links</div><div><i class="leg pipe"></i>flow &nbsp; <i class="leg"></i>signal</div>`;
}
function drawFace() {
  const t = S.pick?.thing && !S.pick.quiet && thing(S.pick.thing), f = $('face'); f.hidden = !t; if (!t) return;
  const p = t.proof[0];
  f.innerHTML = `<button class="close" data-close aria-label="Close">×</button><h3>${esc(t.name)}</h3><p>${esc(t.what)}</p>${t.tag ? `<p class="mut">Signal <code>${esc(t.tag)}</code>${t.unit ? ', in ' + esc(t.unit) : ''}</p>` : '<p class="mut">Has no signal of its own.</p>'}${CODES[t.code] ? `<p class="mut">${esc(t.code)} is the drawing code for ${CODES[t.code]}.</p>` : ''}${p ? `<p class="mut">${p.kind === 'file' ? `From <button class="src" data-src="${esc(p.file)}" data-line="${p.line}">${esc(p.file)}, line ${p.line}</button>` : esc(p.says)}</p>` : ''}`;
}

/* ---- signals: a strip chart. The pen sets the time for every reading on the map. ---- */
const name = r => { const w = r.replaceAll('_', ' ').split(' '); return w.at(-1) === 'log' ? 'the whole log' : w.length === 2 && (w[1].length === 1 || !isNaN(w[1])) ? `${w[0]} ${w[1].toUpperCase()}` : w.join(' ') };
const cap = s => s[0].toUpperCase() + s.slice(1);
function viewLabel(v) {
  const several = S.d.views.filter(x => x.label !== 'close').length > 1;
  if (v.label !== 'close') return several && S.d.views.some(x => x.label === 'close' && x.recording === v.recording) ? v.label + ', full' : several ? v.label : 'Full log';
  if (several) return cap(name(v.recording));
  const a = D(v.from), b = D(v.to - 1); return `${a.getUTCDate()}${a.getUTCMonth() === b.getUTCMonth() ? '' : ' ' + MON[a.getUTCMonth()]}${a.getUTCDate() === b.getUTCDate() && a.getUTCMonth() === b.getUTCMonth() ? '' : ' to ' + b.getUTCDate()} ${MON[b.getUTCMonth()]}`;
}
function view(i) {
  stop(); S.view = i; const v = S.v = S.d.views[i], span = v.to - v.from;
  const alarm = S.d.things.filter(t => t.kind === 'alarm').map(t => laneOf(t.tag)).find(l => l?.on?.length);
  S.t = alarm ? Math.min(alarm.on[0][0] + span * .03, v.to) : v.marks[0] ? Math.min(v.marks[0].t + span * .08, v.to) : v.from + span * .5;
  $('views').innerHTML = S.d.views.map((v, j) => `<button data-view="${j}" aria-pressed="${j === i}">${esc(viewLabel(v))}</button>`).join('');
  drawLanes(); drawMap();
}
let P = null;
function drawLanes() {
  const svg = $('lanes'), W = $('paper').clientWidth; if (!W) return;
  const v = S.v, L = W < 560 ? 126 : 162, R = W < 560 ? 84 : 108, top = v.marks.length ? 30 : 10, x = t => L + (W - L - R) * (t - v.from) / (v.to - v.from), pick = S.pick?.link ? S.d.links.find(k => k.id === S.pick.link) : null, on = new Set(pick ? [pick.source, pick.target] : S.pick?.thing ? [S.pick.thing] : []);
  const rank = t => { const i = (v.lead || []).indexOf(t.tag); return i < 0 ? 99 : i }, rows = S.d.things.filter(t => t.tag && laneOf(t.tag)).sort((a, b) => rank(a) - rank(b)); let y = top, h = '', g = '', ax = '';
  const place = rows.map(t => { const l = laneOf(t.tag), tall = l.kind === 'switch' ? 23 : 37, r = [t, l, y, tall]; y += tall; return r }), H = y;
  for (const [t, s] of ticks(v.from, v.to, Math.max(3, Math.floor((W - L - R) / 86)))) if (x(t) > L + 12 && x(t) < W - R - 8) { g += `<path class="gr" d="M${x(t)} ${top - 4}V${H}"/>`; ax += `<text x="${x(t)}" y="16" text-anchor="middle">${s}</text>` }
  for (const [t, l, y0, tall] of place) {
    if (on.has(t.id)) h += `<rect class="sel" x="0" y="${y0}" width="${W}" height="${tall}"/>`;
    h += `<path class="gr" d="M0 ${y0 + tall}H${W}"/><text class="nm" x="14" y="${y0 + tall / 2 + 5}">${esc(t.name)}</text><text class="rd" data-read="${t.id}" x="${W - 10}" y="${y0 + tall / 2 + 4.5}"></text>`;
    if (l.kind === 'switch') {
      const base = y0 + tall - 5, full = tall - 10, act = t.active ?? 1; let d = '';
      if (l.on) for (const [a, b] of l.on) d += `M${x(Math.max(a, v.from))} ${base}V${base - full}H${Math.max(x(Math.min(b, v.to)), x(a) + 1.2)}V${base}z`;
      else for (let i = 0; i < l.share.length;) { let j = i + 1; while (j < l.share.length && l.share[j] === l.share[i]) j++; const s = l.share[i] == null ? 0 : act ? l.share[i] : 1 - l.share[i]; if (s > 0) d += `M${x(v.from + i * v.step)} ${base}V${base - Math.max(full * s, 1)}H${x(v.from + j * v.step)}V${base}z`; i = j }
      h += `<path class="sw ${t.kind === 'alarm' ? 'al' : ''}" d="${d}"/>`; continue;
    }
    const pad = 6, lo = l.min, hi = l.max, yy = a => y0 + tall - pad - (tall - 2 * pad) * (a - lo) / ((hi - lo) || 1); let d = '', pen = false;
    if (l.kind === 'step') { for (const [t, a] of l.points) { if (a == null) continue; d += pen ? `H${x(t)}V${yy(a)}` : `M${x(t)} ${yy(a)}`; pen = true } d += `H${W - R}` }
    else if (l.low && v.step > 1800) { // Zoomed out, every slice holds many readings: the average as a line, the range as a band behind it.
      const at = i => x(v.from + (i + .5) * v.step).toFixed(1); let runs = [], run = null;
      l.mean.forEach((m, i) => { if (m == null) run = null; else { if (!run) runs.push(run = []); run.push(i) } });
      d = runs.map(r => r.map((i, n) => `${n ? 'L' : 'M'}${at(i)} ${yy(l.mean[i]).toFixed(1)}`).join('')).join('');
      h += `<path class="bd" d="${runs.map(r => r.map((i, n) => `${n ? 'L' : 'M'}${at(i)} ${yy(l.high[i]).toFixed(1)}`).join('') + [...r].reverse().map(i => `L${at(i)} ${yy(l.low[i]).toFixed(1)}`).join('') + 'z').join('')}"/>`;
    } else l.mean.forEach((m, i) => { if (m == null) { pen = false; return } const a = x(v.from + (i + .5) * v.step), low = l.low?.[i] ?? m, high = l.high?.[i] ?? m; d += `${pen ? 'L' : 'M'}${a.toFixed(1)} ${yy(low).toFixed(1)}`; if (high !== low) d += `V${yy(high).toFixed(1)}`; pen = true });
    h += `<path class="tr" d="${d}"/>`;
  }
  let used = -99; for (const m of v.marks) { const a = x(m.t), right = a > L + (W - L - R) * .62, wide = m.label.length * 7; h += `<path class="mk" d="M${a} 18V${H}"/>`; const start = right ? a - wide - 6 : a + 6; if (start > used) { h += `<text class="ml" x="${right ? a - 6 : a + 6}" y="17"${right ? ' text-anchor="end"' : ''}>${esc(m.label)}</text>`; used = start + wide + 10 } }
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.style.height = H + 'px'; $('axis').setAttribute('viewBox', `0 0 ${W} 23`); $('axis').innerHTML = ax;
  svg.innerHTML = g + h + `<g id="pen"><path class="pen" d="M0 ${top - 6}V${H}"/><path class="nib" d="M-7 ${top - 12}h14v7l-7 8-7-8z"/></g>`;
  P = { x, L, R, W }; pen();
}
function pen() {
  const v = S.v, svg = $('lanes'); S.t = Math.min(v.to, Math.max(v.from, S.t));
  $('pen').setAttribute('transform', `translate(${P.x(S.t)} 0)`);
  for (const e of svg.querySelectorAll('[data-read]')) e.textContent = reading(thing(e.dataset.read)).text;
  svg.setAttribute('aria-valuetext', clock(S.t)); svg.setAttribute('aria-valuenow', Math.round(S.t)); svg.setAttribute('aria-valuemin', Math.round(v.from)); svg.setAttribute('aria-valuemax', Math.round(v.to));
}
const move = () => { pen(); drawReadings() };
function stop() { clearInterval(S.timer); S.timer = 0; $('play').textContent = 'Replay' }
function play() {
  if (S.timer) return stop(); const v = S.v; if (S.t > v.to - (v.to - v.from) * .02) S.t = v.from;
  $('play').textContent = 'Stop'; S.timer = setInterval(() => { S.t += (v.to - v.from) / 170; if (S.t >= v.to) { S.t = v.to; stop() } move() }, 80);
}

/* ---- right side: the finding, the links with their proof, and what Claude did ---- */
function drawSide() {
  const tabs = [...(S.d.insight ? [['insight', 'Insight']] : live ? [['solve', live.state(S.id) === 'solving' ? 'Solving' : 'Solve']] : []), ['links', `Links (${S.d.links.length})`], ['log', 'Run log']];
  $('tabs').innerHTML = tabs.map(([k, s]) => `<button data-tab="${k}" aria-pressed="${k === S.tab}">${s}</button>`).join('');
  const box = $('sheet'), keep = box.scrollTop; box.innerHTML = { insight: sideInsight, solve: live?.side, links: sideLinks, log: sideLog }[S.tab](); if (S.tab === 'insight') frame(); else box.scrollTop = keep;
}
const LAMP = { yes: 'ok', no: 'bad', missed: 'bad', open: '' }, SAYS = { yes: 'right', no: 'wrong', missed: 'not found', open: 'nobody knows yet' };
const off = r => r.match === 'no' || r.match === 'missed';
const verdict = a => `<button class="verdict ${a.rows.some(off) ? 'mixed' : ''}" data-truth><i class="lamp ${a.rows.some(off) ? 'wait' : 'ok'}"></i><span><b>${esc(a.title)}.</b> Checked against ${esc(a.against)}. <u>See the answers</u></span></button>`;
const truth = a => `<section class="sect" id="truth"><h3>What it really was</h3><p class="mut">Claude never saw this. It comes from ${esc(a.against)}.</p><ul class="rows">${a.rows.map(r => `<li><i class="lamp ${LAMP[r.match]}"></i><div><b>${esc(r.item)}: ${SAYS[r.match]}</b><dl><dt>Claude</dt><dd>${esc(r.claude)}</dd><dt>Really</dt><dd>${esc(r.record)}</dd></dl>${r.why ? `<p>${esc(r.why)}</p>` : ''}</div></li>`).join('')}</ul><p class="mut" style="margin-top:10px">${esc(a.note)}</p></section>`;
function sideInsight() {
  const i = S.d.insight, a = S.d.answer;
  return `${live ? live.bar() : ''}${a ? verdict(a) : ''}<iframe id="page" title="Insight published by Claude" sandbox="allow-same-origin"></iframe>
${a ? truth(a) : ''}${live ? live.truth() : ''}
${i.numbers ? `<details class="more"><summary>${i.numbers.length} numbers were checked again before this page went up</summary><div><p class="mut">Claude has to send a query with every number it writes. The server runs each one, and refuses the page if a number is off.</p><ul class="rows">${i.numbers.map(n => `<li><i class="lamp ok"></i><div><b>${esc(n.says)}</b> ${esc(n.means)}<details class="proof" style="border:0;padding:0"><summary>The data says ${esc(n.found)}</summary><pre>${esc(n.sql)}</pre></details></div></li>`).join('')}</ul></div></details>` : ''}`;
}
function frame() {
  const f = $('page'), i = S.d.insight; if (!f) return;
  const pull = document.createElement('i'); document.body.append(pull); const pick = v => { pull.style.color = `var(--${v})`; return getComputedStyle(pull).color };
  const vars = ['ink', 'dim', 'line', 'panel', 'data', 'alarm', 'warn', 'ok', 'sheet', 'steel'].map(v => `--${v}:${pick(v)}`).join(';'); pull.remove();
  f.onload = () => { try { const e = f.contentDocument, fit = () => { f.style.height = e.documentElement.getBoundingClientRect().height + 'px' }; fit(); e.fonts?.ready.then(fit); f._ro?.disconnect(); (f._ro = new ResizeObserver(fit)).observe(e.documentElement) } catch { f.style.height = guess(f, i) + 'px' } };
  f.srcdoc = `<!doctype html><html style="${vars};color-scheme:${dark() ? 'dark' : 'light'}"><meta charset="utf-8">${$('fonts') ? `<style>${$('fonts').textContent}</style>` : ''}<style>${PAGE}</style><body><h1>${esc(i.title)}</h1>${i.html}</body></html>`;
}
// Some viewers don't let the page look into the frame. Then a hidden copy, without any scripts, gives the height.
function guess(f, i) {
  const host = document.createElement('div'); host.style.cssText = `position:absolute;visibility:hidden;left:-9999px;width:${f.clientWidth}px`; document.body.append(host);
  host.attachShadow({ mode: 'open' }).innerHTML = `<style>${PAGE.replace('}body{', '}.body{')}</style><div class="body"><h1>${esc(i.title)}</h1>${i.html}</div>`;
  const h = host.offsetHeight; host.remove(); return Math.ceil(h) + 4;
}
const PAGE = `*{box-sizing:border-box;min-width:0}html{background:var(--sheet)}body{margin:0;padding:20px 18px 26px;background:var(--sheet);color:var(--ink);font:400 17px/1.4 "Plantmap DIN","DIN Alternate","Bahnschrift",Arial,sans-serif;overflow-wrap:break-word}
h1{font-weight:800;font-size:clamp(27px,7.4vw,38px);line-height:1.03;margin:0 0 14px;text-wrap:balance;letter-spacing:-.005em}h2,h3{font-weight:800;font-size:20px;line-height:1.12;margin:24px 0 8px}p{margin:0 0 10px;max-width:64ch}strong,b{font-weight:600}ul,ol{margin:0 0 10px;padding-left:21px;max-width:66ch}li{margin:5px 0}
.card{border:2px solid var(--line);background:var(--panel);padding:14px 15px 5px;margin:16px 0}.card h2,.card h3{margin:0 0 8px;display:grid;grid-template-columns:auto 1fr;gap:12px}.card h2::before,.card h3::before{content:"";width:14px;height:14px;border-radius:50%;margin:3px 0 0 3px;background:#8a9392;box-shadow:inset 0 2px 2px #ffffff73,inset 0 -2px 3px #00000059,0 0 0 2px #14181a,0 0 0 3px #8b9493}.card.bad h2::before,.card.bad h3::before{background:#e2322b}.card.good h2::before,.card.good h3::before{background:#2ea85a}.card.careful h2::before,.card.careful h3::before{background:#ffb400}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,270px),1fr));gap:0 22px}table{border-collapse:collapse;width:100%;margin:4px 0 10px}th,td{text-align:left;padding:5px 10px 5px 0;border-bottom:1px solid var(--line);vertical-align:top}th{font-weight:600;color:var(--dim)}
.chart{margin:12px 0 14px;background:var(--sheet);border:1px solid var(--line);padding:11px 12px 8px}.chart figcaption b{display:block;line-height:1.2}.chart figcaption span{display:block;color:var(--dim);font-size:15px;line-height:1.3;margin-top:2px}.lanes{position:relative}.lane{margin-bottom:7px}.name{font-size:15px;line-height:1.3;display:table;position:relative;z-index:2;background:var(--sheet);padding-right:5px}.name small{color:var(--dim);font-size:14px}
.chart svg{display:block;width:100%;overflow:visible}.plot{position:relative;border-bottom:1px solid var(--line)}.plot svg{height:78px}.plot path{fill:none;stroke:var(--data);stroke-width:2;stroke-linejoin:round;vector-effect:non-scaling-stroke}.lane.switch svg{height:13px;background:var(--panel)}.lane.switch rect{fill:var(--dim)}
.plot i{position:absolute;right:0;font-style:normal;font-size:14px;line-height:1;color:var(--dim);background:var(--sheet);padding:1px 0 1px 4px;transform:translateY(-50%)}.mark{position:absolute;bottom:0;border-left:1.5px dashed var(--ink);z-index:1}.mark em{position:absolute;top:0;left:5px;white-space:nowrap;font-style:normal;font-size:14px;font-weight:600;line-height:1.2}.mark.left em{left:auto;right:5px}.axis{position:relative;height:19px;font-size:14px;color:var(--dim)}.axis span{position:absolute;transform:translateX(-50%);white-space:nowrap}`;

const proof = p => p.kind === 'file'
  ? `<div class="proof">${esc(p.says)}<q>${esc(p.quote)}</q><button class="src" data-src="${esc(p.file)}" data-line="${p.line}">${esc(p.file)}, line ${p.line}</button></div>`
  : `<div class="proof">${esc(p.says)}<div class="tbl"><table><tr>${p.columns.map(c => `<th>${esc(c)}</th>`).join('')}</tr>${p.rows.map(r => `<tr>${r.map(c => `<td>${esc(typeof c === 'number' && !Number.isInteger(c) ? +c.toFixed(3) : c)}</td>`).join('')}</tr>`).join('')}</table></div><details><summary>Show the query</summary><pre>${esc(p.sql)}</pre></details></div>`;
function sideLinks() {
  return `<div class="pad">${S.d.insight || live ? '' : '<div class="count" style="margin-bottom:8px"><h3>Not solved yet</h3></div><p style="margin-bottom:8px">Claude hasn’t worked on this case. These are the links on its map. Click one to see the proof.</p>'}<p class="mut">The map comes with the case. At a real plant, its own people would have made it. Here Claude made it beforehand to stand in for theirs, so a few links say “not sure”.</p></div><div style="border-top:1px solid var(--line)">${S.d.links.map(k => {
    const up = S.pick?.link === k.id;
    return `<div class="card ${up ? 'open' : ''}" id="card-${k.id}"><button data-link="${k.id}" aria-expanded="${up}"><span>${esc(thing(k.source).name)} → ${esc(thing(k.target).name)}</span></button>${up ? `<div class="in"><p>${esc(k.claim)}</p>${k.proof.map(proof).join('')}</div>` : ''}</div>` }).join('')}</div>`;
}
const refused = n => { const all = n.replace('Not published. ', '').split(/; (?=')/); return cap(all[0].replace(/^'(.+?)' \((.+?)\): the data says (.+?)\.?$/, 'Claude wrote “$1” ($2), but the data says $3.')) + (all.length > 1 ? ' And more like this.' : '') };
function sideLog() {
  const steps = r => `<p class="mut">${model(r.model)}, ${r.calls} steps in ${r.seconds < 90 ? r.seconds + ' seconds' : (r.seconds / 60).toFixed(1) + ' minutes'}</p><ul class="steps" style="margin-top:12px">${r.steps.map(s => `<li><span class="${s.ok ? '' : 'fail'}">${esc(s.ok ? s.note : s.tool === 'publish_insight' ? 'The server refused the page. ' + refused(s.note) : s.note)}</span><span>${esc(s.tool)}</span></li>`).join('')}</ul>`;
  const solve = S.d.runs.find(r => r.phase === 'investigate'), setup = S.d.runs.find(r => r.phase === 'map');
  return (S.d.live ? live.log() : solve ? `<section class="sect" style="border-top:0"><h3>How Claude solved it</h3><p class="mut">A recorded run of Claude Code. It could only reach the plant through these tools.</p>${steps(solve)}</section>` : `<div class="pad"><p>${live ? 'This case isn’t solved.' : 'Claude hasn’t worked on this case yet.'}</p></div>`)
    + (setup ? `<details class="more"><summary>Before the case: how the stand-in map was made</summary><div>${steps(setup)}</div></details>` : '');
}

/* ---- everything that reacts ---- */
const narrow = () => matchMedia('(max-width:1099px)').matches;
function choose(pick, tab) {
  S.pick = pick; if (tab) S.tab = tab; drawMap(); drawLanes(); if (tab || S.tab === 'links') drawSide();
  if (pick?.link) { const c = $('card-' + pick.link); if (c && !narrow()) { const b = $('sheet'), r = c.getBoundingClientRect(), q = b.getBoundingClientRect(); if (r.top < q.top || r.bottom > q.bottom) b.scrollTop += r.top - q.top - 12 } }
}
// Move the pen and the map to one moment of one signal.
function point(i, t, id) { if (S.view !== i) view(i); stop(); S.t = t; S.pick = { thing: id, quiet: true }; drawMap(); drawLanes(); move() }
function source(file, n) { S.file = file; S.aim = n; drawFiles(); if (narrow()) $('files').scrollIntoView({ behavior: 'smooth' }) }
document.addEventListener('click', e => {
  const b = e.target.closest('[data-case],[data-file],[data-src],[data-view],[data-tab],[data-link],[data-thing],[data-close],[data-truth],[data-grow]'); if (!b) { if (e.target.closest('#canvas') && S.pick?.thing) choose(null); return }
  const d = b.dataset;
  if (d.case) { try { history.replaceState(null, '', '#' + d.case) } catch { /* no address of its own */ } open(d.case) }
  else if (d.src) source(d.src, +d.line);
  else if (d.file) { S.file = d.file; S.aim = 0; drawFiles() }
  else if (d.view) view(+d.view);
  else if (d.tab) { S.tab = d.tab; drawSide(); $('sheet').scrollTop = 0 }
  else if (d.link) { const id = +d.link; choose(S.pick?.link === id && b.closest('.card') ? null : { link: id }, 'links') }
  else if (d.thing) choose(S.pick?.thing === d.thing ? null : { thing: d.thing });
  else if ('close' in d) choose(null);
  else if ('truth' in d) $('truth').scrollIntoView({ behavior: 'smooth', block: 'start' });
  else if (d.grow) { const w = $('work'), t = $(d.grow), big = !t.classList.contains('big'); document.querySelectorAll('.big').forEach(x => x.classList.remove('big')); w.classList.toggle('max', big); t.classList.toggle('big', big); drawLanes(); drawMap() }
});
document.querySelectorAll('.grow').forEach(b => b.setAttribute('aria-label', 'Make this panel bigger or smaller'));
$('play').onclick = play;
const about = open => { $('about').hidden = !open; $('brand').setAttribute('aria-expanded', open) };
$('brand').onclick = e => { e.stopPropagation(); about($('about').hidden) };
document.addEventListener('click', e => { if (!e.target.closest('#about')) about(false) });
$('theme').onclick = () => { root.dataset.theme = dark() ? 'light' : 'dark' };
const lanes = $('lanes'), seek = e => { const r = lanes.getBoundingClientRect(), v = S.v; S.t = v.from + (e.clientX - r.left - P.L) / (P.W - P.L - P.R) * (v.to - v.from); move() };
lanes.addEventListener('pointerdown', e => { stop(); lanes.setPointerCapture(e.pointerId); seek(e) });
lanes.addEventListener('pointermove', e => { if (e.buttons) seek(e) });
lanes.addEventListener('keydown', e => { const k = { ArrowRight: 1, ArrowLeft: -1, PageUp: 10, PageDown: -10 }[e.key]; if (k) { e.preventDefault(); stop(); S.t += k * (S.v.to - S.v.from) / 150; move() } });
document.addEventListener('keydown', e => { if (e.key === 'Escape') { if (!$('about').hidden) return about(false); const g = document.querySelector('.big'); if (g) g.querySelector('.grow').click(); else if (S.pick?.thing) choose(null) } });
let size = ''; const watch = new ResizeObserver(() => { const now = `${$('canvas').clientWidth} ${$('canvas').clientHeight} ${$('paper').clientWidth}`; if (S.v && now !== size) { size = now; drawLanes(); drawMap() } }); watch.observe($('canvas')); watch.observe($('paper'));
const themed = () => { if (S.d && S.tab === 'insight') frame() };
new MutationObserver(themed).observe(root, { attributes: true, attributeFilter: ['data-theme'] }); matchMedia('(prefers-color-scheme:dark)').addEventListener('change', themed);
addEventListener('hashchange', () => { const id = location.hash.slice(1); if (id && id !== S.id && INDEX.some(c => c.id === id)) open(id) });
open(location.hash.slice(1));
}
