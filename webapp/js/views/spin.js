// BoostGram Lucky Spin Wheel. The server picks the winner; this screen only animates the result it receives.
import { h, icon, fmt, sheet, toast, skeleton, confetti, sleep } from "../ui.js";
import { api } from "../api.js";
import { S, fail, patchUser } from "../state.js";
import { haptic } from "../tg.js";
import { getLang } from "../i18n.js";
import { landing, wheelSVG } from "../spinmath.js";
import { adminPanel } from "./spin_admin.js";

const TXT = {
  en: { title: "BoostGram Lucky Spin Wheel", sub: "Spin & Get Amazing Rewards!", wheel: "Wheel", history: "History", admin: "Admin", balance: "Coin balance", cost: "Cost per spin", left: "Spins left today", free: "FREE spin ready",
    total: "Total spins", won: "Rewards won", pending: "Pending claims", approved: "Approved rewards", spin: "SPIN", spinning: "…", prizes: "Prizes & chances", prizes_only: "Prizes", instant: "Instant", review: "Admin review", soldout: "Sold out",
    none: "No wheel is available right now.", off: "The Lucky Spin is turned off right now.", all: "All", delivered: "Delivered", rejected: "Rejected", expired: "Expired", st_pending: "Pending", st_approved: "Approved",
    win: "You won!", lose: "No reward this time", lose_sub: "Better luck next time!", claim: "Claim ID", s_delivered: "Delivered to your account ✅", s_pending: "Pending admin review ⏳", s_replay: "This spin was already completed.",
    close: "Close", more: "Load more", nohist: "No spins yet.", spent: "Spent", mode_auto: "Automatic", mode_manual: "Manual approval", chance: "chance", free_tag: "free", unit: "coins",
    r_not_published: "This wheel is not available.", r_not_started: "This wheel has not started yet.", r_ended: "This wheel has ended.", r_level: "Your level is too low for this wheel.", limit: "No spins left today.", delivery: "Delivery" },
  bn: { title: "BoostGram লাকি স্পিন হুইল", sub: "স্পিন করুন, দারুণ পুরস্কার জিতুন!", wheel: "হুইল", history: "ইতিহাস", admin: "অ্যাডমিন", balance: "কয়েন ব্যালেন্স", cost: "প্রতি স্পিনের খরচ", left: "আজ বাকি স্পিন", free: "ফ্রি স্পিন প্রস্তুত",
    total: "মোট স্পিন", won: "জেতা পুরস্কার", pending: "অপেক্ষমাণ ক্লেইম", approved: "অনুমোদিত পুরস্কার", spin: "স্পিন", spinning: "…", prizes: "পুরস্কার ও সম্ভাবনা", prizes_only: "পুরস্কার", instant: "তাৎক্ষণিক", review: "অ্যাডমিন রিভিউ", soldout: "শেষ",
    none: "এখন কোনো হুইল নেই।", off: "লাকি স্পিন এখন বন্ধ।", all: "সব", delivered: "প্রদান হয়েছে", rejected: "বাতিল", expired: "মেয়াদ শেষ", st_pending: "অপেক্ষমাণ", st_approved: "অনুমোদিত",
    win: "আপনি জিতেছেন!", lose: "এবার কিছু মেলেনি", lose_sub: "পরের বার ভাগ্য সহায় হবে!", claim: "ক্লেইম আইডি", s_delivered: "আপনার অ্যাকাউন্টে প্রদান হয়েছে ✅", s_pending: "অ্যাডমিন রিভিউয়ের অপেক্ষায় ⏳", s_replay: "এই স্পিন আগেই সম্পন্ন হয়েছে।",
    close: "বন্ধ", more: "আরও দেখুন", nohist: "এখনো কোনো স্পিন নেই।", spent: "খরচ", mode_auto: "স্বয়ংক্রিয়", mode_manual: "ম্যানুয়াল অনুমোদন", chance: "সম্ভাবনা", free_tag: "ফ্রি", unit: "কয়েন",
    r_not_published: "এই হুইল এখন বন্ধ।", r_not_started: "এই হুইল এখনো শুরু হয়নি।", r_ended: "এই হুইলের সময় শেষ।", r_level: "এই হুইলের জন্য আরও লেভেল লাগবে।", limit: "আজকের স্পিন শেষ।", delivery: "ডেলিভারি" },
};
const tr = (k) => (TXT[getLang()] || TXT.en)[k] ?? TXT.en[k];
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : "r" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12));

