"use strict";
const $ = (s) => document.querySelector(s);
const NS = "http://www.w3.org/2000/svg";
const BASESCAN = "https://sepolia.basescan.org", REACTSCAN = "https://lasna.reactscan.net";
const COIN = { BTCUSDT: "Bitcoin", ETHUSDT: "Ether", SOLUSDT: "Solana", BNBUSDT: "BNB", XRPUSDT: "XRP", DOGEUSDT: "Dogecoin" };
const W = 12, H = 720;
const S = { meta: null, list: [], cur: null, touch: null, run: null, poll: null, day: null, busy: false };

const dropTxt = (sym) => S.meta && S.meta.drops ? (S.meta.drops[sym] * 100).toLocaleString("en-US", { maximumFractionDigits: 1 }) + "%" : "";
const DROPS_TXT = "1.5% for Bitcoin, 2% for Ether, 2.5% for BNB, 3% for Solana, XRP and Dogecoin";
const pct = (bps, d = 2) => (bps >= 0 ? "+" : "−") + Math.abs(bps / 100).toFixed(d) + "%";
const pctAbs = (bps, d = 2) => Math.abs(bps / 100).toFixed(d) + "%";
const money = (x) => { const d = x >= 1000 ? 2 : x >= 10 ? 3 : x >= 1 ? 4 : 5; return "$" + x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); };
const mmss = (k) => { const s = Math.round(k * 5); const m = Math.floor(s / 60); return m + ":" + String(s % 60).padStart(2, "0"); };
const when = (t) => { const d = new Date(t * 1000); return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) + ", " + d.toISOString().slice(11, 16) + " UTC"; };
const short = (h) => h ? h.slice(0, 10) + "…" + h.slice(-6) : "";
const el = (tag, attrs = {}, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) { if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else e.setAttribute(k, v); } for (const c of kids) if (c != null) e.append(c); return e; };
const sv = (tag, attrs = {}, text) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); if (text != null) e.textContent = text; return e; };
const link = (href, text) => { const a = el("a", { href, target: "_blank", rel: "noopener" }); a.textContent = text; return a; };
const prob = (s) => 1 / (1 + Math.exp(-s / 1e6));
async function api(path, opts) {
  const r = await fetch(path, opts);
  let j = null; try { j = await r.json(); } catch (_) {}
  if (!r.ok) throw new Error((j && j.error) || ("Server said " + r.status));
  return j;
}

function story(m) {
  if (m.ai_k == null) return m.crash ? "AI held through a crash" : (m.plain_shakeout ? "Plain stop sold the dip, AI held" : "AI held; price drifted lower, floor held");
  if (m.ai_why === "floor") return m.ai_k === m.plain_k ? "Opened under the floor: both sold at once" : "AI held to the floor, then sold";
  return "AI sold " + mmss(m.ai_k + 1) + " in";
}

