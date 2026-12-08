/* Season Planner tab: GW-by-GW board to GW38 with each fixture's chance of
   being played that week. Data: POST /api/v2/planner. Plans: /api/v2/plans,
   with a browser copy as a fallback (Render's disk is wiped on restart). */
(function () {
  "use strict";

  const C = {
    page: "#08163a", panel: "#0c1f4a", head: "#13306b", planned: "#1b3f86", col: "#0a1a40",
    line: "#1d3a78", dark: "#050d24", bevel: "#2a4a8a", gold: "#f2c14e", text: "#e8edf7",
    dim: "#9fb0d6", soft: "#c9d5ef", green: "#7ee2a8", red: "#ff9aa5",
  };
  const STATE = {
    blank: `background:#5a1620;color:#ffd0d5`,
    risk: `background:#5a4310;color:#ffd98a`,
    double: `background:#12452c;color:#a8f0c4`,
    ok: `color:${C.soft}`,
  };
  const CHIPS = [["bench_boost_gw", "Bench Boost"], ["triple_captain_gw", "Triple Captain"],
                 ["wildcard_gw", "Wildcard"], ["free_hit_gw", "Free Hit"]];
  const CHIP_LABEL = { bench_boost: "BB", triple_captain: "TC", wildcard: "WC", free_hit: "FH" };
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  const S = {
    host: null, meta: null, squad: [], data: null, busy: false, error: "", picking: null,
    opts: { free_transfers: 1, bank: null, plan_horizon: 6 },
    plan: { auto: true, moves: {} }, plans: {}, planName: "",
  };

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (tenths) => (tenths == null ? "—" : `£${(tenths / 10).toFixed(1)}m`);
  const pct = (p) => `${Math.round(p * 100)}%`;
  const dl = (iso) => { if (!iso) return ""; const d = new Date(iso); return `${d.getDate()} ${MON[d.getMonth()]} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
  const teamKey = () => String(S.meta?.team_id || "demo");

  // ── Plans: server first, browser copy as fallback ──────────────────────────
  function localPlans() { try { return JSON.parse(localStorage.getItem("fpl_plans_" + teamKey()) || "{}"); } catch (e) { return {}; } }
  function saveLocal(plans) { try { localStorage.setItem("fpl_plans_" + teamKey(), JSON.stringify(plans)); } catch (e) {} }

  async function loadPlans() {
    try {
      const r = await fetch(`/api/v2/plans?team_id=${encodeURIComponent(teamKey())}`);
      if (!r.ok) throw new Error();
      S.plans = { ...localPlans(), ...(await r.json()) };
    } catch (e) { S.plans = localPlans(); }
  }

  async function savePlan() {
    const name = (S.planName || "").trim();
    if (!name) { S.error = "Give the plan a name first."; return render(); }
    if (!S.plans[name] && Object.keys(S.plans).length >= 3) { S.error = "Three plans at most: delete one first."; return render(); }
    const plan = JSON.parse(JSON.stringify(S.plan));
    S.plans[name] = { ...plan, saved_at: new Date().toISOString() };
    saveLocal(S.plans);
    try {
      await fetch("/api/v2/plans", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ team_id: teamKey(), name, plan }) });
    } catch (e) {}
    S.error = ""; render();
  }

  async function deletePlan(name) {
    delete S.plans[name]; saveLocal(S.plans);
    try { await fetch(`/api/v2/plans?team_id=${encodeURIComponent(teamKey())}&name=${encodeURIComponent(name)}`, { method: "DELETE" }); } catch (e) {}
    render();
  }

  function usePlan(name) {
    const p = S.plans[name]; if (!p) return;
    S.plan = { auto: p.auto !== false, moves: p.moves || {} };
    CHIPS.forEach(([k]) => { if (p[k]) S.plan[k] = p[k]; });
    if (p.max_hits != null) S.plan.max_hits = p.max_hits;
    S.planName = name; calculate();
  }

  // ── Server call ────────────────────────────────────────────────────────────
  async function calculate() {
    S.busy = true; S.error = ""; S.picking = null; render();
    const body = { free_transfers: S.opts.free_transfers, plan_horizon: S.opts.plan_horizon, plan: S.plan };
    if (S.opts.bank != null && S.opts.bank !== "") body.bank = Math.round(Number(S.opts.bank) * 10);
    if (S.meta?.team_id) body.team_id = S.meta.team_id; else { body.squad = S.squad; body.bank = body.bank ?? Math.round((S.meta?.bank || 0) * 10); }
    try {
      const r = await fetch("/api/v2/planner", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.statusText);
      S.data = j;
    } catch (e) { S.error = "Could not build the plan: " + e.message; }
    S.busy = false; render();
  }

  // ── Pencilled moves ────────────────────────────────────────────────────────
  function pencil(gw, outId, inId) {
    const g = String(gw);
    const mv = S.plan.moves[g] || { in: [], out: [] };
    if (mv.out.includes(outId)) return;
    mv.out.push(outId); mv.in.push(inId);
    S.plan.moves[g] = mv; calculate();
  }
  function clearPencils(gw) { delete S.plan.moves[String(gw)]; calculate(); }

  // ── Render ─────────────────────────────────────────────────────────────────
  const panel = `background:${C.panel};border:2px solid;border-color:${C.bevel} ${C.dark} ${C.dark} ${C.bevel}`;
  const label = `font-size:11px;color:${C.gold};text-transform:uppercase;letter-spacing:1px`;
  const field = `background:${C.col};color:${C.text};border:1px solid ${C.bevel};font-family:inherit;font-size:12px;padding:4px 6px`;
  const btn = `background:${C.gold};color:#08163a;border:0;font-weight:700;font-family:inherit;font-size:12px;padding:6px 12px;cursor:pointer;min-height:30px`;
  const ghost = `background:none;color:${C.gold};border:1px solid ${C.bevel};font-family:inherit;font-size:11px;padding:3px 8px;cursor:pointer`;

  function stat(title, value) {
    return `<div style="${panel};padding:10px 14px"><div style="${label}">${title}</div><div style="font-size:20px;font-weight:700;margin-top:4px">${value}</div></div>`;
  }

  function controls() {
    const gws = S.data ? S.data.board.map((g) => g.gw) : [];
    const chipSel = ([k, name]) => `<label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">${name}</span>
      <select data-chip="${k}" style="${field}"><option value="">—</option>${gws.map((g) => `<option value="${g}"${String(S.plan[k] || "") === String(g) ? " selected" : ""}>GW${g}</option>`).join("")}</select></label>`;
    const plans = Object.keys(S.plans);
    return `<div style="${panel};padding:10px 14px;display:flex;flex-wrap:wrap;gap:12px 18px;align-items:flex-end">
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Free transfers</span>
        <input data-opt="free_transfers" type="number" min="0" max="5" value="${S.opts.free_transfers}" style="${field};width:60px"></label>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Bank (£m, blank = from FPL)</span>
        <input data-opt="bank" type="number" step="0.1" min="0" value="${S.opts.bank ?? ""}" style="${field};width:90px"></label>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Plan moves for</span>
        <select data-opt="plan_horizon" style="${field}">${[3, 4, 5, 6, 7, 8].map((n) => `<option value="${n}"${n == S.opts.plan_horizon ? " selected" : ""}>${n} GWs</option>`).join("")}</select></label>
      <label style="display:flex;align-items:center;gap:6px;font-size:12px;min-height:30px"><input data-auto type="checkbox"${S.plan.auto ? " checked" : ""}> Auto-fill moves around mine</label>
      ${CHIPS.map(chipSel).join("")}
      <button data-act="calc" style="${btn}">${S.busy ? "Calculating…" : "Recalculate"}</button>
      <div style="flex-basis:100%;height:0"></div>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Plan name</span>
        <input data-planname value="${esc(S.planName)}" maxlength="40" style="${field};width:160px" placeholder="e.g. Wildcard GW19"></label>
      <button data-act="save" style="${btn}">Save plan</button>
      <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">${plans.length ? plans.map((n) => `<span style="display:inline-flex;gap:4px;align-items:center;border:1px solid ${C.bevel};padding:2px 4px">
          <button data-load="${esc(n)}" style="${ghost};border:0">${esc(n)}</button><button data-del="${esc(n)}" aria-label="Delete plan ${esc(n)}" style="${ghost};border:0;color:${C.red}">✕</button></span>`).join("")
        : `<span style="font-size:11px;color:${C.dim}">No saved plans yet (up to 3)</span>`}</div>
    </div>`;
  }

  function fixtureLabel(fx) {
    if (!fx.length) return "BLANK";
    return fx.map((f) => (f.home ? f.opp : f.opp.toLowerCase()) + (f.p < 0.999 ? " " + pct(f.p) : "")).join(" + ");
  }

  function playerRow(g, p, i) {
    const picking = S.picking && S.picking.gw === g.gw && S.picking.id === p.id;
    const clickable = g.planned && g.chip !== "free_hit";
    let pick = "";
    if (picking) {
      const owned = new Set(g.players.map((x) => x.id));
      const opts = S.data.players.filter((x) => x.pos === p.pos[0] && !owned.has(x.id)).sort((a, b) => b.price - a.price);
      pick = `<select data-replace="${g.gw}:${p.id}" style="${field};width:100%;margin-top:3px"><option value="">Replace with…</option>
        ${opts.map((x) => `<option value="${x.id}">${esc(x.name)} · ${esc(S.data.teams[x.team])} · ${money(x.price)}</option>`).join("")}</select>`;
    }
    const nameColor = p.bought ? `color:${C.green};font-weight:700` : `color:${C.text}`;
    return `<div style="padding:3px 8px;font-size:11px;border-bottom:1px solid #12285a;${p.xi ? "" : "opacity:.55;"}${i === 11 ? `border-top:2px solid ${C.bevel};` : ""}">
      <div style="display:flex;justify-content:space-between;gap:4px">
        ${clickable ? `<button data-pick="${g.gw}:${p.id}" title="Pencil a move" style="background:none;border:0;padding:0;font:inherit;cursor:pointer;text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;${nameColor}">${p.pos[0]} ${esc(p.name)}${p.captain ? " (C)" : ""}</button>`
          : `<span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;${nameColor}">${p.pos[0]} ${esc(p.name)}${p.captain ? " (C)" : ""}</span>`}
        <span style="color:#fff;font-weight:700">${p.xpts.toFixed(1)}</span></div>
      <div style="margin-top:1px;padding:0 3px;display:inline-block;${STATE[p.state]}">${esc(fixtureLabel(p.fixtures))}</div>${pick}</div>`;
  }

  function column(g) {
    const c = g.counts, flags = [c.double && `${c.double} double`, c.blank && `${c.blank} blank`, c.risk && `${c.risk} may move`].filter(Boolean);
    const pencilled = S.plan.moves[String(g.gw)];
    const moves = g.in.length
      ? `<div style="color:${C.green}">In: ${g.in.map((m) => esc(m.name)).join(" / ")}</div><div style="color:${C.red}">Out: ${g.out.map((m) => esc(m.name)).join(" / ")}</div>`
      : `<div style="color:${C.dim}">${g.planned ? "No moves" : "Squad carried forward"}</div>`;
    const ftb = g.planned ? `FT ${g.free_transfers} · Bank ${money(g.bank)}${g.hits ? ` · −${4 * g.hits} hit` : ""}` : "";
    return `<div style="width:168px;background:${C.col};border:1px solid ${C.dark};display:flex;flex-direction:column">
      <div style="padding:6px 8px;border-bottom:1px solid ${C.dark};background:${g.planned ? C.planned : C.head}">
        <div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:15px;font-weight:700">GW${g.gw}${g.chip ? ` <span style="background:${C.gold};color:#08163a;padding:0 4px;font-size:11px">${CHIP_LABEL[g.chip]}</span>` : ""}</span>
          <span style="font-size:11px;color:${C.soft}">${dl(g.deadline)}</span></div>
        <div style="font-size:11px;margin-top:3px;color:${flags.length ? "#ffd98a" : C.dim}">${flags.join(" · ") || "All fixed"}</div></div>
      <div style="padding:6px 8px;border-bottom:1px solid ${C.line};min-height:46px;font-size:11px">${moves}
        ${ftb ? `<div style="color:${C.dim};margin-top:2px">${ftb}</div>` : ""}
        ${pencilled ? `<button data-clear="${g.gw}" style="${ghost};margin-top:4px">Clear my moves</button>` : ""}
        ${g.warnings.length ? `<div style="color:#ffd98a;margin-top:2px">⚠ ${g.warnings.map(esc).join("; ")}</div>` : ""}</div>
      <div style="padding:6px 8px;border-bottom:1px solid ${C.line};display:flex;justify-content:space-between;align-items:baseline">
        <span style="${label}">XI xPts</span><span style="font-size:18px;font-weight:700;color:#fff">${g.xi_xpts.toFixed(1)}</span></div>
      ${g.players.map((p, i) => playerRow(g, p, i)).join("")}</div>`;
  }

  function changes() {
    const ms = S.data.moves;
    return `<div style="${panel};flex:1 1 300px">
      <h3 style="margin:0;padding:8px 12px;background:${C.head};border-bottom:1px solid ${C.dark};${label};font-size:13px">Fixture changes</h3>
      ${ms.length ? ms.map((m) => `<div style="padding:10px 12px;border-bottom:1px solid ${C.line};display:flex;flex-direction:column;gap:3px">
        <div style="display:flex;justify-content:space-between;gap:8px"><span style="font-weight:700">${esc(m.home)} v ${esc(m.away)}</span>
          <span style="font-weight:700;padding:0 6px;${m.p >= 0.999 ? STATE.blank : STATE.risk}">${pct(m.p)}</span></div>
        <div style="color:${C.soft}">${m.from ? "GW" + m.from : "No GW"} → ${m.to ? "GW" + m.to : "not placed yet"}</div>
        <div style="font-size:11px;color:${C.dim}">${esc(m.reason.charAt(0).toUpperCase() + m.reason.slice(1))}</div></div>`).join("")
        : `<div style="padding:10px 12px;color:${C.dim}">No fixtures expected to move.</div>`}
      <div style="padding:10px 12px;font-size:11px;color:${C.dim}">% = chance the fixture moves. Cup feed: ${esc(S.data.feed.source || "not loaded")}${S.data.feed.fetched_at ? ", fetched " + dl(S.data.feed.fetched_at) : ""}.
        <button data-act="refresh" style="${ghost};margin-left:4px">Refresh fixtures</button></div></div>`;
  }

  function render() {
    if (!S.host) return;
    const d = S.data;
    let html = `<div style="background:${C.page};color:${C.text};font-family:Tahoma,Verdana,sans-serif;font-size:13px;margin:-4px;padding:12px;display:flex;flex-direction:column;gap:12px">`;
    html += controls();
    if (S.error) html += `<div role="alert" style="${panel};padding:10px 14px;color:#ffd0d5">${esc(S.error)}</div>`;
    if (!d) {
      html += `<div style="${panel};padding:24px;color:${C.dim}">${S.busy ? "Building your season plan… the first load fetches every player's history, so it can take a minute." : "Press Recalculate to build the plan."}</div></div>`;
      S.host.innerHTML = html; return;
    }
    const first = d.board[0];
    const nMoves = d.board.reduce((n, g) => n + g.in.length, 0);
    html += `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px">
      ${stat("Next deadline", `GW${first.gw} · ${dl(first.deadline)}`)}
      ${stat("Free transfers · bank", `${first.free_transfers} · ${money(first.bank)}`)}
      ${stat(`Planned moves (next ${d.plan_horizon} GWs)`, nMoves)}
      ${stat("Fixtures that may move", d.moves.length)}</div>`;
    html += `<div style="display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start">
      <div style="${panel};flex:999 1 560px;min-width:0">
        <div style="display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;justify-content:space-between;padding:8px 12px;background:${C.head};border-bottom:1px solid ${C.dark}">
          <h3 style="margin:0;${label};font-size:13px">Gameweek board</h3>
          <div style="display:flex;flex-wrap:wrap;gap:6px 12px;font-size:11px">
            <span style="${STATE.double};padding:2px 6px">Double</span><span style="${STATE.risk};padding:2px 6px">May move (% = chance it is played this GW)</span>
            <span style="${STATE.blank};padding:2px 6px">Blank</span><span style="color:${C.green}">Green name = bought this GW</span></div></div>
        <div style="overflow-x:auto"><div style="display:flex;gap:2px;padding:8px;width:max-content">${d.board.map(column).join("")}</div></div>
        <div style="padding:8px 12px;font-size:11px;color:${C.dim};border-top:1px solid ${C.dark}">Fixtures: CAPS = home, lower case = away. xPts already weights each fixture by its chance of being played that GW.
          Click a player in a planned GW to pencil a move. Bench rows are dimmed; (C) = captain, counted twice in XI xPts.</div></div>
      ${changes()}</div></div>`;
    S.host.innerHTML = html;
  }

  // ── Events (one delegated listener) ────────────────────────────────────────
  function onEvent(e) {
    const t = e.target;
    if (e.type === "click") {
      const b = t.closest("button"); if (!b) return;
      if (b.dataset.act === "calc") return calculate();
      if (b.dataset.act === "save") return savePlan();
      if (b.dataset.act === "refresh") return fetch("/api/v2/refresh_fixtures", { method: "POST" }).then(calculate, calculate);
      if (b.dataset.load) return usePlan(b.dataset.load);
      if (b.dataset.del) return deletePlan(b.dataset.del);
      if (b.dataset.clear) return clearPencils(b.dataset.clear);
      if (b.dataset.pick) { const [gw, id] = b.dataset.pick.split(":").map(Number);
        S.picking = S.picking && S.picking.id === id && S.picking.gw === gw ? null : { gw, id }; return render(); }
    }
    if (e.type === "change") {
      if (t.dataset.opt) { S.opts[t.dataset.opt] = t.dataset.opt === "bank" ? (t.value === "" ? null : t.value) : Number(t.value); return; }
      if (t.dataset.chip !== undefined) { if (t.value) S.plan[t.dataset.chip] = Number(t.value); else delete S.plan[t.dataset.chip]; return; }
      if (t.dataset.auto !== undefined) { S.plan.auto = t.checked; return; }
      if (t.dataset.replace && t.value) { const [gw, out] = t.dataset.replace.split(":").map(Number); return pencil(gw, out, Number(t.value)); }
    }
    if (e.type === "input" && t.dataset.planname !== undefined) S.planName = t.value;
  }

  window.SeasonPlanner = {
    mount(host, meta, squadIds) {
      if (!host) return;
      if (S.host !== host) ["click", "change", "input"].forEach((ev) => host.addEventListener(ev, onEvent));
      S.host = host; S.meta = meta || {}; S.squad = squadIds || []; S.data = null; S.error = "";
      S.opts.free_transfers = Number(meta?.free_transfers) || 1;
      S.plan = { auto: true, moves: {} };
      loadPlans().then(render);
      render();
    },
    open() { if (S.host && S.meta && !S.data && !S.busy) calculate(); },
  };
})();