const CSS = `
.sp{background:radial-gradient(120% 90% at 50% 0%,#2b1458 0%,#0b1030 55%,#05060f 100%);border-radius:18px;padding:14px;color:#f3f0ff;overflow:hidden}
.sp *{box-sizing:border-box}
.sp-title{font-weight:800;font-size:21px;text-align:center;background:linear-gradient(90deg,#ffd76a,#ffb300,#ffe9a8);-webkit-background-clip:text;background-clip:text;color:transparent;text-shadow:0 0 18px rgba(255,200,60,.3)}
.sp-sub{text-align:center;opacity:.78;font-size:13px;margin-top:2px}
.sp-stage{position:relative;width:min(88vw,420px);aspect-ratio:1/1;margin:18px auto 14px}
.sp-glow{position:absolute;inset:-8px;border-radius:50%;box-shadow:0 0 26px 6px rgba(168,85,247,.55),0 0 64px 14px rgba(255,190,60,.22);pointer-events:none}
.sp-wheel{position:absolute;inset:0;transition:transform 5.2s cubic-bezier(.12,.72,.08,1);will-change:transform}
.sp-wheel svg{width:100%;height:100%;display:block}
.sp-pointer{position:absolute;left:50%;top:-10px;transform:translateX(-50%);width:0;height:0;border-left:15px solid transparent;border-right:15px solid transparent;border-top:36px solid #ffc933;filter:drop-shadow(0 0 8px #ffb300);z-index:3}
.sp-btn{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:25%;aspect-ratio:1/1;border-radius:50%;border:3px solid #ffe08a;background:radial-gradient(circle at 35% 30%,#fff0b8,#f5a800 62%,#b87400);color:#2a1700;font-weight:900;font-size:clamp(12px,3.5vw,17px);cursor:pointer;box-shadow:0 0 22px rgba(255,190,60,.8),inset 0 -4px 8px rgba(0,0,0,.25);z-index:4;animation:spPulse 1.8s ease-in-out infinite;padding:0;line-height:1.1}
.sp-btn:disabled{filter:grayscale(.55);animation:none;box-shadow:none;cursor:default}
.sp-btn small{display:block;font-size:.6em;font-weight:700;opacity:.8}
@keyframes spPulse{0%,100%{box-shadow:0 0 18px rgba(255,190,60,.6),inset 0 -4px 8px rgba(0,0,0,.25)}50%{box-shadow:0 0 34px rgba(255,200,80,1),inset 0 -4px 8px rgba(0,0,0,.25)}}
.sp-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin:10px 0}
@media(min-width:560px){.sp-grid.four{grid-template-columns:repeat(4,1fr)}}
.sp-card{background:rgba(255,255,255,.06);border:1px solid rgba(168,85,247,.38);border-radius:14px;padding:10px 12px}
.sp-k{font-size:11px;opacity:.7}.sp-v{font-size:18px;font-weight:800}
.sp-row{display:flex;align-items:center;gap:10px;padding:9px 4px;border-bottom:1px solid rgba(255,255,255,.08)}
.sp-dot{width:12px;height:12px;border-radius:50%;flex:0 0 auto}
.sp-tabs{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}
.sp-chip{border:1px solid rgba(168,85,247,.5);background:rgba(255,255,255,.05);color:#f3f0ff;border-radius:999px;padding:6px 13px;font-size:13px;cursor:pointer}
.sp-chip.on{background:linear-gradient(90deg,#7c3aed,#c026d3);border-color:#e9d5ff;font-weight:700}
.sp-badge{font-size:11px;padding:2px 9px;border-radius:999px;background:rgba(255,255,255,.14);white-space:nowrap}
.sp-badge.pending{background:#92400e}.sp-badge.approved{background:#1d4ed8}.sp-badge.delivered{background:#047857}.sp-badge.rejected{background:#991b1b}.sp-badge.expired{background:#4b5563}
.sp-muted{opacity:.7;font-size:12px}
.sp-pill{background:linear-gradient(90deg,#16a34a,#22c55e);color:#04210f;border-radius:999px;padding:3px 10px;font-weight:800;font-size:12px}
.sp-btn2{background:linear-gradient(90deg,#7c3aed,#c026d3);color:#fff;border:0;border-radius:12px;padding:10px 16px;font-weight:700;cursor:pointer;width:100%}
.sp-res{text-align:center;color:#f3f0ff;background:radial-gradient(120% 90% at 50% 0%,#2b1458,#0b1030);border-radius:16px;padding:20px}
.sp-in{width:100%;background:rgba(255,255,255,.08);border:1px solid rgba(168,85,247,.4);border-radius:10px;color:#f3f0ff;padding:8px 10px;font:inherit}.sp-in option{color:#111}textarea.sp-in{resize:vertical}
.sp-lab{font-size:11px;opacity:.75;margin:7px 0 2px}.sp-ag{display:grid;grid-template-columns:1fr 1fr;gap:6px}
.sp-sm{background:rgba(255,255,255,.1);border:1px solid rgba(168,85,247,.45);color:#f3f0ff;border-radius:10px;padding:6px 11px;font-size:13px;cursor:pointer}.sp-sm.danger{border-color:#f87171;color:#fecaca}.sp-sm.go{background:linear-gradient(90deg,#16a34a,#22c55e);color:#04210f;border:0;font-weight:700}
.sp-ok{color:#4ade80;font-weight:800}.sp-bad{color:#f87171;font-weight:800}
.sp-res .big{font-size:64px;filter:drop-shadow(0 0 16px rgba(255,200,60,.8))}
`;
function ensureCss() {
  if (document.getElementById("sp-css")) return;
  const st = document.createElement("style"); st.id = "sp-css"; st.textContent = CSS; document.head.append(st);
}