// ---------- numbers ----------
function renderNumbers(n) {
  const h = n.holdout, ai = h.ai, pl = h.plain, ds = h.deeper_stop, cmp = n.ai_vs_deeper_stop;
  $("#proof").innerHTML = "";
  const nv = n.november;
  $("#proof").append(
    "On ", el("b", { text: n.holdout_touches + " stop hits in 2026" }), " held out from training, a plain stop sold the dip and saw the price recover ",
    el("b", { text: pl.shakeouts + " times" }), ". This one: ", el("b", { text: String(ai.shakeouts) }), ". The price of waiting: in the " + n.holdout_crashes + " crashes it sold " + pctAbs(-ai.crash_bps_vs_plain) + " lower than the plain stop, still ",
    el("b", { text: pctAbs(cmp.crash_bps_mean) + " better" }), " than the simple fix, a stop 1% deeper (which sold the dip " + ds.shakeouts + " times). ",
    nv ? "November 2026, checked last: " : "", nv ? el("b", { text: nv.shakeouts.ai + " dip sells vs " + nv.shakeouts.plain }) : "", nv ? ". " : "",
    el("span", { class: "src", text: "Binance spot prices, 6 coins. Details below." }));
  $("#test-lede").textContent = "Each coin's stop sits a set distance under its highest price of the last hour, wider for coins that move more (" + DROPS_TXT + "). Every close at or under it is a stop hit. "
    + n.holdout_touches + " happened in Jan–Oct 2026. In " + n.holdout_crashes + " of them the price kept falling and broke the floor 2% lower within the hour: a crash. In the other " + n.holdout_wicks + " it did not: a wick.";
  const rows = [
    ["plain", "Plain stop", "sells at the first close under the stop"],
    ["ai", "Wick or Crash (AI)", "sells when the on-chain model says crash, or at the floor"],
    ["deeper_stop", "Deeper stop", "sells " + (n.settings.deeper_stop_extra_drop_x1e6 / 1e4).toFixed(1) + "% under the stop, or at the floor"],
    ["vol_at_touch", "Volatility check", "sells at the first touch only if the last minute was wild"],
    ["confirm", "Wait and see", "sells if still under the stop after " + Math.round(n.settings.confirm_bars * 5 / 60) + " min"],
    ["floor_only", "Floor only", "sells only at the floor"],
  ];
  const t = $("#rules"); t.innerHTML = "";
  t.append(el("thead", {}, el("tr", {}, ...["Rule", "Sold the dip", "In crashes vs plain", "In wicks vs plain", "Overall vs plain"].map((x) => el("th", { text: x, scope: "col" })))));
  const tb = el("tbody");
  for (const [k, name, how] of rows) {
    const r = h[k]; if (!r) continue;
    const nm = el("td", {}, el("span", { text: name }), el("br"), el("span", { class: "small", text: how }));
    tb.append(el("tr", { class: k === "ai" ? "ai" : "" }, nm,
      el("td", { text: r.shakeouts + " of " + n.holdout_touches }),
      el("td", { text: k === "plain" ? "—" : pct(r.crash_bps_vs_plain) }),
      el("td", { text: k === "plain" ? "—" : pct(r.wick_bps_vs_plain) }),
      el("td", { text: k === "plain" ? "—" : pct(r.mean_bps_vs_plain) })));
  }
  t.append(tb);
  $("#test-protocol").textContent = "How to read it: \"sold the dip\" means the rule sold, and an hour after the stop hit the price was back above its sale price. "
    + "Each rule's setting was picked on 2025 data alone so it sells the dip about half as often as the plain stop; then all were run once on 2026. "
    + "The model learned from 2022–2024. While building, three model versions were also compared on 2026 (the shipped one was the best on 2025), so November 2026 was kept untouched as a clean check. "
    + "AI vs deeper stop in crashes: " + pct(cmp.crash_bps_mean) + " (95% range " + pct((cmp.crash_bps_ci95_by_day || cmp.crash_bps_ci95)[0]) + " to " + pct((cmp.crash_bps_ci95_by_day || cmp.crash_bps_ci95)[1]) + (cmp.crash_bps_ci95_by_day ? ", resampling whole days because crashes cluster" : "") + "). "
    + "The volatility check sells the dip less often but loses more in crashes; no rule wins on both. The AI's results above are the exact integer math the contract runs.";
  const np_ = $("#test-nov");
  if (nv && np_) np_.textContent = "Clean check, November 2026 (not looked at until the end; same model and settings): " + nv.touches + " stop hits, " + nv.crashes + " crashes. Sold the dip: plain stop " + nv.shakeouts.plain + ", deeper stop " + nv.shakeouts.deeper_stop + ", Wick or Crash " + nv.shakeouts.ai
    + ". In crashes vs the plain stop: deeper stop " + pct(nv.crash_bps_vs_plain.deeper_stop) + ", Wick or Crash " + pct(nv.crash_bps_vs_plain.ai) + " (" + pct(nv.ai_vs_deeper_crash_bps) + " vs deeper stop, 95% range " + pct((nv.ai_vs_deeper_crash_bps_ci95_by_day || nv.ai_vs_deeper_crash_bps_ci95)[0]) + " to " + pct((nv.ai_vs_deeper_crash_bps_ci95_by_day || nv.ai_vs_deeper_crash_bps_ci95)[1]) + ").";
}

