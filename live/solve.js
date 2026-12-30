/* Only in the version on claude.ai: solve a case live, take a solution down again, bring an old one back.
   The page asks Claude through the viewer's own account. Solutions are kept in the viewer's private part of the page's store. */
window.PLANTMAP_LIVE = app => {
  const { S, esc, clock, ticks, INDEX, cases, load } = app, $ = id => document.getElementById(id);
  const use = name => window.claude?.use ? window.claude.use(name).catch(() => null) : Promise.resolve(null);

  /* ---- what is solved, and by which run ---- */
  const mem = Object.fromEntries(INDEX.map(c => [c.id, { recorded: c.state === 'solved', shown: c.state === 'solved' ? 'recorded' : null, runs: [], touched: false }]));
  const checks = {}; // marking of a finding that has no marks yet: the time it began, or 'failed', by run
  const now = {}; // runs in progress or stopped, by case
  const KEEP = 8;
  let col = null, confirmed, kept = null; const first = new Promise(r => { confirmed = r });
  const old = id => [...mem[id].runs.map(r => ({ id: r.id, when: r.at })).reverse(), ...(mem[id].recorded ? [{ id: 'recorded' }] : [])];
  const state = id => now[id]?.busy ? 'solving' : mem[id].shown ? 'solved' : 'open';

  (async () => {
    const [db, user] = await Promise.all([use('db'), use('user')]), me = await user?.id?.().catch(() => null);
    if (!db || !me) { kept = false; return draw() }
    col = db.collection('data/users/' + me);
    col.onSnapshot(snap => {
      for (const doc of snap.docs) {
        const m = mem[doc.id], was = JSON.parse(JSON.stringify(doc.data() ?? null)); if (!m || !was) continue; // a copy, because the store hands out frozen data
        const all = new Map(m.runs.map(r => [r.id, r])); for (const r of was.runs || []) { const mine = all.get(r.id); if (!mine) all.set(r.id, r); else mine.marks ??= r.marks } m.runs = [...all.values()].sort((a, b) => a.at - b.at).slice(-KEEP);
        const shown = m.touched ? m.shown : was.shown ?? null;
        if (shown === m.shown || (shown && shown !== 'recorded' && !all.has(shown))) continue;
        m.shown = shown; app.drawCases(); if (S.id === doc.id && S.d) app.open(doc.id);
      }
      if (!snap.metadata.fromCache) { kept = true; confirmed() }
    }, () => { kept = false; draw() });
  })();
  // One write at a time for each case, and none before the store has said what it already holds.
  const queue = {};
  const save = id => { mem[id].touched = true; queue[id] = (queue[id] || first).then(() => col.doc(id).set(JSON.parse(JSON.stringify({ shown: mem[id].shown, runs: mem[id].runs })))).catch(() => { kept = false; draw() }) };
  function show(id, run) { mem[id].shown = run; delete now[id]; save(id); app.drawCases(); if (S.id === id) app.open(id) }

  /* ---- what the dashboard shows for a case ---- */
  let truth = null; const truths = async () => truth ??= await fetch('data/truth.json').then(r => r.json()).catch(() => ({}));
  function dress(id, d) {
    const m = mem[id]; if (m.shown === 'recorded') return d;
    const run = m.shown && m.runs.find(r => r.id === m.shown), full = d.views.filter(v => v.label !== 'close');
    const views = full.map((v, i) => { const mine = (run?.insight.findings || []).map(f => f.chart).filter(c => c?.view === i + 1); return { ...v, marks: mine.filter(c => c.mark).map(c => ({ t: c.mark.t, label: c.mark.label })).sort((a, b) => a.t - b.t), lead: [...new Set(mine.flatMap(c => c.signals))] } });
    const bare = { ...d, views, insight: null, answer: null, runs: d.runs.filter(r => r.phase === 'map') };
    if (!run) return bare;
    if (!run.marks && !checks[run.id] && key(id, d)) again(id, run);
    return { ...bare, live: run, insight: { title: run.insight.title, get html() { return page(bare, run.insight) } }, answer: run.marks ? marked(key(id, d), run.marks) : null, truth: run.marks ? null : key(id, d) };
  }
  // The real answer: what the recorded run was marked against, or what live/truth.json holds for a case without one.
  const key = (id, d) => { const k = truth?.[id]; return k && { ...k, against: k.against || d.answer.against, rows: k.rows || d.answer.rows.filter(r => r.match !== 'open').map(({ item, record }) => ({ item, record })) } };
  function marked(k, m) {
    const rows = k.rows.map((r, i) => ({ ...r, ...m.rows[i] })), yes = rows.filter(r => r.match === 'yes').length;
    if (k.extra && m.extra) rows.push({ item: 'What else Claude named', claude: m.extra, record: k.extra, match: k.wrong ? 'no' : 'open' });
    return { title: k.rows.length > 1 ? `${yes} of ${k.rows.length} ${k.noun} right` : yes ? 'Right' : 'Wrong', against: k.against, rows, note: 'A second Claude did the marking. It saw the real answer, the first one didn’t.' };
  }

  /* ---- the finding as a page. Claude sends plain fields, and everything is escaped here. ---- */
  const num = v => Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-US') : Math.abs(v - Math.round(v)) < .05 ? String(Math.round(v) || 0) : v.toFixed(1);
  const list = (title, rows) => rows.length ? `<h2>${title}</h2><ul>${rows.map(r => `<li>${esc(r)}</li>`).join('')}</ul>` : '';
  const page = (d, i) => `<p><strong>${esc(i.answer)}</strong></p>${i.findings.map(f => `<div class="card ${f.tone}"><h3>${esc(f.name)}</h3><p>${esc(f.text)}</p>${f.chart ? chart(d, f.chart) : ''}</div>`).join('')}${list('What this can’t tell', i.unsure)}${list('What to do next', i.next)}`;
  function chart(d, c) {
    const v = d.views[c.view - 1], a = c.from, b = c.to, x = t => Math.round(Math.max(0, Math.min(1, (t - a) / (b - a))) * 10000) / 10;
    const lanes = c.signals.map(tag => {
      const l = v.lanes.find(l => l.tag === tag), t = d.things.find(t => t.tag === tag), top = `<div class="name">${esc(t?.name || tag)}${t?.unit ? ` <small>${esc(t.unit)}</small>` : ''}</div>`;
      if (l.kind === 'switch') {
        const on = l.on || l.share.flatMap((s, i) => s >= .5 ? [[v.from + i * v.step, v.from + (i + 1) * v.step]] : []);
        return `<div class="lane switch">${top}<svg viewBox="0 0 1000 10" preserveAspectRatio="none" aria-hidden="true">${on.filter(([s, e]) => e > a && s < b).map(([s, e]) => `<rect x="${x(s)}" width="${Math.max(x(e) - x(s), 1.2)}" height="10"/>`).join('')}</svg></div>`;
      }
      const step = l.kind === 'step', all = step ? l.points.map(([t, m]) => [t, m, m, m]) : l.mean.map((m, i) => [v.from + (i + .5) * v.step, m, l.low?.[i] ?? m, l.high?.[i] ?? m]);
      const before = step ? all.filter(p => p[0] < a).at(-1) : null, pts = [...(before ? [[a, ...before.slice(1)]] : []), ...all.filter(p => p[0] >= a && p[0] <= b)], real = pts.filter(p => p[1] != null); if (!real.length) return '';
      const lo = Math.min(...real.map(p => p[2])), hi = Math.max(...real.map(p => p[3])), base = lo < .35 * hi ? Math.min(0, lo) : lo, pad = (hi - base) * .06 || 1, y = v => Math.round((hi + pad - v) / (hi - base + 2 * pad) * 10000) / 100;
      let line = '', pen = false; for (const [t, m] of pts) { if (m == null) { pen = false; continue } line += !pen ? `M${x(t)} ${y(m)}` : step ? `H${x(t)}V${y(m)}` : `L${x(t)} ${y(m)}`; pen = true } if (step) line += 'H1000';
      const band = step ? '' : real.map((p, i) => `${i ? 'L' : 'M'}${x(p[0])} ${y(p[3])}`).join('') + [...real].reverse().map(p => `L${x(p[0])} ${y(p[2])}`).join('') + 'z';
      return `<div class="lane">${top}<div class="plot"><svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">${band ? `<path style="fill:var(--data);stroke:none;opacity:.22" d="${band}"/>` : ''}<path d="${line}"/></svg><i class="hi" style="top:${y(hi)}%">${num(hi)}</i><i class="lo" style="top:${y(lo)}%">${num(lo)}</i></div></div>`;
    }).join('');
    const mark = c.mark && c.mark.t >= a && c.mark.t <= b ? `<i class="mark${x(c.mark.t) > 500 ? ' left' : ''}" style="left:${x(c.mark.t) / 10}%;top:0"><em>${esc(c.mark.label)}</em></i>` : '';
    return `<figure class="chart"><figcaption><b>${esc(c.title)}</b></figcaption><div class="lanes" style="padding-top:${mark ? 24 : 4}px">${mark}${lanes}</div><div class="axis">${ticks(a, b, 4, v.unit).map(([t, s]) => `<span style="left:${x(t) / 10}%;transform:translateX(${x(t) < 40 ? '0' : x(t) > 960 ? '-100%' : '-50%'})">${s}</span>`).join('')}</div></figure>`;
  }

  /* ---- what Claude gets to read: the problem, the files, the map and the signals. Never the source or the answers. ---- */
  const iso = (v, t) => v.unit === 's' ? String(+t.toFixed(2)) : new Date(t * 1000).toISOString().slice(0, 16).replace('T', ' ');
  const when = (v, s) => { if (s == null || s === '') return null; const t = v.unit === 's' ? parseFloat(s) : Date.parse(String(s).trim().replace(' ', 'T').slice(0, 16) + 'Z') / 1000; return Number.isFinite(t) && t >= v.from - 1 && t <= v.to + 1 ? Math.min(v.to, Math.max(v.from, t)) : null };
  const short = v => v == null ? '' : String(+(+v).toPrecision(5));
  function table(v, n) {
    const top = `Recording ${n}: ${v.recording}, from ${iso(v, v.from)} to ${iso(v, v.to)}${v.unit === 's' ? ', time in seconds' : ''}`;
    if (v.unit === 's') return `${top}\n${v.lanes.map(l => l.kind === 'switch' ? `${l.tag} is on during: ${l.on.map(([a, b]) => `${iso(v, a)} to ${iso(v, b)}`).join('; ') || 'never'}` : `${l.tag} changes to (time=value): ${l.points.map(([t, x]) => `${iso(v, t)}=${short(x)}`).join(' ')}`).join('\n')}`;
    const size = v.step < 5400 ? `${Math.round(v.step / 60)} minutes` : `${(v.step / 3600).toFixed(1)} hours`, cell = (l, i) => { if (l.kind === 'switch') return short(l.share[i]); const m = l.mean[i], a = l.low?.[i] ?? m, b = l.high?.[i] ?? m; return m == null ? '' : short(a) === short(b) ? short(m) : `${short(m)}(${short(a)}..${short(b)})` };
    return `${top}. Each row is a slice of ${size}. A cell is the average, with the lowest and highest reading in brackets. For an on and off signal it is the share of time on. An empty cell means no reading.\ntime|${v.lanes.map(l => l.tag).join('|')}\n${Array.from({ length: (v.lanes[0].share || v.lanes[0].mean).length }, (_, i) => `${iso(v, v.from + i * v.step)}|${v.lanes.map(l => cell(l, i)).join('|')}`).join('\n')}`;
  }
  const prompt = d => `You work next to an engineer who has to find out why something at a plant went wrong. Solve the case below from its files, its map and its signals. The map was made by people who know the plant, so take it as given.

Work like this: say what stands out, name the possible causes, test each one against the signals, look for what speaks against the obvious answer, and check for gaps, frozen readings and other traps. Then write the finding.

Write for someone who is not a native speaker and reads fast: short sentences, everyday words, no jargon. Use the names from the map, not the signal codes. Never state something as fact unless a file or the data shows it. If you can't tell, say so. Say how sure you are.

Reply with JSON objects only, one per line, each on a single line. No other text and no code fences. In this order:
1. Three to five lines on what stands out:
{"look":"at most 18 words","signal":"SIGNAL CODE","recording":1,"time":"as written in the data"}
2. Two to four lines, one for each possible cause you tested:
{"test":"the possible cause, at most 8 words","holds":"yes" or "no" or "unclear","why":"at most 22 words","signal":"SIGNAL CODE","recording":1,"time":"as written in the data"}
3. One last line with the finding, under 150 words in all:
{"insight":{"title":"the answer to the problem in one short sentence","answer":"one or two sentences that add to the title","findings":[{"name":"a few words","tone":"bad" or "good" or "careful","text":"two or three short sentences with the numbers that prove it","chart":{"title":"what the chart shows, in one short sentence","recording":1,"from":"time","to":"time","signals":["one to three SIGNAL CODES"],"mark":{"time":"time","label":"at most 4 words"}}}],"unsure":["what this data can't tell"],"next":["who checks what on site"]}}
Give each separate finding its own entry, at most four. Pick the chart's time window so that the point is easy to see.

THE PROBLEM
${d.problem}
${d.story.join(' ')}
What to find out: ${d.find_out}
Where: ${d.machine}, ${d.place}

THE MAP
Things:
${d.things.map(t => `- ${t.name}${t.tag ? ` [${t.tag}${t.unit ? ', ' + t.unit : ''}]` : ''}: ${t.what}${t.words ? ` 0 means ${t.words[0]}, 1 means ${t.words[1]}.` : ''}`).join('\n')}
Links:
${d.links.map(k => `- ${k.claim}`).join('\n')}

THE FILES
${d.files.map(f => { const whole = f.count <= 160; return `${f.name}, ${f.count} lines${whole ? '' : ', the first ones'}:\n${f.lines.filter(([n]) => whole || n <= 5).map(([, s]) => s).join('\n')}` }).join('\n\n')}

THE SIGNALS
${d.views.map((v, i) => table(v, i + 1)).join('\n\n')}`;

  /* ---- marking: a second, separate question to Claude, with the finding and the real answer ---- */
  const exam = (d, k, i) => `Mark the work of another Claude. It worked on the problem below without seeing the real answer. Compare its finding with the real answer, row by row.

"yes": the finding gives the same cause, thing or period as its main or most likely answer. Careful words like "probably" are fine. A period is right if its dates overlap the real ones.
"no": the finding gives something else for this row, or names the right thing only as one of several options.
"missed": the finding says nothing about this row.
Only what the finding says counts, not what you think is true. Be strict: if in doubt, it isn't "yes".${k.how ? '\n' + k.how : ''}

THE PROBLEM
${d.problem}
${d.find_out}

THE FINDING
${i.title}
${i.answer}
${i.findings.map(f => `- ${f.name}: ${f.text}`).join('\n')}
What it can't tell: ${i.unsure.join(' ') || 'nothing named'}

THE REAL ANSWER
${k.rows.map((r, n) => `Row ${n + 1}. ${r.item}: ${r.record}`).join('\n')}

Reply with one JSON object and nothing else:
{"rows":[{"row":1,"match":"yes" or "no" or "missed","claude":"what the finding says for this row, at most 14 words","why":"for no and missed: the reason, at most 14 words. For yes: empty"}]${k.extra ? ',"extra":"periods the finding names as real that overlap with no row, at most 25 words. Leave out everything that belongs to a row. Empty if there are none"' : ''}}
Give exactly ${k.rows.length} row${k.rows.length > 1 ? 's' : ''}, in the same order. Use short sentences and everyday words.`;
  function grade(k, reply) {
    const o = parse(reply.slice(reply.indexOf('{'), reply.lastIndexOf('}') + 1)), rows = Array.isArray(o?.rows) ? o.rows : [];
    if (rows.length !== k.rows.length || rows.some((r, i) => +r?.row !== i + 1 || !['yes', 'no', 'missed'].includes(r.match))) return null;
    return { rows: rows.map(r => ({ match: r.match, claude: (r.match !== 'missed' && text(r.claude, 200)) || 'Said nothing about it', why: r.match === 'no' ? text(r.why, 200) : '' })), extra: text(o.extra, 300) };
  }
  // Without marks the finding still stands, and the viewer can ask for them again.
  async function mark(id, d, insight, sample, signal) {
    await truths(); const k = key(id, d); if (!k) return null;
    try { return grade(k, (await sample(exam(d, k, insight), { signal, cache: false, modelTier: 'complex' })).text) } catch (e) { if (!e?.code) console.error(e); return null }
  }

  /* ---- reading the reply, line by line, while it is being written ---- */
  const text = (v, n = 400) => typeof v === 'string' ? v.trim().slice(0, n) : '';
  const signal = (d, v, tag) => v?.lanes.some(l => l.tag === tag) && d.things.some(t => t.tag === tag);
  function tidy(d, i) {
    const row = r => Array.isArray(r) ? r.map(x => text(x)).filter(Boolean).slice(0, 6) : [];
    const plot = c => {
      const n = Math.round(+c?.recording) || 1, v = d.views[n - 1], signals = Array.isArray(c?.signals) ? c.signals.filter(s => signal(d, v, s)).slice(0, 3) : []; if (!signals.length) return null;
      let a = when(v, c.from) ?? v.from, b = when(v, c.to) ?? v.to; const least = v.step ? v.step * 6 : 2; if (b - a < least) { const mid = (a + b) / 2; a = Math.max(v.from, mid - least); b = Math.min(v.to, mid + least) }
      const t = when(v, c.mark?.time), label = text(c.mark?.label, 40); return { view: n, title: text(c.title, 160), from: a, to: b, signals, mark: t != null && label ? { t, label } : null };
    };
    const findings = (Array.isArray(i?.findings) ? i.findings : []).slice(0, 5).map(f => ({ name: text(f?.name, 90), tone: ['bad', 'good', 'careful'].includes(f?.tone) ? f.tone : 'careful', text: text(f?.text, 700), chart: plot(f?.chart) })).filter(f => f.name && f.text);
    return text(i?.title) && findings.length ? { title: text(i.title, 200), answer: text(i.answer, 500), findings, unsure: row(i.unsure), next: row(i.next) } : null;
  }
  const parse = s => { try { return JSON.parse(s) } catch { return null } };
  const WHY = { not_granted: 'Claude wasn’t allowed to run here. Reload the page to be asked again.', sampling_disabled: 'Claude isn’t available for this account.', rate_limited: 'Claude is at its limit right now. Try again a bit later.', session_expired: 'You have been signed out of Claude. Sign in and try again.', none: 'Claude can’t be reached from here. Open this page on claude.ai while signed in.', odd: 'Claude’s answer came back incomplete. Try again.' };
  const wait = ms => new Promise(r => setTimeout(r, ms));

  async function solve(id) {
    if (now[id]?.busy) return;
    const ctl = new AbortController(), r = now[id] = { id, busy: true, stage: 0, notes: [], begin: Date.now(), ctl, follow: true, error: '' };
    app.drawCases(); if (S.id === id) app.open(id);
    const d = dress(id, await load(id)), sample = await use('sample');
    try {
      if (!sample) throw { code: 'none' };
      const ask = prompt(d), n = (k, one) => `${k} ${one}${k === 1 ? '' : 's'}`;
      r.notes.push({ stage: 0, text: `Gave Claude ${n(d.files.length, 'file')}, the map with ${n(d.links.length, 'link')}, and ${n(d.things.filter(t => t.tag && d.views.some(v => v.lanes.some(l => l.tag === t.tag))).length, 'signal')}.` });
      draw(); await wait(1600); if (ctl.signal.aborted) throw { code: 'cancelled' }; r.stage = 1; draw();
      // Lines can arrive faster than anyone can read, so each one gets a moment on the screen.
      let done = 0, found = null, all = '', over = false; const todo = [];
      const eat = (whole, last) => { all = whole; const lines = whole.split('\n'); if (!last) lines.pop(); for (; done < lines.length; done++) { const o = parse(lines[done].trim()); if (o?.insight) found = o.insight; else if (o?.look || o?.test) todo.push(o) } };
      const pace = (async () => { while (!over || todo.length) { const o = todo.shift(); if (!o) { await wait(150); if (!r.busy) return; if (!todo.length && r.stage === 2 && all.includes('"insight"')) { r.stage = 3; draw() } continue } note(d, r, o); draw(); await wait(1100); if (!r.busy) return } })();
      const got = await sample(ask, { onText: ({ text }) => eat(text), signal: ctl.signal, cache: false, modelTier: 'complex' });
      eat(got.text, true); over = true; await pace; if (ctl.signal.aborted) throw { code: 'cancelled' };
      found ??= parse(got.text.slice(got.text.indexOf('{"insight"'), got.text.lastIndexOf('}') + 1))?.insight;
      const insight = tidy(d, found); if (!insight) throw { code: 'odd' };
      const run = { id: 'run-' + r.begin, at: r.begin, seconds: Math.round((Date.now() - r.begin) / 1000), notes: r.notes, insight };
      r.stage = 4; draw(); run.marks = await mark(id, cases[id], insight, sample, ctl.signal); if (!run.marks) checks[run.id] = 'failed'; r.busy = false;
      mem[id].runs = [...mem[id].runs, run].slice(-KEEP); show(id, run.id);
    } catch (e) {
      r.busy = false; if (e?.code === 'cancelled') delete now[id]; else { r.error = WHY[e?.code] || 'Something went wrong on the way to Claude. Try again.'; if (!e?.code) console.error(e) }
      app.drawCases(); if (S.id === id) app.drawSide();
    }
  }
  const HOLDS = { yes: ['ok', 'Fits'], no: ['bad', 'Doesn’t fit'], unclear: ['wait', 'Can’t tell'] };
  function note(d, r, o) {
    const n = d.views[(Math.round(+o.recording) || 1) - 1] ? Math.round(+o.recording) || 1 : 1, v = d.views[n - 1], t = signal(d, v, o.signal) ? when(v, o.time) : null, at = t == null ? '' : clock(t, v.unit);
    if (o.look) { r.stage = Math.max(r.stage, 1); r.notes.push({ stage: 1, text: text(o.look, 220), at }) }
    else { r.stage = Math.max(r.stage, 2); r.notes.push({ stage: 2, text: text(o.test, 120), holds: HOLDS[o.holds] ? o.holds : 'unclear', why: text(o.why, 260), at }) }
    // The map and the signals follow along, until the viewer takes over.
    if (t != null && r.follow && S.id === r.id) app.point(n - 1, t, d.things.find(x => x.tag === o.signal).id);
  }

  /* ---- the right side while a case is open ---- */
  const STEPS = ['Read the problem, the files and the map', 'Look for what stands out', 'Test the possible causes', 'Write the finding', 'Check it against the real answer'];
  const line = n => n.stage === 2 ? `<li><i class="lamp ${HOLDS[n.holds][0]}"></i><div><b>${esc(n.text)}</b> <span class="mut">${HOLDS[n.holds][1]}.</span> ${esc(n.why)}</div></li>` : `<li><div>${esc(n.text)}${n.at ? ` <span class="mut">${esc(n.at)}</span>` : ''}</div></li>`;
  const steps = (notes, stage, many = STEPS.length) => `<ol class="big-steps">${STEPS.slice(0, many).map((s, i) => `<li class="${i < stage ? 'done' : i === stage ? 'busy' : ''}"${i === stage ? ' aria-current="step"' : ''}><i class="lamp ${i < stage ? 'ok' : i === stage ? 'wait' : ''}"></i><div><b>${s}</b>${notes.some(n => n.stage === i) ? `<ul>${notes.filter(n => n.stage === i).map(line).join('')}</ul>` : i === stage && i ? `<p class="mut">${i === 4 ? 'A second Claude is marking it…' : 'Claude is thinking…'}</p>` : ''}</div></li>`).join('')}</ol>`;
  const date = at => { const d = new Date(at); return `${d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}, ${d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}` };
  const label = o => o.when ? `Live run from ${date(o.when)}` : 'Recorded run';
  function side() {
    const id = S.id, r = now[id], past = old(id);
    if (r?.busy) return `<div class="pad solve"><div class="count"><h3>Claude is on it</h3><span class="mut" id="clock">${since(r)}</span></div>${steps(r.notes, r.stage)}<button class="key" data-do="stop">Stop</button></div>`;
    return `<div class="pad solve"><div class="count"><h3>Not solved yet</h3></div>${r?.error ? `<p class="oops" role="alert">${esc(r.error)}</p>` : ''}<p>Claude gets the problem, the files, the map and the signals. It takes about a minute and uses your own Claude account.</p>
<div class="keys"><button class="key go" data-do="solve">Start solving</button>${past.length === 1 ? `<button class="key" data-do="old" data-run="${esc(past[0].id)}">Show a previous solution</button>` : ''}</div>
${past.length > 1 ? `<details class="past"><summary class="key">Show a previous solution</summary><ul>${past.map(o => `<li><button data-do="old" data-run="${esc(o.id)}">${esc(label(o))}</button></li>`).join('')}</ul></details>` : ''}
${steps([], -1)}${kept === false && window.claude ? '<p class="mut">New solutions stay only until you close this page.</p>' : ''}</div>`;
  }
  const since = r => { const s = Math.floor((Date.now() - r.begin) / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` };
  function draw() { if (S.d && S.tab === 'solve') { const box = $('sheet'), low = box.scrollHeight - box.scrollTop - box.clientHeight < 60; app.drawSide(); if (low && now[S.id]?.busy) box.scrollTop = box.scrollHeight } }
  setInterval(() => { const r = now[S.id], c = $('clock'); if (r?.busy && c) c.textContent = since(r); if ($('check-clock') && checks[S.d.live?.id] > 0) $('strip').outerHTML = strip(S.d.live) }, 1000);

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-do]'); if (!b) return; const id = S.id, what = b.dataset.do;
    if (what === 'solve') solve(id);
    else if (what === 'stop') now[id]?.ctl.abort();
    else if (what === 'mark') again(id, S.d.live);
    else if (what === 'unsolve') show(id, null);
    else if (what === 'old') truths().then(() => show(id, b.dataset.run));
  });
  // A finding without marks, because the marking failed or the run is older than the marking, gets them as soon as it is on screen.
  // It is tried once by itself, and after that only when the viewer asks.
  const strip = run => checks[run.id] === 'failed' ? '<button class="verdict plain" id="strip" data-do="mark"><i class="lamp"></i><span><b>Not checked yet.</b> Claude didn’t answer. <u>Try again</u></span></button>'
    : `<div class="verdict plain" id="strip"><i class="lamp wait"></i><span><b>Checking the answer…</b> <span id="check-clock">${since({ begin: checks[run.id] })}</span><br>${Date.now() - checks[run.id] > 45000 ? 'This is taking long. If claude.ai asks for permission, say yes.' : 'A second Claude compares it with the real one.'}</span></div>`;
  async function again(id, run) {
    if (checks[run.id] > 0) return; checks[run.id] = Date.now();
    const put = () => { const e = $('strip'); if (S.d?.live === run && e) e.outerHTML = run.marks ? app.verdict(S.d.answer) : strip(run) }; put();
    const sample = await use('sample'), marks = sample && await mark(id, cases[id], run.insight, sample);
    if (marks) { run.marks = marks; delete checks[run.id]; save(id) } else checks[run.id] = 'failed';
    if (S.d?.live !== run) return; if (marks) { S.d.answer = marked(key(id, cases[id]), marks); S.d.truth = null; const e = $('truth'); if (e) e.outerHTML = app.truth(S.d.answer) } put();
  }
  $('mid').addEventListener('pointerdown', () => { if (now[S.id]) now[S.id].follow = false }, true);

  const ready = truths();
  return {
    state, dress, side,
    // Above a finding: which run it came from, and the way back.
    bar: () => `<div class="solved"><span>${esc(S.d.live ? label({ when: S.d.live.at }) : 'Recorded run')}</span><button class="key small" data-do="unsolve">Unsolve</button></div>${S.d.truth ? strip(S.d.live) : ''}`,
    truth: () => { const t = S.d.truth; return t ? `<section class="sect" id="truth"><h3>What it really was</h3><p class="mut">Claude never saw this. It comes from ${esc(t.against)}.</p><ul class="rows">${t.rows.map(r => `<li><i class="lamp"></i><div><b>${esc(r.item)}</b><p>${esc(r.record)}</p></div></li>`).join('')}</ul></section>` : '' },
    log: () => { const r = S.d.live; return r ? `<section class="sect" style="border-top:0"><h3>How Claude solved it</h3><p class="mut">Live, in ${r.seconds < 90 ? r.seconds + ' seconds' : (r.seconds / 60).toFixed(1) + ' minutes'}. Claude read the signals as averages over short slices of time. ${r.marks ? 'Its answer was marked, but nobody has checked the numbers in it.' : 'Nobody has checked its numbers.'}</p>${steps(r.notes, 5, r.marks ? 5 : 4)}</section>` : '' },
    prompt, exam, key, tidy, grade, ready, // for the test runs outside the page
  };
};