export const cardTitle = () => "🎡 " + tr("title");
export const cardSub = () => tr("sub");

export async function render({ root, push }) {
  ensureCss();
  const wrap = h("div", { class: "sp" }, ...skeleton(3, 100));
  root.append(wrap);
  let O, tab = "wheel", wid = null, rot = 0, spinning = false, reqId = null, hist = { status: "all", page: 0, items: [], more: false };
  try { O = await api.spinOverview(); } catch (e) { fail(e); return wrap.replaceChildren(h("div", { class: "empty" }, "⚠️")); }
  const wheel = () => O.wheels.find((w) => w.id === wid) || O.wheels[0];
  const reason = (w) => (w.closed_reason ? tr("r_" + w.closed_reason) : w.spins_left <= 0 ? tr("limit") : null);

  function draw() {
    const w = wheel();
    const tabs = h("div", { class: "sp-tabs" }, ...["wheel", "history", ...(O.admin ? ["admin"] : [])].map((k) => h("button", { class: "sp-chip" + (k === tab ? " on" : ""), onclick: () => { tab = k; draw(); if (k === "history") loadHist(true); } }, tr(k))));
    wrap.replaceChildren(h("div", { class: "sp-title" }, "🎡 " + tr("title")), h("div", { class: "sp-sub" }, tr("sub")), tabs, tab === "wheel" ? wheelTab(w) : tab === "history" ? histTab() : h("div", { id: "sp-admin" }));
    if (tab === "admin") adminPanel(wrap.querySelector("#sp-admin"), { refresh: async () => { O = await api.spinOverview(); } });
  }

  function wheelTab(w) {
    if (!O.enabled) return h("div", { class: "sp-card", style: { textAlign: "center" } }, tr("off"));
    if (O.maintenance) return h("div", { class: "sp-card", style: { textAlign: "center" } }, "🛠 " + O.maintenance_msg);
    if (!w) return h("div", { class: "sp-card", style: { textAlign: "center" } }, tr("none"));
    const why = reason(w);
    const sel = O.wheels.length > 1 ? h("div", { class: "sp-tabs" }, ...O.wheels.map((x) => h("button", { class: "sp-chip" + (x.id === w.id ? " on" : ""), onclick: () => { wid = x.id; draw(); } }, x.name))) : null;
    const wheelEl = h("div", { class: "sp-wheel", id: "sp-wheel-el" });
    wheelEl.innerHTML = wheelSVG(w.prizes);
    wheelEl.style.transform = `rotate(${rot}deg)`;
    const btn = h("button", { class: "sp-btn", disabled: !!why || spinning, onclick: () => doSpin(w, wheelEl, btn) }, spinning ? tr("spinning") : tr("spin"), h("small", null, w.free_ticket ? tr("free_tag") : fmt(w.cost)));
    const st = O.stats;
    return h("div", null, sel, w.description ? h("div", { class: "sp-sub" }, w.description) : null,
      h("div", { class: "sp-stage" }, h("div", { class: "sp-glow" }), h("div", { class: "sp-pointer" }), wheelEl, btn),
      why ? h("div", { class: "sp-sub", style: { color: "#fca5a5", marginBottom: "6px" } }, why) : null,
      w.free_ticket ? h("div", { style: { textAlign: "center", marginBottom: "6px" } }, h("span", { class: "sp-pill" }, "🎟 " + tr("free"))) : null,
      h("div", { class: "sp-grid four" }, stat(tr("balance"), fmt(O.balance)), stat(tr("cost"), w.free_ticket ? "0" : fmt(w.cost)), stat(tr("left"), `${w.spins_left}/${w.daily_limit}`), stat(tr("total"), fmt(st.total_spins))),
      h("div", { class: "sp-grid four" }, stat(tr("won"), fmt(st.rewards_won)), stat(tr("pending"), fmt(st.pending)), stat(tr("approved"), fmt(st.approved)), stat(tr("delivery"), "—")),
      h("div", { style: { fontWeight: 800, margin: "12px 0 4px" } }, tr(w.show_probabilities ? "prizes" : "prizes_only")),
      ...w.prizes.map((p) => h("div", { class: "sp-row", style: p.sold_out ? { opacity: ".5" } : {} }, h("span", { class: "sp-dot", style: { background: p.color } }), h("span", { style: { fontSize: "20px" } }, p.icon),
        h("div", { style: { flex: 1, minWidth: 0 } }, h("div", { style: { fontWeight: 700 } }, p.name), h("div", { class: "sp-muted" }, (p.delivery_mode === "auto" ? "⚡ " + tr("instant") : "👤 " + tr("review")) + (p.sold_out ? " · " + tr("soldout") : "") + (p.description ? " · " + p.description : ""))),
        p.probability != null ? h("div", { style: { fontWeight: 800 } }, p.probability + "%") : null)));
  }
  const stat = (k, v) => h("div", { class: "sp-card" }, h("div", { class: "sp-k" }, k), h("div", { class: "sp-v" }, v));

  async function doSpin(w, wheelEl, btn) {
    if (spinning) return;
    spinning = true; btn.disabled = true; btn.firstChild.textContent = tr("spinning"); haptic.press();
    reqId = reqId || uuid();                    // a lost response is retried with the SAME id, so the server never charges twice
    let r;
    try { r = await api.spinDo(w.id, reqId); reqId = null; }
    catch (e) { if (!(e && (e.code === "network" || e.status >= 500))) reqId = null; fail(e); spinning = false; btn.disabled = false; btn.firstChild.textContent = tr("spin"); return; }
    rot = landing(rot, r.segment_index, w.prizes.length, Math.random() * 2 - 1);
    wheelEl.style.transform = `rotate(${rot}deg)`;
    await sleep(5400);
    spinning = false;
    O.balance = r.balance; try { patchUser({ balance: r.balance }); } catch (_) {}
    w.spins_left = Math.max(0, w.spins_left - 1); w.spins_today += 1; if (r.free) w.free_ticket = false;
    resultSheet(r);
    api.spinOverview().then((o) => { O = o; if (tab === "wheel" && !spinning) { const el = wrap.querySelector(".sp-stage"); if (!el) return; draw(); } }).catch(() => {});
  }

  function resultSheet(r) {
    const win = r.prize.type !== "none", c = r.claim;
    try { if (win) { confetti(120); haptic.ok(); } else haptic.warn(); } catch (_) { /* celebration is cosmetic: never block the result */ }
    sheet((s) => s.render(h("div", { class: "sp-res" }, h("div", { class: "big" }, win ? r.prize.icon : "😅"), h("div", { style: { fontSize: "13px", opacity: ".8", marginTop: "6px" } }, win ? tr("win") : tr("lose")),
      h("div", { style: { fontSize: "22px", fontWeight: 800, margin: "4px 0 8px" } }, win ? r.prize.name : tr("lose_sub")),
      c ? h("div", { class: "sp-card", style: { textAlign: "left" } }, h("div", { class: "sp-muted" }, tr("claim")), h("div", { style: { fontWeight: 800, letterSpacing: "1px" } }, "#" + c.code),
        h("div", { style: { marginTop: "6px" } }, h("span", { class: "sp-badge " + c.status }, c.status === "delivered" ? tr("s_delivered") : tr("s_pending")))) : null,
      r.replay ? h("div", { class: "sp-muted", style: { marginTop: "8px" } }, tr("s_replay")) : null,
      h("button", { class: "sp-btn2", style: { marginTop: "14px" }, onclick: () => s.close() }, tr("close")))));
  }

  // ---- history
  async function loadHist(reset) {
    if (reset) hist = { ...hist, page: 0, items: [], more: false };
    try { const r = await api.spinHistory({ status: hist.status, page: hist.page }); hist.items = hist.items.concat(r.items); hist.more = r.more; } catch (e) { fail(e); }
    if (tab === "history") draw();
  }
  function histTab() {
    const filters = ["all", "pending", "approved", "delivered", "rejected", "expired"];
    const label = (k) => (k === "all" ? tr("all") : k === "pending" ? tr("st_pending") : k === "approved" ? tr("st_approved") : tr(k));
    return h("div", null, h("div", { class: "sp-tabs" }, ...filters.map((k) => h("button", { class: "sp-chip" + (hist.status === k ? " on" : ""), onclick: () => { hist.status = k; loadHist(true); } }, label(k)))),
      ...(hist.items.length ? hist.items.map((x) => h("div", { class: "sp-row" }, h("span", { style: { fontSize: "22px" } }, x.icon || "🎁"),
        h("div", { style: { flex: 1, minWidth: 0 } }, h("div", { style: { fontWeight: 700 } }, x.prize), h("div", { class: "sp-muted" }, new Date(x.at).toLocaleString() + " · " + x.wheel + " · " + tr("spent") + " " + (x.free ? tr("free_tag") : fmt(x.spent))),
          h("div", { class: "sp-muted" }, "ID " + x.spin_id.slice(0, 8) + (x.claim ? " · #" + x.claim.code : "") + " · " + (x.delivery_mode === "auto" ? tr("mode_auto") : tr("mode_manual")) + (x.claim && x.claim.reject_reason ? " · " + x.claim.reject_reason : ""))),
        x.claim ? h("span", { class: "sp-badge " + x.claim.status }, label(x.claim.status)) : null)) : [h("div", { class: "sp-muted", style: { textAlign: "center", padding: "20px" } }, tr("nohist"))]),
      hist.more ? h("button", { class: "sp-btn2", style: { marginTop: "10px" }, onclick: () => { hist.page += 1; loadHist(false); } }, tr("more")) : null);
  }

  draw();
}