function renderAddr(dep) {
  const d = $("#addr"); d.innerHTML = "";
  d.append(el("dt", { text: "Desk, Base Sepolia" }), el("dd", {}, link(BASESCAN + "/address/" + dep.baseSepolia.Desk, dep.baseSepolia.Desk)));
  d.append(el("dt", { text: "WickOrCrash, Reactive Lasna" }), el("dd", {}, link(REACTSCAN + "/address/" + dep.lasna.WickOrCrash, dep.lasna.WickOrCrash)));
}

// ---------- list ----------
function filtered() {
  const sym = $("#f-sym").value, kind = $("#f-kind").value;
  return S.meta.gallery.filter((m) => (!sym || m.sym === sym) && (!kind || (kind === "wick" && !m.crash) || (kind === "crash" && m.crash) || (kind === "held" && m.ai_k == null && m.plain_shakeout)));
}
function renderList(items, countEl, countText) {
  S.list = items;
  const ol = $("#list"); ol.innerHTML = "";
  if (countEl) countEl.textContent = countText;
  if (!items.length) { ol.append(el("li", { class: "empty", text: "Nothing matches." })); return; }
  const frag = document.createDocumentFragment();
  for (const m of items) {
    const b = el("button", { type: "button", "data-id": String(m.id) },
      el("span", { class: "li-when", text: COIN[m.sym] + " · " + when(m.t) }),
      el("span", { class: "tag " + (m.crash ? "crash" : "wick"), text: m.crash ? "Crash" : "Wick" }),
      el("span", { class: "li-what", text: story(m) + " · " + pct(m.ai_vs_plain_bps) + " vs plain" }));
    if (S.cur && String(S.cur) === String(m.id)) b.setAttribute("aria-current", "true");
    b.addEventListener("click", () => { select(m.id, true); if (window.innerWidth <= 880) $("#plate").scrollIntoView({ behavior: "smooth", block: "start" }); });
    frag.append(el("li", {}, b));
  }
  ol.append(frag);
}
function refreshSet() {
  const it = filtered();
  renderList(it, $("#set-count"), it.length + " of " + S.meta.gallery.length + " stop hits, newest first");
}

// ---------- chart ----------
function drawChart(p) {
  const box = $("#chart"); box.innerHTML = "";
  const Wd = box.clientWidth || 600, Ht = box.clientHeight || 300;
  const ml = 4, mr = 58, mt = 12, mb = 22;
  const pre = p.ctx.map((c, i) => [-360 + i * 6, c]);
  const main = p.close.map((c, i) => [i - W, c]);
  const all = pre.concat(main).map((x) => x[1]).concat([p.stop, p.floor]);
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo) * 0.06; lo -= pad; hi += pad;
  const X = (k) => ml + (k + 360) / (H + 360) * (Wd - ml - mr), Y = (v) => mt + (hi - v) / (hi - lo) * (Ht - mt - mb);
  const svg = sv("svg", { viewBox: "0 0 " + Wd + " " + Ht, preserveAspectRatio: "none" });
  const g = sv("g", { class: "grid" });
  for (const k of [-360, 0, 360, 720]) {
    g.append(sv("line", { x1: X(k), x2: X(k), y1: mt, y2: Ht - mb }));
    svg.append(sv("text", { x: X(k), y: Ht - 6, class: "ax", "text-anchor": k === -360 ? "start" : k === 720 ? "end" : "middle" }, k === 0 ? "stop hit" : (k > 0 ? "+" : "−") + Math.abs(k / 12) + " min"));
  }
  svg.prepend(g);
  const z = p.scores || []; // zone shading: bars the contract judged
  const thr = S.meta.numbers.settings.ai_threshold_logit_x1e6;
  const path = (pts) => "M" + pts.map(([k, v]) => X(k).toFixed(1) + " " + Y(v).toFixed(1)).join("L");
  svg.append(sv("line", { x1: ml, x2: Wd - mr, y1: Y(p.stop), y2: Y(p.stop), class: "stopl" }));
  svg.append(sv("text", { x: Wd - mr + 6, y: Y(p.stop) + 4, class: "lab" }, "stop"));
  svg.append(sv("line", { x1: ml, x2: Wd - mr, y1: Y(p.floor), y2: Y(p.floor), class: "floorl" }));
  svg.append(sv("text", { x: Wd - mr + 6, y: Y(p.floor) + 4, class: "lab red" }, "floor"));
  svg.append(sv("path", { d: path(pre.concat([[-W, p.close[0]]])), class: "price pre" }));
  svg.append(sv("path", { d: path(main), class: "price" }));
  const now = sv("line", { x1: X(0), x2: X(0), y1: mt, y2: Ht - mb, class: "now", visibility: "hidden", id: "nowline" });
  svg.append(now);
  const fill = (k) => p.close[W + k + 1];
  const marks = [];
  if (p.plain_k != null) marks.push(["mk-plain", p.plain_k + 1, fill(p.plain_k), "plain sold", "var(--plain)"]);
  if (p.ai_k != null) marks.push(["mk-ai", p.ai_k + 1, fill(p.ai_k), p.ai_why === "floor" ? "AI sold at floor" : "AI sold", "var(--red)"]);
  else marks.push(["mk-end", H, p.close[W + H], "AI held", "var(--sea)"]);
  marks.forEach(([cls, k, v, label, col], i) => {
    const x = X(k), y = Y(v);
    svg.append(sv("circle", { cx: x, cy: y, r: 5, class: cls }));
    const below = y < mt + 30 || (i === 1 && Math.abs(X(marks[0][1]) - x) < 90);
    const anchor = x > Wd - mr - 80 ? "end" : "start";
    svg.append(sv("text", { x: anchor === "end" ? x - 8 : x + 8, y: below ? y + 18 : y - 9, class: "mlab", fill: col, "text-anchor": anchor }, label));
  });
  box.append(svg);
  box.setAttribute("aria-label", COIN[p.sym] + " price from 30 minutes before to 60 minutes after the stop hit. " + story(p) + ".");
  drawRisk(p, X, Wd, mr, thr);
}

