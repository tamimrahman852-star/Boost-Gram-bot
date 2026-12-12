// Lucky Spin admin panel (admins only; the server checks ADMIN_IDS on every call): wheel builder, claims, analytics, settings, logs.
import { h, fmt, sheet, toast } from "../ui.js";
import { api } from "../api.js";
import { fail } from "../state.js";
import { confirmDialog } from "../tg.js";
import { wheelSVG } from "../spinmath.js";

const TYPES = [["coins", "Coins"], ["premium", "Premium Membership"], ["seller", "Seller Membership"], ["promotion", "Free Promotion"], ["gift", "Special Gift"], ["custom", "Custom Reward"], ["none", "No Reward"]];
const ICONS = ["🪙", "💰", "💎", "👑", "🏆", "🎁", "⭐", "🔥", "🚀", "🎟", "🎉", "😅", "🛍", "📣"];
const lab = (t, el) => h("div", null, h("div", { class: "sp-lab" }, t), el);
const inp = (v, o = {}) => h("input", { class: "sp-in", value: v ?? "", ...o });
const sel = (opts, v, o = {}) => h("select", { class: "sp-in", ...o }, ...opts.map(([k, t]) => h("option", { value: k, selected: k === v }, t)));
const toLocal = (iso) => { if (!iso) return ""; const d = new Date(iso), p = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`; };
const toIso = (v) => (v ? new Date(v).toISOString() : null);
const blankPrize = (type = "coins") => ({ id: null, name: type === "none" ? "No Reward" : "100 Coins", icon: type === "none" ? "😅" : "🪙", color: type === "none" ? "#475569" : "#7c3aed", ptype: type, value: type === "coins" ? 100 : 0, duration_days: 0, description: "", probability: 0,
  quantity: "", max_winners: "", per_user_limit: "", delivery_mode: "auto", claim_expiry_hours: "", status: "active" });
const fromServer = (p) => ({ id: p.id, name: p.name, icon: p.icon, color: p.color, ptype: p.type, value: p.value, duration_days: p.duration_days, description: p.description, probability: p.probability, quantity: p.quantity ?? "", max_winners: p.max_winners ?? "",
  per_user_limit: p.per_user_limit ?? "", delivery_mode: p.delivery_mode, claim_expiry_hours: p.claim_expiry_hours ?? "", status: p.status || "active" });

export function adminPanel(box, { refresh }) {
  let sub = "wheels", cf = { status: "pending", q: "", page: 0 }, days = 30;
  const tabs = () => h("div", { class: "sp-tabs" }, ...[["wheels", "Wheels"], ["claims", "Claims"], ["analytics", "Analytics"], ["settings", "Settings"], ["logs", "Logs"]].map(([k, t]) => h("button", { class: "sp-chip" + (k === sub ? " on" : ""), onclick: () => { sub = k; go(); } }, t)));
  const body = h("div");
  async function go() { box.replaceChildren(tabs(), body); body.replaceChildren(h("div", { class: "sp-muted" }, "…")); try { await ({ wheels, claims, analytics, settings, logs })[sub](); } catch (e) { fail(e); body.replaceChildren(h("div", { class: "sp-muted" }, "⚠️")); } }

  // ------------------------------------------------------------ wheels
  async function wheels() {
    const A = await api.spinAdminOverview();
    body.replaceChildren(h("button", { class: "sp-btn2", onclick: () => editor(null) }, "➕ Create new wheel"),
      ...A.wheels.map((w) => h("div", { class: "sp-card", style: { marginTop: "8px" } }, h("div", { style: { display: "flex", justifyContent: "space-between", gap: "8px" } }, h("div", { style: { fontWeight: 800 } }, w.name), h("span", { class: "sp-badge " + (w.status === "published" ? "delivered" : w.status === "disabled" ? "expired" : "pending") }, w.status)),
        h("div", { class: "sp-muted" }, `Cost ${fmt(w.cost)} · ${w.spins} spins`),
        h("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap", marginTop: "8px" } }, h("button", { class: "sp-sm", onclick: () => editor(w.id) }, "✏️ Edit"),
          w.status === "published" ? h("button", { class: "sp-sm", onclick: () => setStatus(w.id, "disabled") }, "⏸ Disable") : h("button", { class: "sp-sm go", onclick: () => setStatus(w.id, "published") }, "▶️ Publish"),
          h("button", { class: "sp-sm danger", onclick: async () => { if (!(await confirmDialog("Delete this wheel? Wheels with spin history are archived instead."))) return; try { const r = await api.spinAdminDelete(w.id); toast(r.result, "ok"); await refresh(); go(); } catch (e) { fail(e); } } }, "🗑 Delete")))));
  }
  async function setStatus(id, status) { try { await api.spinAdminStatus(id, status); toast("✅ " + status, "ok"); await refresh(); go(); } catch (e) { fail(e); } }

  async function editor(id) {
    let W = id ? await api.spinAdminWheel(id) : null;
    const d = W ? { name: W.name, description: W.description, spin_cost: W.spin_cost ?? "", daily_limit: W.daily_limit_raw ?? "", min_level: W.min_level, start_at: W.start_at, end_at: W.end_at, redistribute: W.redistribute,
      allow_free_ticket: W.allow_free_ticket, show_probabilities: W.show_probabilities, status: W.status, prizes: W.prizes.map(fromServer) }
      : { name: "New Lucky Wheel", description: "Spin & Get Amazing Rewards!", spin_cost: "", daily_limit: "", min_level: 1, start_at: null, end_at: null, redistribute: "proportional", allow_free_ticket: true, show_probabilities: false, status: "draft", prizes: [{ ...blankPrize("coins"), probability: 50 }, { ...blankPrize("none"), probability: 50 }] };
    sheet((s) => {
      const total = h("span"), list = h("div");
      const sum = () => d.prizes.filter((p) => p.status === "active").reduce((a, p) => a + Math.round((Number(p.probability) || 0) * 1000), 0) / 1000;
      const upd = () => { const t = sum(); total.className = t === 100 ? "sp-ok" : "sp-bad"; total.textContent = `Total active probability: ${t}% ${t === 100 ? "✓ ready to publish" : "(must be exactly 100%)"}`; };
      const row = (p, i) => {
        const bind = (k, o = {}) => inp(p[k], { oninput: (e) => { p[k] = e.target.value; if (k === "probability") upd(); }, ...o });
        return h("div", { class: "sp-card", style: { marginTop: "8px", borderColor: p.color } },
          h("div", { style: { display: "flex", justifyContent: "space-between", alignItems: "center" } }, h("b", null, `${i + 1}. ${p.icon} ${p.name || ""}`), h("div", { style: { display: "flex", gap: "4px" } },
            h("button", { class: "sp-sm", onclick: () => { if (i > 0) { [d.prizes[i - 1], d.prizes[i]] = [d.prizes[i], d.prizes[i - 1]]; draw(); } } }, "▲"), h("button", { class: "sp-sm", onclick: () => { if (i < d.prizes.length - 1) { [d.prizes[i + 1], d.prizes[i]] = [d.prizes[i], d.prizes[i + 1]]; draw(); } } }, "▼"),
            h("button", { class: "sp-sm danger", onclick: () => { d.prizes.splice(i, 1); draw(); } }, "✕"))),
          h("div", { class: "sp-ag" }, lab("Prize name", bind("name", { maxlength: 60 })), lab("Prize type", sel(TYPES, p.ptype, { onchange: (e) => { p.ptype = e.target.value; if (p.ptype === "gift" || p.ptype === "custom") p.delivery_mode = "manual"; draw(); } })),
            lab("Icon (emoji)", bind("icon", { maxlength: 8 })), lab("Segment color", h("input", { class: "sp-in", type: "color", value: p.color, oninput: (e) => { p.color = e.target.value; } })),
            lab("Winning probability %", bind("probability", { type: "number", step: "0.001", min: 0, max: 100 })), lab("Delivery mode", sel([["auto", "Automatic"], ["manual", "Manual admin approval"]], p.delivery_mode, { onchange: (e) => { p.delivery_mode = e.target.value; } })),
            p.ptype === "coins" ? lab("Coins value", bind("value", { type: "number", min: 0 })) : null, ["premium", "seller", "promotion"].includes(p.ptype) ? lab("Duration (days)", bind("duration_days", { type: "number", min: 1, max: 730 })) : null,
            lab("Available quantity (empty = unlimited)", bind("quantity", { type: "number", min: 0 })), lab("Max winners in total (empty = unlimited)", bind("max_winners", { type: "number", min: 1 })),
            lab("Max wins per user (empty = unlimited)", bind("per_user_limit", { type: "number", min: 1 })), lab("Claim expiry hours (empty = never)", bind("claim_expiry_hours", { type: "number", min: 1 })),
            lab("Status", sel([["active", "Active"], ["disabled", "Disabled"]], p.status, { onchange: (e) => { p.status = e.target.value; upd(); } }))),
          lab("Description / prize information", bind("description", { maxlength: 300 })),
          h("div", { style: { display: "flex", gap: "4px", flexWrap: "wrap", marginTop: "6px" } }, ...ICONS.map((ic) => h("button", { class: "sp-sm", style: { padding: "2px 7px" }, onclick: () => { p.icon = ic; draw(); } }, ic))));
      };
      const draw = () => { list.replaceChildren(...d.prizes.map(row)); upd(); };
      const bindW = (k, o = {}) => inp(d[k], { oninput: (e) => { d[k] = e.target.value; }, ...o });
      const payload = (status) => ({ name: d.name, description: d.description, spin_cost: d.spin_cost, daily_limit: d.daily_limit, min_level: d.min_level, start_at: toIso(d.start_at), end_at: toIso(d.end_at), redistribute: d.redistribute,
        allow_free_ticket: d.allow_free_ticket, show_probabilities: d.show_probabilities, status, prizes: d.prizes.map((p) => ({ ...p })) });
      const save = async (status) => { try { const r = W ? await api.spinAdminUpdate(W.id, payload(status)) : await api.spinAdminCreate(payload(status)); toast("✅ Saved", "ok"); W = r; s.close(); await refresh(); go(); } catch (e) { fail(e); } };
      const preview = () => sheet((s2) => { const holder = h("div", { style: { width: "min(86vw,380px)", margin: "10px auto" } }); holder.innerHTML = wheelSVG(d.prizes.filter((p) => p.status === "active").map((p) => ({ ...p, name: p.name, sold_out: false }))); s2.render(h("div", { class: "sp" }, h("div", { class: "sp-title" }, d.name), holder, h("div", { class: "sp-sub" }, "Preview (nothing is saved)"))); });
      const simulate = async () => { if (!W) return toast("Save the wheel first, then simulate", "warn"); try { const r = await api.spinAdminSim(W.id, 20000); sheet((s2) => s2.render(h("div", { class: "sp" }, h("div", { style: { fontWeight: 800 } }, `Simulation: ${fmt(r.spins)} virtual spins (nothing saved)`), ...r.results.map((x) => h("div", { class: "sp-row" }, h("span", { style: { flex: 1 } }, x.name), h("b", null, x.pct + "%"), h("span", { class: "sp-muted" }, fmt(x.wins))))))); } catch (e) { fail(e); } };
      draw();
      s.render(h("div", { class: "sp" }, h("div", { class: "sp-title", style: { fontSize: "18px" } }, W ? "Edit wheel" : "New wheel"), h("div", { class: "sp-sub" }, W ? `Status: ${W.status}` : "Draft"),
        lab("Wheel name", bindW("name", { maxlength: 80 })), lab("Description", bindW("description", { maxlength: 300 })),
        h("div", { class: "sp-ag" }, lab("Spin cost (empty = global)", bindW("spin_cost", { type: "number", min: 0 })), lab("Daily spin limit (empty = global)", bindW("daily_limit", { type: "number", min: 1, max: 1000 })),
          lab("Minimum user level", bindW("min_level", { type: "number", min: 1 })), lab("If a prize is unavailable", sel([["proportional", "Share its chance among available prizes"], ["no_reward", "Move its chance to No Reward"]], d.redistribute, { onchange: (e) => { d.redistribute = e.target.value; } })),
          lab("Start (optional)", h("input", { class: "sp-in", type: "datetime-local", value: toLocal(d.start_at), onchange: (e) => { d.start_at = e.target.value; } })), lab("End (optional)", h("input", { class: "sp-in", type: "datetime-local", value: toLocal(d.end_at), onchange: (e) => { d.end_at = e.target.value; } }))),
        h("label", { class: "sp-lab", style: { display: "flex", gap: "8px", alignItems: "center" } }, h("input", { type: "checkbox", checked: !!d.allow_free_ticket, onchange: (e) => { d.allow_free_ticket = e.target.checked; } }), "Streak free-spin tickets work on this wheel"),
        h("label", { class: "sp-lab", style: { display: "flex", gap: "8px", alignItems: "center" } }, h("input", { type: "checkbox", checked: !!d.show_probabilities, onchange: (e) => { d.show_probabilities = e.target.checked; } }), "Show winning probabilities to users (off = users never see the chances)"),
        h("div", { style: { margin: "12px 0 2px", fontWeight: 800 } }, "Prizes (wheel segments)"), h("div", null, total), list,
        h("button", { class: "sp-sm", style: { marginTop: "8px" }, onclick: () => { d.prizes.push(blankPrize("coins")); draw(); } }, "➕ Add prize"),
        h("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap", marginTop: "14px" } }, h("button", { class: "sp-sm", onclick: preview }, "👁 Preview"), h("button", { class: "sp-sm", onclick: simulate }, "🎲 Simulate odds"),
          h("button", { class: "sp-sm", onclick: () => save(W ? W.status : "draft") }, W ? "💾 Save" : "💾 Save draft"), (!W || W.status !== "published") ? h("button", { class: "sp-sm go", onclick: () => save("published") }, "🚀 Save & publish") : null)));
    });
  }

  // ------------------------------------------------------------ claims
  async function claims() {
    const r = await api.spinAdminClaims(cf);
    const chip = (k, t) => h("button", { class: "sp-chip" + (cf.status === k ? " on" : ""), onclick: () => { cf = { ...cf, status: k, page: 0 }; go(); } }, t);
    const q = inp(cf.q, { placeholder: "Search claim #, user ID, prize", onkeydown: (e) => { if (e.key === "Enter") { cf = { ...cf, q: e.target.value, page: 0 }; go(); } } });
    body.replaceChildren(h("div", { class: "sp-tabs" }, chip("", "All"), chip("pending", "Pending"), chip("approved", "Approved"), chip("delivered", "Delivered"), chip("rejected", "Rejected"), chip("expired", "Expired")), q,
      ...(r.items.length ? r.items.map((c) => h("div", { class: "sp-row", style: { cursor: "pointer" }, onclick: () => claimSheet(c.id) }, h("div", { style: { flex: 1, minWidth: 0 } }, h("div", { style: { fontWeight: 700 } }, `#${c.code} · ${c.prize}`),
        h("div", { class: "sp-muted" }, `${c.name || ""} ${c.username ? "@" + c.username : ""} · ${c.user_id} · ${c.wheel} · ${c.delivery_mode} · ${new Date(c.created_at).toLocaleString()}`)), h("span", { class: "sp-badge " + c.status }, c.status))) : [h("div", { class: "sp-muted", style: { padding: "16px", textAlign: "center" } }, "No claims")]),
      h("div", { style: { display: "flex", gap: "6px", marginTop: "8px" } }, cf.page > 0 ? h("button", { class: "sp-sm", onclick: () => { cf.page -= 1; go(); } }, "◀") : null, r.more ? h("button", { class: "sp-sm", onclick: () => { cf.page += 1; go(); } }, "▶") : null));
  }
  async function claimSheet(id) {
    const D = await api.spinAdminClaim(id); let c = D.claim;
    sheet((s) => {
      const draw = () => {
        const noteBox = h("textarea", { class: "sp-in", rows: 2, placeholder: "Add admin note" });
        const run = (fn, okMsg) => async () => { try { const r = await fn(); c = { ...c, ...r.claim, admin_note: r.admin_note ?? c.admin_note }; toast(okMsg, "ok"); await refresh(); draw(); go(); } catch (e) { fail(e); } };
        s.render(h("div", { class: "sp" }, h("div", { style: { display: "flex", justifyContent: "space-between" } }, h("b", null, `#${c.code}`), h("span", { class: "sp-badge " + c.status }, c.status)),
          h("div", { class: "sp-card", style: { marginTop: "8px" } }, h("div", null, `🎁 ${c.prize} (${c.type}${c.value ? " · " + fmt(c.value) : ""}${c.duration_days ? " · " + c.duration_days + "d" : ""})`), h("div", { class: "sp-muted" }, `User ${c.user_id} ${c.name || ""} ${c.username ? "@" + c.username : ""}`),
            h("div", { class: "sp-muted" }, `Wheel: ${c.wheel} · Delivery mode (at spin time): ${c.delivery_mode} · Spin: ${new Date(c.created_at).toLocaleString()}`), c.note ? h("div", { class: "sp-bad" }, "⚠️ " + c.note) : null, c.reject_reason ? h("div", { class: "sp-muted" }, "Reason: " + c.reject_reason) : null),
          h("div", { style: { display: "flex", gap: "6px", flexWrap: "wrap", margin: "10px 0" } },
            c.status === "pending" ? h("button", { class: "sp-sm go", onclick: run(() => api.spinClaimApprove(id), "✅ Approved") }, "✅ Approve") : null,
            c.status === "pending" ? h("button", { class: "sp-sm danger", onclick: () => { const t = h("textarea", { class: "sp-in", rows: 3, placeholder: "Rejection reason (shown to the user)" }); sheet((s2) => s2.render(h("div", { class: "sp" }, h("b", null, "Reject claim"), t, h("button", { class: "sp-btn2", style: { marginTop: "8px" }, onclick: async () => { try { const r = await api.spinClaimReject(id, t.value); c = { ...c, ...r.claim }; toast("❌ Rejected", "ok"); s2.close(); await refresh(); draw(); go(); } catch (e) { fail(e); } } }, "Reject")))); } }, "❌ Reject") : null,
            ["gift", "custom"].includes(c.type) && ["pending", "approved"].includes(c.status) ? h("button", { class: "sp-sm", onclick: run(() => api.spinClaimDeliver(id), "📦 Marked delivered") }, "📦 Mark as delivered") : null),
          h("div", { class: "sp-lab" }, "Admin notes"), h("pre", { style: { whiteSpace: "pre-wrap", fontSize: "12px", margin: 0 } }, c.admin_note || "—"), noteBox,
          h("button", { class: "sp-sm", style: { marginTop: "6px" }, onclick: async () => { try { const r = await api.spinClaimNote(id, noteBox.value); c.admin_note = r.admin_note; draw(); } catch (e) { fail(e); } } }, "💬 Add note"),
          h("div", { class: "sp-lab", style: { marginTop: "12px" } }, "User history"), h("div", { class: "sp-muted" }, `Spins ${D.user.stats.total_spins} · rewards ${D.user.stats.rewards_won} · pending ${D.user.stats.pending} · rejected ${D.user.stats.rejected} · spent ${fmt(D.user.stats.coins_spent)}`),
          ...D.user.claims.map((x) => h("div", { class: "sp-row" }, h("span", { style: { flex: 1 } }, `#${x.code} ${x.prize}`), h("span", { class: "sp-badge " + x.status }, x.status)))));
      };
      draw();
    });
  }

  // ------------------------------------------------------------ analytics
  async function analytics() {
    const A = await api.spinAdminAnalytics(days);
    const chip = (n) => h("button", { class: "sp-chip" + (days === n ? " on" : ""), onclick: () => { days = n; go(); } }, n + "d");
    const st = (k, v) => h("div", { class: "sp-card" }, h("div", { class: "sp-k" }, k), h("div", { class: "sp-v" }, v));
    const maxS = Math.max(1, ...A.series.map((x) => x.spins)), maxC = Math.max(1, ...A.series.flatMap((x) => [x.spent, x.awarded]));
    const W = 320, Hh = 90, bw = W / Math.max(A.series.length, 1);
    const bars = (key, color, max) => A.series.map((x, i) => `<rect x="${(i * bw + 1).toFixed(1)}" y="${(Hh - (x[key] / max) * Hh).toFixed(1)}" width="${Math.max(bw - 2, 1).toFixed(1)}" height="${((x[key] / max) * Hh).toFixed(1)}" fill="${color}" rx="1.5"/>`).join("");
    const chart = (title, svgInner, legend) => { const el = h("div", { class: "sp-card", style: { marginTop: "8px" } }, h("div", { style: { fontWeight: 700 } }, title), h("div", { class: "sp-muted" }, legend)); const holder = h("div"); holder.innerHTML = `<svg viewBox="0 0 ${W} ${Hh}" style="width:100%;height:100px">${svgInner}</svg>`; el.append(holder); return el; };
    body.replaceChildren(h("div", { class: "sp-tabs" }, chip(7), chip(30), chip(90)),
      h("div", { class: "sp-grid four" }, st("Total spins", fmt(A.total_spins)), st("Active users", fmt(A.active_users)), st("Coins spent", fmt(A.coins_spent)), st("Coins awarded", fmt(A.coins_awarded)),
        st("Prizes won", fmt(A.prizes_won)), st("Pending claims", fmt(A.pending_now)), st("Approved", fmt(A.claims.approved + A.claims.delivered)), st("Rejected", fmt(A.claims.rejected)),
        st("Automatic deliveries", fmt(A.auto_deliveries)), st("Manual deliveries", fmt(A.manual_deliveries)), st("Expired", fmt(A.claims.expired)), st("Most popular prize", A.popular_prizes[0] ? A.popular_prizes[0].prize : "—")),
      chart("Spins per day", bars("spins", "#a855f7", maxS), `max ${maxS}/day`), chart("Coins spent vs awarded per day", bars("spent", "#f59e0b", maxC) + bars("awarded", "rgba(34,197,94,.75)", maxC), "orange = spent, green = awarded"),
      h("div", { style: { fontWeight: 800, margin: "12px 0 4px" } }, "Popular prizes"), ...A.popular_prizes.map((p) => h("div", { class: "sp-row" }, h("span", { style: { flex: 1 } }, p.prize), h("b", null, fmt(p.wins)))),
      h("div", { style: { fontWeight: 800, margin: "12px 0 4px" } }, "Wheel performance"), ...A.wheels.map((w) => h("div", { class: "sp-row" }, h("span", { style: { flex: 1 } }, w.wheel), h("span", { class: "sp-muted" }, `${fmt(w.spins)} spins · spent ${fmt(w.spent)} · won ${fmt(w.won)}`))));
  }

  // ------------------------------------------------------------ settings
  async function settings() {
    const A = await api.spinAdminOverview(), S_ = A.settings;
    const save = (key, el) => async () => { try { const r = await api.spinAdminSetting(key, el.type === "checkbox" ? (el.checked ? "1" : "0") : el.value); toast(`✅ ${key}`, "ok"); await refresh(); } catch (e) { fail(e); } };
    const field = (key, title, o = {}) => { const el = inp(S_[key], o); return h("div", null, lab(title, el), h("button", { class: "sp-sm", style: { marginTop: "4px" }, onclick: save(key, el) }, "Save")); };
    const toggle = (key, title) => { const el = h("input", { type: "checkbox", checked: S_[key] === "1" }); return h("label", { class: "sp-lab", style: { display: "flex", gap: "8px", alignItems: "center", fontSize: "13px" } }, el, title, h("button", { class: "sp-sm", onclick: save(key, el) }, "Save")); };
    const tpl = (key, title) => { const el = h("textarea", { class: "sp-in", rows: 3, placeholder: A.defaults[key] }); el.value = S_[key] || ""; return h("div", null, lab(title + " (empty = default)", el), h("button", { class: "sp-sm", style: { marginTop: "4px" }, onclick: save(key, el) }, "Save")); };
    const uid = inp("", { type: "number", placeholder: "User ID" }), wsel = sel([["", "All wheels"], ...A.wheels.map((w) => [w.id, w.name])], ""), lim = inp("", { type: "number", placeholder: "Daily limit (0 = remove override)" });
    body.replaceChildren(h("div", { class: "sp-card" }, h("b", null, "Global controls"), toggle("enabled", "Lucky Spin enabled (all wheels)"), toggle("maintenance", "Maintenance mode"), field("maintenance_msg", "Maintenance message", { maxlength: 200 }),
        field("global_spin_cost", "Global spin cost (used when a wheel has no own cost)", { type: "number", min: 0 }), field("global_daily_limit", "Global daily spin limit", { type: "number", min: 1, max: 1000 })),
      h("div", { class: "sp-card", style: { marginTop: "8px" } }, h("b", null, "Winning chances"), h("div", { class: "sp-muted" }, "Users only see the chances of wheels where \"Show winning probabilities\" is on. Admins always see them."),
        h("div", { style: { display: "flex", gap: "6px", marginTop: "6px" } }, h("button", { class: "sp-sm go", onclick: async () => { try { const r = await api.spinAdminOdds(false); toast(`🙈 Hidden on all wheels (${r.changed} changed)`, "ok"); await refresh(); } catch (e) { fail(e); } } }, "🙈 Hide on all wheels"),
          h("button", { class: "sp-sm", onclick: async () => { if (!(await confirmDialog("Show winning chances to users on ALL wheels?"))) return; try { const r = await api.spinAdminOdds(true); toast(`👁 Shown on all wheels (${r.changed} changed)`, "ok"); await refresh(); } catch (e) { fail(e); } } }, "👁 Show on all wheels"))),
      h("div", { class: "sp-card", style: { marginTop: "8px" } }, h("b", null, "User-specific spin limit"), uid, wsel, lim, h("button", { class: "sp-sm", style: { marginTop: "6px" }, onclick: async () => { try { await api.spinAdminUserLimit({ user_id: uid.value, wheel_id: wsel.value, daily_limit: lim.value }); toast("✅ Saved", "ok"); } catch (e) { fail(e); } } }, "Save limit")),
      h("div", { class: "sp-card", style: { marginTop: "8px" } }, h("b", null, "Notification templates"), h("div", { class: "sp-muted" }, "Placeholders: " + A.placeholders.map((p) => "{" + p + "}").join(" ")),
        tpl("tpl_auto", "Automatic prize"), tpl("tpl_manual", "Manual prize (waiting)"), tpl("tpl_admin_new", "New claim (to admins)"), tpl("tpl_approved", "Approved"), tpl("tpl_rejected", "Rejected"), tpl("tpl_expired", "Expired")));
  }

  // ------------------------------------------------------------ logs
  async function logs() {
    const r = await api.spinAdminLogs();
    body.replaceChildren(...(r.items.length ? r.items.map((x) => h("div", { class: "sp-row" }, h("div", { style: { flex: 1, minWidth: 0 } }, h("div", { style: { fontWeight: 700 } }, `${x.action} · ${x.entity}`), h("div", { class: "sp-muted" }, `${new Date(x.at).toLocaleString()} · admin ${x.admin}${x.new ? " · " + x.new : ""}`)))) : [h("div", { class: "sp-muted" }, "No admin actions yet")]));
  }

  go();
}
