/* Rebuilt views on the new core (/api/v2): My Team, Players, Fixtures,
   Squad Builder, Model Check. Every number comes from the server; this file
   only renders it. Season Planner lives in planner.js. */
(function () {
  "use strict";

  const C = {
    page: "#08163a", panel: "#0c1f4a", head: "#13306b", col: "#0a1a40", line: "#1d3a78",
    dark: "#050d24", bevel: "#2a4a8a", gold: "#f2c14e", text: "#e8edf7", dim: "#9fb0d6",
    soft: "#c9d5ef", green: "#7ee2a8", red: "#ff9aa5",
  };
  const TAG = {
    blank: "background:#5a1620;color:#ffd0d5", risk: "background:#5a4310;color:#ffd98a",
    double: "background:#12452c;color:#a8f0c4", injured: "background:#5a1620;color:#ffd0d5",
  };
  const panel = `background:${C.panel};border:2px solid;border-color:${C.bevel} ${C.dark} ${C.dark} ${C.bevel}`;
  const label = `font-size:11px;color:${C.gold};text-transform:uppercase;letter-spacing:1px`;
  const field = `background:${C.col};color:${C.text};border:1px solid ${C.bevel};font-family:inherit;font-size:12px;padding:4px 6px`;
  const btn = `background:${C.gold};color:#08163a;border:0;font-weight:700;font-family:inherit;font-size:12px;padding:6px 12px;cursor:pointer;min-height:30px`;
  const ghost = `background:none;color:${C.gold};border:1px solid ${C.bevel};font-family:inherit;font-size:11px;padding:3px 8px;cursor:pointer`;
  const th = `text-align:left;padding:6px 8px;${label};background:${C.head};position:sticky;top:0;white-space:nowrap`;
  const td = `padding:5px 8px;border-bottom:1px solid ${C.line};white-space:nowrap`;
  const COMPONENTS = [["appearance", "Appearance"], ["goals", "Goals"], ["assists", "Assists"], ["clean_sheet", "Clean sheet"],
                      ["conceded", "Conceded"], ["defcon", "Def. contributions"], ["saves", "Saves"], ["bonus", "Bonus"]];

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (t) => (t == null ? "—" : `£${(t / 10).toFixed(1)}m`);
  const pct = (p) => `${Math.round(p * 100)}%`;
  const f1 = (x) => (x == null ? "—" : Number(x).toFixed(1));
  const el = (id) => document.getElementById(id);
  const wrap = (inner) => `<div style="background:${C.page};color:${C.text};font-family:Tahoma,Verdana,sans-serif;font-size:13px;margin:-4px;padding:12px;display:flex;flex-direction:column;gap:12px">${inner}</div>`;
  const box = (title, inner, extra = "") => `<div style="${panel};${extra}"><h3 style="margin:0;padding:8px 12px;background:${C.head};border-bottom:1px solid ${C.dark};${label};font-size:13px">${title}</h3>${inner}</div>`;
  const stat = (t, v) => `<div style="${panel};padding:10px 14px"><div style="${label}">${t}</div><div style="font-size:20px;font-weight:700;margin-top:4px">${v}</div></div>`;
  const note = (t) => `<div style="${panel};padding:16px;color:${C.dim}">${t}</div>`;
  const fixLabel = (fx) => fx.length ? fx.map((f) => (f.home ? f.opp : f.opp.toLowerCase()) + (f.p < 0.999 ? " " + pct(f.p) : "")).join(" + ") : "BLANK";

  const S = { meta: null, squad: [], cache: {}, busy: {}, ui: {
    players: { pos: "ALL", sort: "x1", q: "", maxPrice: "" },
    fixtures: { view: "attack", n: 6 },
    builder: { mode: "wildcard", budget: "", bank: 0, horizon: "", max_per_club: 3, options: 1, fromTeam: false,
               locks: [], bans: [], band_pos: "", band_min: "", band_count: 1 },
    myteam: { open: null },
  } };

  function ctxBody() {
    return S.meta && S.meta.team_id ? { team_id: S.meta.team_id }
      : { squad: S.squad, bank: Math.round((S.meta?.bank || 0) * 10) };
  }
  async function getJSON(url, opts) {
    const r = await fetch(url, opts);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || r.statusText);
    return j;
  }
  const post = (url, body) => getJSON(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  async function load(key, fn) {
    if (S.cache[key] || S.busy[key]) return;
    S.busy[key] = true; render(key);
    try { S.cache[key] = await fn(); } catch (e) { S.cache[key] = { error: e.message }; }
    S.busy[key] = false; render(key);
  }
  function oldFlags() { try { return Object.fromEntries((_state.all_players || []).map((p) => [p.id, p.flag])); } catch (e) { return {}; } }

  // ── My Team ────────────────────────────────────────────────────────────────
  function myTeam() {
    const d = S.cache.myteam;
    if (!d) return note(S.busy.myteam ? "Working out next gameweek…" : "Loading…");
    if (d.error) return note("Could not load: " + esc(d.error));
    const ui = S.ui.myteam;
    const card = (p) => {
      const inj = p.chance != null && p.chance < 100;
      const alerts = p.alerts.slice(0, 3).map((a) => `<span style="${a.kind === "blank" ? TAG.blank : TAG.double};padding:0 4px;font-size:10px">GW${a.gw} ${a.kind} ${pct(a.p)}</span>`).join(" ");
      const open = ui.open === p.id;
      const comps = open && p.next.length ? `<div style="margin-top:6px;border-top:1px solid ${C.line};padding-top:4px">${p.next.map((f) =>
          `<div style="color:${C.soft}">${esc(fixLabel([f]))}: ${f1(f.xpts)}</div>` + COMPONENTS.filter(([k]) => Math.abs(f.components[k] || 0) >= 0.05)
          .map(([k, n]) => `<div style="display:flex;justify-content:space-between;color:${C.dim}"><span>${n}</span><span>${(f.components[k]).toFixed(2)}</span></div>`).join("")).join("")}</div>` : "";
      return `<button data-mt="${p.id}" aria-expanded="${open}" style="${panel};width:150px;text-align:left;padding:8px;color:${C.text};font-family:inherit;font-size:11px;cursor:pointer;${p.xi ? "" : "opacity:.7"}">
        <div style="display:flex;justify-content:space-between;gap:4px"><strong style="font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(p.name)}${p.captain ? " (C)" : ""}</strong><span style="font-weight:700;font-size:14px">${f1(p.xpts_next)}</span></div>
        <div style="color:${C.dim}">${esc(p.team_name)} · ${p.pos} · ${money(p.price)}</div>
        <div style="margin-top:2px;${p.next.length ? (p.next.some((f) => f.p < 0.999) ? TAG.risk : p.next.length > 1 ? TAG.double : `color:${C.soft}`) : TAG.blank};display:inline-block;padding:0 3px">${esc(fixLabel(p.next))}</div>
        ${inj ? `<div style="${TAG.injured};padding:0 3px;margin-top:2px">${p.chance}% · ${esc(p.news).slice(0, 40)}</div>` : ""}
        ${alerts ? `<div style="margin-top:3px;display:flex;flex-wrap:wrap;gap:2px">${alerts}</div>` : ""}
        <div style="color:${C.dim};margin-top:2px">Next 6: ${f1(p.xpts_6)}</div>${comps}</button>`;
    };
    const line = (pos) => `<div style="display:flex;flex-wrap:wrap;gap:8px;justify-content:center">${d.players.filter((p) => p.xi && p.pos === pos).map(card).join("")}</div>`;
    return wrap(`<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px">
        ${stat(`GW${d.gw} XI xPts (captain ×2)`, f1(d.xi_xpts))}${stat("Bench xPts", f1(d.bench_xpts))}
        ${stat("Captain", d.captains[0] ? `${esc(d.captains[0].name)} · ${f1(d.captains[0].xpts)}` : "—")}${stat("Bank", money(d.bank))}</div>
      <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start">
        ${box(`Best XI for GW${d.gw}`, `<div style="padding:12px;display:flex;flex-direction:column;gap:10px;background:linear-gradient(#0d2a1a,#0d2a1a)">
            ${["GKP", "DEF", "MID", "FWD"].map(line).join("")}</div>
            <div style="padding:8px 12px;border-top:1px solid ${C.dark}"><div style="${label};margin-bottom:6px">Bench</div>
            <div style="display:flex;flex-wrap:wrap;gap:8px">${d.players.filter((p) => !p.xi).map(card).join("")}</div></div>
            <div style="padding:8px 12px;font-size:11px;color:${C.dim}">Click a player for the points breakdown. xPts weights each fixture by its chance of being played this GW.</div>`, "flex:999 1 640px;min-width:0")}
        ${box("Captain options", `<table style="width:100%;border-collapse:collapse">${d.captains.map((c, i) =>
            `<tr><td style="${td}">${i + 1}</td><td style="${td}">${esc(c.name)}</td><td style="${td};text-align:right;font-weight:700">${f1(c.xpts)}</td></tr>`).join("")}</table>`, "flex:1 1 260px")}
      </div>`);
  }

  // ── Players ────────────────────────────────────────────────────────────────
  function players() {
    const d = S.cache.players;
    if (!d) return note(S.busy.players ? "Calculating expected points for every player…" : "Loading…");
    if (d.error) return note("Could not load: " + esc(d.error));
    const ui = S.ui.players, flags = oldFlags();
    const gws = d.gws, sum = (p, n) => gws.slice(0, n).reduce((s, g) => s + (p.xpts[g] || 0), 0);
    let rows = d.players.map((p) => ({ ...p, x1: p.xpts[gws[0]] || 0, x3: sum(p, 3), x6: sum(p, 6), p60: p.minutes.p60, flag: flags[p.id] }));
    if (ui.pos !== "ALL") rows = rows.filter((p) => p.pos === ui.pos);
    if (ui.maxPrice) rows = rows.filter((p) => p.price <= Number(ui.maxPrice) * 10);
    if (ui.q) { const q = ui.q.toLowerCase(); rows = rows.filter((p) => p.name.toLowerCase().includes(q) || p.team_name.toLowerCase().includes(q)); }
    const key = ui.sort;
    rows.sort((a, b) => (key === "name" ? a.name.localeCompare(b.name) : (b[key] ?? 0) - (a[key] ?? 0)));
    const head = [["name", "Player"], ["team_name", "Club"], ["pos", "Pos"], ["price", "Price"], ["ownership", "Own %"],
                  ["x1", `xPts GW${gws[0]}`], ["x3", "Next 3"], ["x6", "Next 6"], ["p60", "P(60+ mins)"], ["xg", "xG/90"], ["xa", "xA/90"], ["flag", "Flag"]];
    const sortable = new Set(["name", "price", "ownership", "x1", "x3", "x6", "p60"]);
    return wrap(`<div style="${panel};padding:10px 14px;display:flex;flex-wrap:wrap;gap:10px 16px;align-items:flex-end">
        <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Position</span><select data-pl="pos" style="${field}">${["ALL", "GKP", "DEF", "MID", "FWD"].map((p) => `<option${p === ui.pos ? " selected" : ""}>${p}</option>`).join("")}</select></label>
        <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Max price (£m)</span><input data-pl="maxPrice" type="number" step="0.5" value="${esc(ui.maxPrice)}" style="${field};width:80px"></label>
        <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Search</span><input data-pl="q" value="${esc(ui.q)}" placeholder="Name or club" style="${field};width:160px"></label>
        <span style="font-size:11px;color:${C.dim}">${rows.length} players · click a column to sort</span></div>
      ${box("Players", `<div style="overflow:auto;max-height:70vh"><table style="width:100%;border-collapse:collapse;font-size:12px">
        <thead><tr>${head.map(([k, n]) => sortable.has(k) ? `<th style="${th}"><button data-sort="${k}" style="background:none;border:0;padding:0;font:inherit;color:inherit;cursor:pointer;text-transform:inherit;letter-spacing:inherit">${n}${ui.sort === k ? " ▾" : ""}</button></th>` : `<th style="${th}">${n}</th>`).join("")}</tr></thead>
        <tbody>${rows.slice(0, 300).map((p) => `<tr>
          <td style="${td}">${esc(p.name)}${p.chance != null && p.chance < 100 ? ` <span style="${TAG.injured};padding:0 3px;font-size:10px">${p.chance}%</span>` : ""}</td>
          <td style="${td}">${esc(p.team_name)}</td><td style="${td}">${p.pos}</td><td style="${td}">${money(p.price)}</td><td style="${td}">${p.ownership.toFixed(1)}</td>
          <td style="${td};font-weight:700">${f1(p.x1)}</td><td style="${td}">${f1(p.x3)}</td><td style="${td}">${f1(p.x6)}</td>
          <td style="${td}">${pct(p.p60)}</td><td style="${td}">${p.rates.expected_goals.toFixed(2)}</td><td style="${td}">${p.rates.expected_assists.toFixed(2)}</td>
          <td style="${td}">${p.flag && p.flag.tier ? `<span title="${esc(p.flag.label || "")}" style="${TAG.risk};padding:0 4px">${esc(p.flag.tier)}</span>` : ""}</td></tr>`).join("")}</tbody></table></div>
        <div style="padding:8px 12px;font-size:11px;color:${C.dim}">xG/90 and xA/90 are per-90 rates pulled towards the position average until a player has enough minutes. P(60+ mins) is from his team's last 6 matches and his chance of playing. Flag = DUE/HOT from the existing flags. Top 300 shown.</div>`)}`);
  }

  // ── Fixtures ───────────────────────────────────────────────────────────────
  function fixtures() {
    const d = S.cache.fixtures;
    if (!d) return note(S.busy.fixtures ? "Building the fixture ticker…" : "Loading…");
    if (d.error) return note("Could not load: " + esc(d.error));
    const ui = S.ui.fixtures, gws = d.gws.slice(0, ui.n), att = ui.view === "attack";
    const score = (club) => gws.reduce((s, g) => s + (d.ticker[club][g] || []).reduce((a, f) => a + f.p * (att ? f.xg_for : f.cs), 0), 0);
    const clubs = Object.keys(d.ticker).sort((a, b) => score(b) - score(a));
    const shade = (v) => { // attack: xG 0.6-2.4, defence: CS 5%-55%
      const t = att ? Math.max(0, Math.min(1, (v - 0.6) / 1.8)) : Math.max(0, Math.min(1, (v - 0.05) / 0.5));
      return `background:rgba(126,226,168,${(0.08 + 0.55 * t).toFixed(2)})`;
    };
    const cell = (club, g) => {
      const fx = d.ticker[club][g] || [];
      if (!fx.length) return `<td style="${td};${TAG.blank}">BLANK</td>`;
      return `<td style="${td};${fx.length > 1 ? "outline:2px solid #a8f0c4;outline-offset:-2px;" : ""}">${fx.map((f) =>
        `<div style="${f.p < 0.999 ? TAG.risk : shade(att ? f.xg_for : f.cs)};padding:1px 4px;margin:1px 0">${f.home ? f.opp : f.opp.toLowerCase()} ${att ? f.xg_for.toFixed(1) : pct(f.cs)}${f.p < 0.999 ? ` · ${pct(f.p)}` : ""}</div>`).join("")}</td>`;
    };
    return wrap(`<div style="${panel};padding:10px 14px;display:flex;flex-wrap:wrap;gap:10px 16px;align-items:flex-end">
        <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Show</span><select data-fx="view" style="${field}">
          <option value="attack"${att ? " selected" : ""}>Attack: expected goals for</option><option value="defence"${att ? "" : " selected"}>Defence: clean-sheet chance</option></select></label>
        <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Gameweeks</span><select data-fx="n" style="${field}">${[3, 4, 5, 6].map((n) => `<option${n === ui.n ? " selected" : ""}>${n}</option>`).join("")}</select></label>
        <span style="font-size:11px;color:${C.dim}">Sorted best run first. Amber = may move (% = chance it is played that GW); outlined = double.</span></div>
      <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start">
      ${box("Fixture ticker", `<div style="overflow:auto"><table style="border-collapse:collapse;font-size:12px;width:100%">
        <thead><tr><th style="${th}">Club</th>${gws.map((g) => `<th style="${th}">GW${g}</th>`).join("")}<th style="${th}">${att ? "xG total" : "CS total"}</th></tr></thead>
        <tbody>${clubs.map((c) => `<tr><td style="${td};font-weight:700" title="${esc(d.names[c])}">${esc(c)}</td>${gws.map((g) => cell(c, g)).join("")}<td style="${td};font-weight:700">${att ? score(c).toFixed(1) : score(c).toFixed(2)}</td></tr>`).join("")}</tbody></table></div>
        <div style="padding:8px 12px;font-size:11px;color:${C.dim}">Expected goals use each club's xG and xGC per match this season, adjusted for home and away. Clean-sheet chance = P(opponent scores 0). Totals weight each fixture by its chance of being played.</div>`, "flex:999 1 640px;min-width:0")}
      ${box("Fixture changes", d.moves.length ? d.moves.map((m) => `<div style="padding:8px 12px;border-bottom:1px solid ${C.line}">
          <div style="display:flex;justify-content:space-between"><strong>${esc(m.home)} v ${esc(m.away)}</strong><span style="${m.p >= 0.999 ? TAG.blank : TAG.risk};padding:0 6px;font-weight:700">${pct(m.p)}</span></div>
          <div style="color:${C.soft}">${m.from ? "GW" + m.from : "No GW"} → ${m.to ? "GW" + m.to : "not placed yet"}</div><div style="font-size:11px;color:${C.dim}">${esc(m.reason)}</div></div>`).join("")
          : `<div style="padding:10px 12px;color:${C.dim}">No fixtures expected to move.</div>`, "flex:1 1 280px")}</div>`);
  }

  // ── Squad Builder ──────────────────────────────────────────────────────────
  function builder() {
    const ui = S.ui.builder, res = S.cache.builder, plist = S.cache.players && !S.cache.players.error ? S.cache.players.players : [];
    const byId = Object.fromEntries(plist.map((p) => [p.id, p]));
    const chips = (ids, kind) => ids.map((id) => `<span style="border:1px solid ${C.bevel};padding:1px 4px;font-size:11px">${esc(byId[id]?.name || id)} <button data-rm="${kind}:${id}" aria-label="Remove" style="${ghost};border:0;padding:0 2px;color:${C.red}">✕</button></span>`).join(" ");
    const picker = (kind) => `<input list="v2-players" data-add="${kind}" placeholder="Type a name, pick, press Enter" style="${field};width:200px">`;
    const form = `<div style="${panel};padding:10px 14px;display:flex;flex-wrap:wrap;gap:10px 16px;align-items:flex-end">
      <datalist id="v2-players">${plist.map((p) => `<option value="${esc(p.name)} · ${esc(p.team_name)} · ${p.pos}"></option>`).join("")}</datalist>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Mode</span><select data-sb="mode" style="${field}">
        ${[["wildcard", "Wildcard"], ["freehit", "Free Hit"], ["transfers", "Transfers (my team)"], ["preseason", "Pre-season"]].map(([v, n]) => `<option value="${v}"${ui.mode === v ? " selected" : ""}>${n}</option>`).join("")}</select></label>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Budget £m (blank = my squad + bank)</span><input data-sb="budget" type="number" step="0.1" value="${esc(ui.budget)}" style="${field};width:90px"></label>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Leave in bank £m</span><input data-sb="bank" type="number" step="0.1" value="${esc(ui.bank)}" style="${field};width:70px"></label>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">GWs (blank = preset)</span><input data-sb="horizon" type="number" min="1" max="8" value="${esc(ui.horizon)}" style="${field};width:60px"></label>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Max per club</span><input data-sb="max_per_club" type="number" min="1" max="3" value="${ui.max_per_club}" style="${field};width:50px"></label>
      <label style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Options</span><select data-sb="options" style="${field}">${[1, 2, 3].map((n) => `<option${n == ui.options ? " selected" : ""}>${n}</option>`).join("")}</select></label>
      <label style="display:flex;align-items:center;gap:6px;font-size:12px;min-height:30px"><input data-sb-from type="checkbox"${ui.fromTeam || ui.mode === "transfers" ? " checked" : ""}${ui.mode === "transfers" ? " disabled" : ""}> Start from my team</label>
      <div style="flex-basis:100%;height:0"></div>
      <div style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Must include</span>${picker("locks")}<div>${chips(ui.locks, "locks")}</div></div>
      <div style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Never pick</span>${picker("bans")}<div>${chips(ui.bans, "bans")}</div></div>
      <div style="display:flex;flex-direction:column;gap:2px"><span style="${label}">Price band (optional)</span><div style="display:flex;gap:4px;align-items:center;font-size:12px">
        at least <input data-sb="band_count" type="number" min="1" max="5" value="${ui.band_count}" style="${field};width:44px">
        <select data-sb="band_pos" style="${field}"><option value="">—</option>${["GKP", "DEF", "MID", "FWD"].map((p) => `<option${ui.band_pos === p ? " selected" : ""}>${p}</option>`).join("")}</select>
        over £<input data-sb="band_min" type="number" step="0.5" value="${esc(ui.band_min)}" style="${field};width:60px">m</div></div>
      <button data-act="build" style="${btn}">${S.busy.builder ? "Solving…" : "Build squad"}</button></div>`;
    let out = "";
    if (res && res.error) out = note("Could not build: " + esc(res.error));
    else if (res) out = res.options.map((o, k) => {
      const first = o.plan[0], gws = res.gws;
      const xpOf = (id, g) => (byId[id]?.xpts?.[g] ?? 0);
      const rows = ["GKP", "DEF", "MID", "FWD"].map((pos) => first.squad.filter((id) => byId[id]?.pos === pos)
        .sort((a, b) => xpOf(b, gws[0]) - xpOf(a, gws[0])).map((id) => `<tr>
          <td style="${td}">${pos}</td><td style="${td};${(first.in || []).includes(id) ? `color:${C.green};font-weight:700` : ""}">${esc(first.names[id] || byId[id]?.name || id)}${first.captain === id ? " (C)" : ""}</td>
          <td style="${td}">${esc(byId[id]?.team_name || "")}</td><td style="${td}">${money(byId[id]?.price)}</td>
          ${gws.map((g) => `<td style="${td};${o.plan.find((s) => s.gw === g)?.xi.includes(id) ? "font-weight:700" : `color:${C.dim}`}">${f1(xpOf(id, g))}</td>`).join("")}</tr>`).join("")).join("");
      const moves = o.plan.filter((s) => (s.in || []).length).map((s) => `GW${s.gw}: in ${s.in.map((i) => esc(s.names[i] || byId[i]?.name || i)).join(", ")} · out ${s.out.map((i) => esc(s.names[i] || byId[i]?.name || i)).join(", ")}${s.hits ? ` (−${4 * s.hits})` : ""}`).join("<br>");
      return box(`Option ${k + 1} · value ${f1(o.value)} · ${first.cost != null ? "cost " + money(first.cost) + " · bank " + money(first.bank) : "bank " + money(first.bank)}`,
        `${moves ? `<div style="padding:8px 12px;font-size:12px;border-bottom:1px solid ${C.line}">${moves}</div>` : ""}
        <div style="overflow:auto"><table style="border-collapse:collapse;font-size:12px;width:100%"><thead><tr><th style="${th}">Pos</th><th style="${th}">Player</th><th style="${th}">Club</th><th style="${th}">Price</th>${gws.map((g) => `<th style="${th}">GW${g}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>
        <div style="padding:8px 12px;font-size:11px;color:${C.dim}">Bold = in that GW's XI. Value = discounted squad xPts over the horizon minus hits. Captain per GW: ${o.plan.map((s) => `GW${s.gw} ${esc(s.names[s.captain] || byId[s.captain]?.name || "")}`).join(", ")}.</div>`);
    }).join("");
    return wrap(form + out);
  }
  async function runBuilder() {
    const ui = S.ui.builder, body = { mode: ui.mode, options: Number(ui.options), max_per_club: Number(ui.max_per_club),
      leave_in_bank: Math.round(Number(ui.bank || 0) * 10), locks: ui.locks, bans: ui.bans };
    if (ui.budget !== "") body.budget = Math.round(Number(ui.budget) * 10);
    if (ui.horizon !== "") body.horizon = Number(ui.horizon);
    if (ui.band_pos && ui.band_min !== "") body.price_bands = [{ pos: ui.band_pos, min_price: Math.round(Number(ui.band_min) * 10), min_count: Number(ui.band_count) || 1 }];
    if (ui.fromTeam || ui.mode === "transfers") {
      if (S.meta?.team_id) body.team_id = S.meta.team_id; else body.squad = S.squad;
      if (ui.mode === "transfers") body.free_transfers = Number(S.meta?.free_transfers) || 1;
    }
    S.busy.builder = true; S.cache.builder = null; render("builder");
    try { S.cache.builder = await post("/api/v2/optimise", body); } catch (e) { S.cache.builder = { error: e.message }; }
    S.busy.builder = false; render("builder");
  }

  // ── Model Check ────────────────────────────────────────────────────────────
  function modelCheck() {
    const d = S.cache.modelcheck;
    const run = `<button data-act="replay" style="${btn}">${S.busy.replay ? "Replaying…" : "Run replay (last 10 GWs)"}</button>`;
    if (!d) return wrap(note(S.busy.modelcheck ? "Loading…" : "Loading…"));
    if (d.error) return wrap(note("Could not load: " + esc(d.error)) + run);
    if (!d.summary) return wrap(note("No replay has been run yet. It predicts each past gameweek using only data from before it, then compares with what players actually scored. It takes about a minute.") + `<div>${run}</div>`);
    const methods = Object.keys(d.summary).sort((a, b) => (d.summary[b].pearson ?? -9) - (d.summary[a].pearson ?? -9));
    const fmt = (v, n = 3) => (v == null ? "—" : Number(v).toFixed(n));
    return wrap(`<div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center">${run}<span style="font-size:11px;color:${C.dim}">Last run: ${esc(d.run_at || "from replay.py")} · GW${d.from}–GW${d.to}</span></div>
      ${box("Which model predicts points best (mean over gameweeks)", `<table style="border-collapse:collapse;width:100%;font-size:12px"><thead><tr>
        <th style="${th}">Model</th><th style="${th}">Correlation (Pearson)</th><th style="${th}">Rank correlation (Spearman)</th><th style="${th}">Avg pts of its top 30</th></tr></thead>
        <tbody>${methods.map((m) => `<tr><td style="${td};font-weight:700">${esc(m)}</td><td style="${td}">${fmt(d.summary[m].pearson)}</td><td style="${td}">${fmt(d.summary[m].spearman)}</td><td style="${td}">${fmt(d.summary[m].top30_actual, 2)}</td></tr>`).join("")}</tbody></table>
        <div style="padding:8px 12px;font-size:11px;color:${C.dim}">Each gameweek is predicted from data before it only. Higher is better on every column. Fixture moves are not replayed: past fixtures sit in the GW they were finally played.</div>`)}
      ${box("By gameweek (Pearson)", `<div style="overflow:auto"><table style="border-collapse:collapse;font-size:12px;width:100%"><thead><tr><th style="${th}">GW</th><th style="${th}">Players</th>${methods.map((m) => `<th style="${th}">${esc(m)}</th>`).join("")}</tr></thead>
        <tbody>${d.by_gw.map((r) => `<tr><td style="${td}">GW${r.gw}</td><td style="${td}">${r.players}</td>${methods.map((m) => `<td style="${td}">${fmt(r[m]?.pearson)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`)}`);
  }
  async function runReplay() {
    S.busy.replay = true; render("modelcheck");
    try { S.cache.modelcheck = await post("/api/v2/replay", {}); } catch (e) { S.cache.modelcheck = { ...(S.cache.modelcheck || {}), error: e.message }; }
    S.busy.replay = false; render("modelcheck");
  }

  // ── Wiring ─────────────────────────────────────────────────────────────────
  const VIEWS = {
    myteam: ["tab-myteam2", myTeam, () => post("/api/v2/myteam", ctxBody())],
    players: ["tab-players2", players, () => getJSON("/api/v2/xpts?horizon=6")],
    fixtures: ["tab-fixtures2", fixtures, () => getJSON("/api/v2/fixtures?horizon=6")],
    builder: ["tab-squadbuilder2", builder, null],
    modelcheck: ["tab-modelcheck", modelCheck, () => getJSON("/api/v2/replay")],
  };
  const TAB_TO_VIEW = { myteam2: "myteam", players2: "players", fixtures2: "fixtures", squadbuilder2: "builder", modelcheck: "modelcheck" };

  function render(key) {
    const v = VIEWS[key]; if (!v) return;
    const host = el(v[0]); if (!host) return;
    const keep = document.activeElement && host.contains(document.activeElement) ? document.activeElement.dataset : null;
    host.innerHTML = v[1]();
    if (keep) { const k = Object.entries(keep)[0]; if (k) { const n = host.querySelector(`[data-${k[0].replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())}="${k[1]}"]`); if (n && n.focus) { n.focus(); if (n.setSelectionRange && n.value) n.setSelectionRange(n.value.length, n.value.length); } } }
  }

  function bind(key) {
    const host = el(VIEWS[key][0]);
    if (!host || host.dataset.v2bound) return;
    host.dataset.v2bound = "1";
    host.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.mt) { const id = Number(b.dataset.mt); S.ui.myteam.open = S.ui.myteam.open === id ? null : id; return render("myteam"); }
      if (b.dataset.sort) { S.ui.players.sort = b.dataset.sort; return render("players"); }
      if (b.dataset.act === "build") return runBuilder();
      if (b.dataset.act === "replay") return runReplay();
      if (b.dataset.rm) { const [k, id] = b.dataset.rm.split(":"); S.ui.builder[k] = S.ui.builder[k].filter((x) => x !== Number(id)); return render("builder"); }
    });
    const onField = (e) => {
      const t = e.target;
      if (t.dataset.pl) { S.ui.players[t.dataset.pl] = t.value; return render("players"); }
      if (t.dataset.fx) { S.ui.fixtures[t.dataset.fx] = t.dataset.fx === "n" ? Number(t.value) : t.value; return render("fixtures"); }
      if (t.dataset.sb) { S.ui.builder[t.dataset.sb] = t.value; if (t.dataset.sb === "mode") render("builder"); return; }
      if (t.dataset.sbFrom !== undefined) { S.ui.builder.fromTeam = t.checked; return; }
    };
    host.addEventListener("change", onField);
    host.addEventListener("input", (e) => { if (e.target.dataset.pl === "q") onField(e); });
    host.addEventListener("keydown", (e) => {
      const t = e.target; if (e.key !== "Enter" || !t.dataset.add) return;
      const plist = S.cache.players?.players || [];
      const p = plist.find((x) => `${x.name} · ${x.team_name} · ${x.pos}` === t.value) || plist.find((x) => x.name.toLowerCase() === t.value.trim().toLowerCase());
      if (p && !S.ui.builder[t.dataset.add].includes(p.id)) S.ui.builder[t.dataset.add].push(p.id);
      render("builder");
    });
  }

  window.V2 = {
    mount(meta, squadIds) {
      S.meta = meta || {}; S.squad = squadIds || []; S.cache = {}; S.busy = {};
      Object.keys(VIEWS).forEach((k) => { bind(k); render(k); });
      if (window._activeTab) this.open(window._activeTab);
    },
    open(tabId) {
      const key = TAB_TO_VIEW[tabId]; if (!key || !S.meta) return;
      const fetcher = VIEWS[key][2];
      if (fetcher) load(key, fetcher);
      if (key === "builder") load("players", VIEWS.players[2]).then(() => render("builder"));
      render(key);
    },
  };
})();