function drawRisk(p, X, Wd, mr, thr) {
  // One cell per bar the contract judged, in order from the first touch. Height and colour = crash risk.
  const box = $("#risk"); box.innerHTML = "";
  const sc = p.scores || [];
  if (!sc.length) { box.append(el("p", { class: "risk-cap", text: p.plain_k != null ? "The first bar under the stop was already under the floor, so both stops sold at once and the model had nothing to decide." : "The price never closed under the stop here, so the contract had nothing to judge." })); return; }
  const Ht = 40, top = 2, bot = Ht - 2;
  const lo = thr - 3000000, hi = thr + 1500000;
  const Y = (s) => bot - (Math.min(hi, Math.max(lo, s)) - lo) / (hi - lo) * (bot - top - 4) - 4;
  const gap = sc.length > 120 ? 0 : 2;
  const cw = Math.min(16, (Wd - 40) / sc.length);
  const svg = sv("svg", { viewBox: "0 0 " + Wd + " " + Ht, preserveAspectRatio: "none" });
  sc.forEach(([k, s], i) => {
    const col = s > thr ? "var(--red)" : s > thr - 700000 ? "var(--amber)" : "var(--sea)";
    const y = Y(s);
    const r = sv("rect", { x: i * cw, y, width: Math.max(0.8, cw - gap), height: bot - y, fill: col, rx: cw > 6 ? 1.5 : 0 });
    r.append(sv("title", {}, mmss(k) + " after the hit: crash risk " + Math.round(prob(s) * 100) + "%" + (s > thr ? ", sell" : "")));
    svg.append(r);
  });
  svg.append(sv("line", { x1: 0, x2: sc.length * cw, y1: Y(thr), y2: Y(thr), class: "th" }));
  svg.append(sv("text", { x: sc.length * cw + 6, y: Y(thr) + 4, class: "cap" }, "sell line"));
  svg.append(sv("line", { x1: 0, x2: Wd, y1: bot + 0.5, y2: bot + 0.5, stroke: "var(--hair)" }));
  box.append(svg);
  const sold = p.ai_k != null && p.ai_why === "model";
  box.append(el("p", { class: "risk-cap", text: "The contract's crash risk for each 5-second bar under the stop, in order (" + sc.length + " bar" + (sc.length > 1 ? "s" : "") + "). "
    + (sold ? "The last one crossed the line, so it sold." : p.ai_why === "floor" ? "None crossed the line; the floor sold." : "None crossed the line, so it held.") }));
}

function renderResults(p) {
  const d = $("#results"); d.innerHTML = "";
  const plainTxt = p.plain_k != null ? money(p.plain_px) : "did not sell";
  const plainSub = p.plain_k != null ? "sold " + mmss(p.plain_k + 1) + " after the hit" : "";
  const aiTxt = p.ai_k != null ? money(p.ai_px) : money(p.end_px);
  const aiSub = p.ai_k != null ? (p.ai_why === "floor" ? "sold at the floor, " : "sold ") + mmss(p.ai_k + 1) + " after the hit" : "held; price 60 min later";
  const diff = pct(p.ai_vs_plain_bps);
  d.append(
    el("div", {}, el("dt", {}, el("span", { class: "dot plain" }), "Plain stop"), el("dd", {}, plainTxt, el("small", { text: plainSub }))),
    el("div", {}, el("dt", {}, el("span", { class: "dot " + (p.ai_k != null ? "ai" : "end") }), "AI stop"), el("dd", {}, aiTxt, el("small", { text: aiSub }))),
    el("div", {}, el("dt", { text: "AI vs plain" }), el("dd", {}, diff, el("small", { text: p.crash ? "it was a crash" : "it was a wick" }))));
}

// ---------- selection ----------
async function select(id, push) {
  stopPoll();
  S.cur = id; S.run = null;
  document.querySelectorAll("#list button").forEach((b) => { if (b.dataset.id === String(id)) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current"); });
  if (push) history.pushState({ t: String(id) }, "", "?t=" + encodeURIComponent(id));
  $("#p-title").textContent = "Loading…";
  let p;
  try { p = await api("/api/touch/" + encodeURIComponent(id)); }
  catch (e) {
    if (String(id).includes(":")) { // live day not cached on the server any more: fetch the day again
      const [sym, date] = String(id).split(":");
      try { await loadDay(sym, date, false); p = await api("/api/touch/" + encodeURIComponent(id)); } catch (e2) { return showErr(e2.message); }
    } else return showErr(e.message);
  }
  if (String(S.cur) !== String(id)) return;
  S.touch = p;
  $("#p-title").textContent = COIN[p.sym] + ", " + when(p.t);
  $("#p-sub").textContent = "Stop " + money(p.stop) + " (" + dropTxt(p.sym) + " under the last hour's high). Floor " + money(p.floor) + " (2% lower).";
  const v = $("#p-verdict"); v.className = "verdict " + (p.crash ? "crash" : "wick"); v.textContent = p.crash ? "Crash" : "Wick";
  drawChart(p); renderResults(p);
  $("#steps").hidden = true; $("#steps").innerHTML = "";
  const rb = $("#run-btn"); rb.disabled = p.plain_k == null; rb.textContent = "Replay it on-chain";
  const rec = (S.meta.runs || []).filter((r) => String(r.touch) === String(id) && r.state === "done").pop();
  $("#run-note").innerHTML = "";
  $("#run-note").append("Sends these real bars to a contract on Base Sepolia. The Reactive Network contract judges each one and sells through a callback. Takes 20 seconds to 3 minutes. Test networks; fills are simulated at the replayed price.");
  if (rec) { const a = el("a", { href: "#" }, "See the recorded run"); a.addEventListener("click", (e) => { e.preventDefault(); watch(rec.id); }); $("#run-note").append(" ", a, "."); }
}
function clearPanel() {
  stopPoll(); S.cur = null; S.touch = null; S.run = null;
  $("#p-title").textContent = "No stop hit picked"; $("#p-sub").textContent = "Pick a day with stop hits, or one from the 2026 test set.";
  $("#chart").innerHTML = ""; $("#risk").innerHTML = ""; $("#results").innerHTML = ""; $("#p-verdict").textContent = ""; $("#p-verdict").className = "verdict";
  $("#steps").hidden = true; $("#steps").innerHTML = ""; $("#run-btn").disabled = true; $("#run-note").innerHTML = "";
}
function showErr(msg) { $("#run-btn").disabled = true; S.touch = null; $("#p-title").textContent = "Could not load that one"; $("#p-sub").textContent = msg; $("#chart").innerHTML = ""; $("#risk").innerHTML = ""; $("#results").innerHTML = ""; $("#p-verdict").textContent = ""; $("#p-verdict").className = "verdict"; }

// ---------- on-chain run ----------
function stopPoll() { if (S.poll) clearTimeout(S.poll); S.poll = null; }
async function startRun() {
  if (S.busy || !S.touch) return;
  S.busy = true; const rb = $("#run-btn"); rb.disabled = true; rb.textContent = "Sending…";
  try {
    const r = await api("/api/run", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ touch: S.touch.id }) });
    watch(r.id, true);
  } catch (e) {
    const st = $("#steps"); st.hidden = false; st.innerHTML = "";
    st.append(step("bad", e.message, null));
    rb.disabled = false; rb.textContent = "Replay it on-chain";
  } finally { S.busy = false; }
}
function step(state, title, ...extra) { return el("li", { class: state }, el("span", { class: "st", "aria-hidden": "true" }), el("div", {}, title, ...extra.filter(Boolean))); }
function txLine(base, h, label) { if (!h) return null; return el("div", { class: "tx" }, (label ? label + " " : ""), link(base + "/tx/" + h, short(h))); }
function runUrl(r) {
  const u = new URLSearchParams({ t: String(S.cur) }); u.set("run", r.run_id ? "c" + r.run_id : r.id);
  return "?" + u.toString();
}
async function watch(rid, fresh) {
  stopPoll();
  let fails = 0;
  const tick = async () => {
    let r; try { r = await api("/api/run/" + rid); fails = 0; }
    catch (e) {
      if (++fails > 3 || /not found|No run/.test(e.message)) { const st = $("#steps"); st.hidden = false; st.innerHTML = ""; st.append(step("bad", e.message)); const rb = $("#run-btn"); rb.disabled = !S.touch; rb.textContent = "Replay it on-chain"; return; }
      S.poll = setTimeout(tick, 3000); return;
    }
    if (r.touch != null && String(r.touch) !== String(S.cur)) { await select(r.touch, true); }
    S.run = r; renderRun(r);
    const want = runUrl(r); if (location.search !== want) history.replaceState({ t: String(S.cur), run: r.run_id ? "c" + r.run_id : r.id }, "", want);
    if (r.state !== "done" && r.state !== "failed") S.poll = setTimeout(tick, 1500);
    else { const rb = $("#run-btn"); rb.disabled = false; rb.textContent = "Replay it again"; }
  };
  $("#run-btn").disabled = true; $("#run-btn").textContent = "Running on-chain…";
  tick();
}
function renderRun(r) {
  const p = S.touch, st = $("#steps"); st.hidden = false; st.innerHTML = ""; st.dataset.state = r.state;
  const n = p.close.length - W, posted = r.bars_posted || 0;
  const nl = document.getElementById("nowline");
  if (r.recorded) st.append(step("ok", "Recorded run from " + new Date(r.created * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC. Every link below is the real transaction."));
  if (r.from_chain) st.append(step("ok", "Run " + r.run_id + ", read back from the chain" + (r.created ? " (" + new Date(r.created * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC)" : "") + ". Every link below is the real transaction."));
  if (r.state === "queued") st.append(step("on", "Waiting in line" + (r.queue ? " behind " + r.queue + " run" + (r.queue > 1 ? "s" : "") + ", 1–3 minutes each" : "") + "…"));
  st.append(step(r.start_tx ? "ok" : (r.state === "starting" ? "on" : ""), "Start the replay on Base Sepolia", txLine(BASESCAN, r.start_tx)));
  const pushes = r.pushes || [];
  st.append(step(posted >= n ? "ok" : (r.state === "replaying" ? "on" : ""), "Post the real 5-second bars: " + posted + " of " + n,
    pushes.length ? txLine(BASESCAN, pushes[pushes.length - 1].tx, "latest") : null));
  const dec = r.decisions || [];
  const ex = r.exits || [], rq = r.requests || [];
  const exp = new Map((p.scores || []).map(([k, s]) => [k, s]));
  const match = dec.filter((d) => exp.get(d.k) === d.score).length;
  const floorGap = !dec.length && rq.length && r.state === "done";
  const decTxt = floorGap ? "The first bar under the stop was already under the floor, so react() sold both without scoring" : dec.length ? "The reactive contract judged " + dec.length + " bar" + (dec.length > 1 ? "s" : "") + " under the stop. " + match + " of " + dec.length + " scores equal this page's preview."
    : "The reactive contract judges every bar under the stop";
  st.append(step(dec.length || floorGap ? "ok" : (posted ? "on" : ""), decTxt, dec.length ? txLine(REACTSCAN, dec[dec.length - 1].tx, "latest score") : null));
  const e1 = ex.find((e) => e.strat === 1), e2 = ex.find((e) => e.strat === 2);
  const q1 = rq.find((e) => e.strat === 1), q2 = rq.find((e) => e.strat === 2);
  const cbs = r.callbacks || [], lat = r.latency || {};
  const c1 = cbs.find((c) => c.strat === 1), c2 = cbs.find((c) => c.strat === 2);
  const fk = (e) => mmss(e.fill_idx - W);
  const latTxt = (s) => lat[s] ? el("div", { class: "lat" }, "Landed " + (lat[s].callback_block - lat[s].origin_block) + " Base blocks (about " + ((lat[s].callback_block - lat[s].origin_block) * 0.2).toFixed(1) + " s) after the bar that set it off.") : null;
  const filled = (c, e) => e && (!c || e.tx !== c.tx) ? txLine(BASESCAN, e.tx, "filled at the next bar") : null;
  st.append(step(e1 ? "ok" : (q1 ? "on" : ""), e1 ? "Plain stop sold at " + money(e1.price) + " (" + fk(e1) + " in), through a Reactive callback" : "Plain stop: sells at the first close under the stop",
    q1 ? txLine(REACTSCAN, q1.tx, "asked") : null, c1 ? txLine(BASESCAN, c1.tx, "callback") : (e1 ? txLine(BASESCAN, e1.tx, "sold") : null), filled(c1, e1), latTxt("1")));
  const wantAi = r.expected && r.expected.ai_k != null;
  let aiTitle, aiState;
  if (e2) { aiTitle = (e2.why === 3 ? "AI stop sold at the floor, " : "AI stop sold, the model said crash, ") + money(e2.price) + " (" + fk(e2) + " in)"; aiState = "ok"; }
  else if (r.state === "done") { aiTitle = wantAi ? "AI stop: no sale arrived within 45 s" : "AI stop held: no bar looked like a crash"; aiState = wantAi ? "bad" : "ok"; }
  else { aiTitle = "AI stop: sells only when the crash risk goes over the line"; aiState = q2 ? "on" : ""; }
  st.append(step(aiState, aiTitle, q2 ? txLine(REACTSCAN, q2.tx, "asked") : null, c2 ? txLine(BASESCAN, c2.tx, "callback") : (e2 ? txLine(BASESCAN, e2.tx, "sold") : null), filled(c2, e2), latTxt("2")));
  if (r.end_tx) st.append(step("ok", "Replay closed", txLine(BASESCAN, r.end_tx)));
  if (r.state === "failed") st.append(step("bad", "The run stopped: " + (r.error || "unknown error")));
  // move the "now" line across the chart while bars are posted
  const svg = document.querySelector("#chart svg");
  if (nl && svg && r.state === "replaying") {
    const x0 = parseFloat(svg.querySelector(".grid line:nth-child(2)").getAttribute("x1")), x1 = parseFloat(svg.querySelector(".grid line:nth-child(4)").getAttribute("x1"));
    const x = x0 + (x1 - x0) * posted / n; nl.setAttribute("x1", x); nl.setAttribute("x2", x); nl.setAttribute("visibility", "visible");
  } else if (nl) nl.setAttribute("visibility", "hidden");
}

// ---------- any day ----------
async function loadDay(sym, date, show = true) {
  const r = await api("/api/day?sym=" + sym + "&date=" + date);
  S.day = r;
  if (show && !r.touches.length) clearPanel();
  if (show) renderList(r.touches.slice().reverse(), $("#day-count"), r.touches.length ? r.touches.length + " stop hit" + (r.touches.length > 1 ? "s" : "") + " on " + date + " (UTC)." + (date < "2026-01-01" ? " This day is from before 2026, when the model was being built, so it is not a fair test." : "") : "No stop hits that day: the price never fell " + dropTxt(sym) + " under its last-hour high. Try a busier day.");
  return r;
}
function setTab(which) {
  const set = which === "set";
  $("#tab-set").setAttribute("aria-selected", set); $("#tab-day").setAttribute("aria-selected", !set);
  $("#pane-set").hidden = !set; $("#pane-day").hidden = set;
  if (set) refreshSet(); else if (S.day) renderList(S.day.touches.slice().reverse(), null); else $("#list").innerHTML = "";
}

// ---------- boot ----------
async function boot() {
  try { S.meta = await api("/api/meta"); }
  catch (e) { $("#proof").textContent = "The server did not answer. Reload in a moment."; return; }
  S.meta.gallery.sort((a, b) => b.t - a.t);
  renderNumbers(S.meta.numbers); renderAddr(S.meta.deployments);
  for (const s of S.meta.symbols) { $("#f-sym").append(el("option", { value: s, text: COIN[s] })); $("#d-sym").append(el("option", { value: s, text: COIN[s] })); }
  const y = new Date(Date.now() - 86400000).toISOString().slice(0, 10);
  $("#d-date").max = y; $("#d-date").value = "2026-11-21"; $("#d-sym").value = "SOLUSDT";
  $("#f-sym").addEventListener("change", refreshSet); $("#f-kind").addEventListener("change", refreshSet);
  $("#tab-set").addEventListener("click", () => setTab("set")); $("#tab-day").addEventListener("click", () => setTab("day"));
  $("#day-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const date = $("#d-date").value, sym = $("#d-sym").value, b = $("#d-go");
    if (!date) { $("#day-count").textContent = "Pick a day first."; $("#list").innerHTML = ""; clearPanel(); return; }
    if (date > $("#d-date").max || date < $("#d-date").min) { $("#list").innerHTML = ""; clearPanel(); $("#day-count").textContent = "Pick a day between 2 Jan 2022 and yesterday."; return; }
    if (b.disabled) return;
    b.disabled = true; b.textContent = "Fetching prices…"; $("#day-count").textContent = "Downloading three days of 1-second Binance price bars and replaying them. Usually 5–30 seconds.";
    $("#list").innerHTML = "";
    try { const r = await loadDay(sym, date); if (r.touches.length) select(r.touches[r.touches.length - 1].id, true); }
    catch (err) { $("#day-count").textContent = err.message; }
    finally { b.disabled = false; b.textContent = "Find stop hits"; }
  });
  $("#run-btn").addEventListener("click", startRun);
  window.addEventListener("popstate", async (e) => { const q = new URLSearchParams(location.search); const t = (e.state && e.state.t) || q.get("t"); if (t) { await openTouch(t); const run = q.get("run"); if (run) watch(run); } });
  let rz; window.addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => { if (S.touch) { drawChart(S.touch); if (S.run) renderRun(S.run); } }, 120); });
  refreshSet();
  const qs = new URLSearchParams(location.search), q = qs.get("t"), run = qs.get("run");
  const first = q || S.meta.gallery[0].id;
  if (!run) history.replaceState({ t: String(first) }, "", "?t=" + encodeURIComponent(first));
  await openTouch(first);
  if (run) watch(run);
}
// Open a stop hit from a link; an Any-day id ("SOL:2026-11-21:3") brings back that day's tab and list.
async function openTouch(id) {
  const s = String(id);
  if (s.includes(":")) {
    const [sym, date] = s.split(":");
    setTab("day"); $("#d-sym").value = sym; $("#d-date").value = date;
    $("#day-count").textContent = "Fetching " + date + " again…";
    try { await loadDay(sym, date); } catch (e) { $("#day-count").textContent = e.message; }
  } else setTab("set");
  await select(id, false);
}
boot();
