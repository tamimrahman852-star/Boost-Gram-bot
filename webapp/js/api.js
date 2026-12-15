// API client. Real backend contract is documented in webapp/API.md.
// When the app is opened outside Telegram (or with ?mock=1) a full in-browser mock is used so the
// whole UI can be demoed and designed without a backend.
import { initData, inTelegram } from "./tg.js";
import * as mock from "./mock.js";

export const demo = !inTelegram || new URLSearchParams(location.search).has("mock");
const BASE = (window.BG_API_BASE || "/api").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(code, message, status) { super(message || code); this.code = code; this.status = status; }
}

async function req(method, path, body) {
  const headers = { Authorization: "tma " + initData };
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  try { res = await fetch(BASE + path, { method, headers, body: payload }); }
  catch (_) { throw new ApiError("network", "Network error", 0); }
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty */ }
  if (!res.ok) throw new ApiError((data && (data.code || data.detail?.code)) || "error", (data && (data.message || data.detail?.message || (typeof data.detail === "string" ? data.detail : ""))) || "Request failed", res.status);
  return data;
}
const qs = (o) => { const p = new URLSearchParams(); Object.entries(o || {}).forEach(([k, v]) => v != null && v !== "" && p.set(k, v)); const s = p.toString(); return s ? "?" + s : ""; };

const real = {
  bootstrap: (startParam) => req("GET", "/bootstrap" + qs({ start: startParam })),
  tasks: (type, cursor) => req("GET", "/tasks" + qs({ type, cursor })),
  startTask: (id) => req("POST", `/tasks/${id}/start`),
  verifyTask: (id, token) => req("POST", `/tasks/${id}/verify`, { token }),
  submitProof: (id, blob) => { const f = new FormData(); f.append("file", blob, "proof.jpg"); return req("POST", `/tasks/${id}/proof`, f); },
  campaigns: () => req("GET", "/campaigns"),
  resolveTarget: (type, link) => req("POST", "/campaigns/resolve", { type, link }),
  createCampaign: (data) => req("POST", "/campaigns", data),
  campaignAction: (id, action) => req("POST", `/campaigns/${id}/${action}`),
  reviews: () => req("GET", "/proofs/review").then((r) => { r.items.forEach((p) => { if (p.image && p.image.startsWith("/api/")) p.image = BASE + p.image.slice(4); }); return r; }),
  reviewAction: (id, action) => req("POST", `/proofs/${id}/${action}`),
  history: (cursor, kind) => req("GET", "/wallet/history" + qs({ cursor, kind })),
  requests: () => req("GET", "/wallet/requests"),
  deposit: ({ method, amount_bdt, trx_id, blob }) => { const f = new FormData(); f.append("method", method); f.append("amount_bdt", amount_bdt); f.append("trx_id", trx_id); f.append("screenshot", blob, "pay.jpg"); return req("POST", "/deposits", f); },
  withdraw: (data) => req("POST", "/withdrawals", data),
  redeemVoucher: (code) => req("POST", "/vouchers/redeem", { code }),
  createCheck: (data) => req("POST", "/checks", data),
  redeemCheck: (code, password) => req("POST", "/checks/redeem", { code, password }),
  referrals: () => req("GET", "/referrals"),
  saveSettings: (data) => req("POST", "/settings", data),
  portalLink: () => req("POST", "/portal/link"),
  perks: () => req("GET", "/growth/perks"),
  streak: () => req("POST", "/growth/streak"),
  spin: () => req("POST", "/growth/spin"),
  buyPass: (kind) => req("POST", "/growth/pass", { kind }),
  feature: (cid, days) => req("POST", "/growth/feature/" + cid, { days }),
  analytics: () => req("GET", "/growth/analytics"),
  analyticsOne: (cid) => req("GET", "/growth/analytics/" + cid),
  tonInfo: () => req("GET", "/ton"),
  tonCheck: () => req("POST", "/ton/check"),
  depositStars: (stars) => req("POST", "/deposits/stars", { stars }),
  // ads marketplace
  adChannels: () => req("GET", "/channels"),
  adAddChannel: (data) => req("POST", "/channels", data),
  adChannelStats: (id, days) => req("GET", `/channels/${id}/stats` + qs({ days })),
  adChannelUpdate: (id, data) => req("POST", `/channels/${id}/update`, data),
  adChannelAction: (id, action) => req("POST", `/channels/${id}/${action}`),
  adEstimate: (o) => req("GET", "/ads/estimate" + qs(o)),
  adCampaigns: () => req("GET", "/ads/campaigns"),
  adCreateCampaign: ({ blob, ...o }) => { const f = new FormData(); Object.entries(o).forEach(([k, v]) => f.append(k, v)); if (blob) f.append("media", blob, (blob.type || "").startsWith("video") ? "ad.mp4" : "ad.jpg"); return req("POST", "/ads/campaigns", f); },
  adPreview: ({ blob, ...o }) => { const f = new FormData(); Object.entries(o).forEach(([k, v]) => f.append(k, v)); if (blob) f.append("media", blob, (blob.type || "").startsWith("video") ? "ad.mp4" : "ad.jpg"); return req("POST", "/ads/preview", f); },
  adPreviewCampaign: (id) => req("POST", `/ads/preview/${id}`),
  adExport: (id) => req("GET", `/ads/campaigns/${id}/export`),
  adCampaign: (id, days) => req("GET", `/ads/campaigns/${id}` + qs({ days })),
  adCampaignAction: (id, action, body) => req("POST", `/ads/campaigns/${id}/${action}`, body),
  // connected social accounts (read-only analytics)
  socialAccounts: () => req("GET", "/social/accounts"),
  socialConnect: (provider) => req("POST", "/social/connect", { provider }),
  socialAnalytics: (id) => req("GET", `/social/accounts/${id}/analytics`),
  socialRefresh: (id) => req("POST", `/social/accounts/${id}/refresh`),
  socialDisconnect: (id) => req("POST", `/social/accounts/${id}/disconnect`),
  // link mode: paste a public channel / page link, get a tracked link
  socialLinks: () => req("GET", "/social/links"),
  socialLinkAdd: (url) => req("POST", "/social/links", { url }),
  socialLinkAnalytics: (id, days) => req("GET", `/social/links/${id}/analytics` + qs({ days })),
  socialLinkRefresh: (id) => req("POST", `/social/links/${id}/refresh`),
  socialLinkRemove: (id) => req("POST", `/social/links/${id}/remove`),
  socialBio: () => req("GET", "/social/bio"),
  socialBioSet: (o) => req("POST", "/social/bio", o),
  // marketplace (prices are computed on the server)
  marketHome: () => req("GET", "/market/home"),
  marketLegal: () => req("GET", "/market/legal"),
  // lucky spin
  spinOverview: () => req("GET", "/spin/overview"),
  spinDo: (wid, request_id) => req("POST", `/spin/wheels/${wid}/spin`, { request_id }),
  spinHistory: (p) => req("GET", "/spin/history" + qs(p || {})),
  spinAdminOverview: () => req("GET", "/spin/admin/overview"),
  spinAdminSetting: (key, value) => req("POST", "/spin/admin/settings", { key, value }),
  spinAdminWheel: (id) => req("GET", `/spin/admin/wheels/${id}`),
  spinAdminCreate: (b) => req("POST", "/spin/admin/wheels", b),
  spinAdminUpdate: (id, b) => req("POST", `/spin/admin/wheels/${id}`, b),
  spinAdminStatus: (id, status) => req("POST", `/spin/admin/wheels/${id}/status`, { status }),
  spinAdminDelete: (id) => req("POST", `/spin/admin/wheels/${id}/delete`),
  spinAdminSim: (id, n) => req("POST", `/spin/admin/wheels/${id}/simulate`, { n }),
  spinAdminOdds: (show) => req("POST", "/spin/admin/probabilities", { show }),
  spinAdminUserLimit: (b) => req("POST", "/spin/admin/user-limit", b),
  spinAdminClaims: (p) => req("GET", "/spin/admin/claims" + qs(p || {})),
  spinAdminClaim: (id) => req("GET", `/spin/admin/claims/${id}`),
  spinClaimApprove: (id) => req("POST", `/spin/admin/claims/${id}/approve`),
  spinClaimReject: (id, reason) => req("POST", `/spin/admin/claims/${id}/reject`, { reason }),
  spinClaimDeliver: (id) => req("POST", `/spin/admin/claims/${id}/deliver`),
  spinClaimNote: (id, note) => req("POST", `/spin/admin/claims/${id}/note`, { note }),
  spinAdminAnalytics: (days) => req("GET", "/spin/admin/analytics" + qs({ days })),
  spinAdminLogs: () => req("GET", "/spin/admin/logs"),
  marketUpload: (blob, kind) => { const f = new FormData(); f.append("file", blob, kind === "video" ? "p.mp4" : "p.jpg"); return req("POST", "/market/media", f); },
  marketProducts: (p) => req("GET", "/market/products" + qs(p || {})),
  marketProduct: (id) => req("GET", `/market/products/${id}`),
  marketMyProducts: () => req("GET", "/market/my/products"),
  marketCreate: (b) => req("POST", "/market/products", b),
  marketUpdate: (id, b) => req("POST", `/market/products/${id}`, b),
  marketStatus: (id, status) => req("POST", `/market/products/${id}/status`, { status }),
  marketBuy: (id) => req("POST", `/market/products/${id}/buy`),
  marketPremiumBuy: (plan) => req("POST", "/market/premium/buy", { plan }),
  marketOrders: (role) => req("GET", "/market/orders" + qs({ role })),
  marketOrder: (id) => req("GET", `/market/orders/${id}`),
  marketDeliver: (id, b) => req("POST", `/market/orders/${id}/deliver`, b),
  marketConfirm: (id) => req("POST", `/market/orders/${id}/confirm`),
  marketDispute: (id, reason) => req("POST", `/market/orders/${id}/dispute`, { reason }),
  marketAdminConfig: () => req("GET", "/market/admin/config"),
  marketAdminSet: (key, value) => req("POST", "/market/admin/config", { key, value }),
  marketAdminDisputes: () => req("GET", "/market/admin/disputes"),
  marketAdminResolve: (order_id, action) => req("POST", "/market/admin/resolve", { order_id, action }),
  marketAdminEvents: () => req("GET", "/market/admin/events"),
};

// Demo mode (outside Telegram): small in-browser stand-in so the screen can be designed without a backend.
const demoSocial = (() => {
  const day = (i) => new Date(Date.now() - (27 - i) * 864e5).toISOString().slice(0, 10);
  const acc = { id: "demo-yt", provider: "youtube", name: "Demo Channel", username: "@demo", status: "active", followers: 1500, delta7: 28, last_sync: null };
  const lnk = { id: "demo-l", provider: "youtube", name: "Demo Channel", username: "@demo", url: "https://www.youtube.com/@demo", tracked_url: "https://example.com/go/abc123", has_stats: true, ad_buttons: [{ goal: "subscribe", text: "🔔 Subscribe", url: "https://example.com/go/abc123?s=ad&g=sub" }, { goal: "visit", text: "▶️ Watch videos", url: "https://example.com/go/abc123?s=ad" }], clicks: 410, followers: 884, gained: 84, added: day(10) };
  return {
    socialAccounts: async () => ({ enabled: true, links_enabled: true, yt_stats: true, max: 10, providers: [{ id: "youtube", label: "YouTube", enabled: true }, { id: "meta", label: "Facebook + Instagram", enabled: false }], items: [acc] }),
    socialConnect: async () => ({ url: "https://example.com" }),
    socialAnalytics: async () => ({ account: acc, followers: Array.from({ length: 28 }, (_, i) => ({ d: day(i), f: 1360 + i * 5 })), views28: 4200,
      posts: 40, daily: Array.from({ length: 28 }, (_, i) => ({ d: day(i), v: 100 + (i % 7) * 25 })), top: [{ id: "v1", title: "My best video", value: 900, url: "https://youtu.be/v1" }],
      insights: [{ k: "growth", d7: 28, d30: 140, pct7: 1.9 }, { k: "best_day", wd: 5 }, { k: "top_share", pct: 21 }] }),
    socialRefresh: async () => ({ ok: true, ...(await demoSocial.socialAnalytics()) }),
    socialDisconnect: async () => ({ ok: true }),
    socialLinks: async () => ({ max: 20, items: [lnk] }),
    socialLinkAdd: async () => lnk,
    socialLinkAnalytics: async () => ({ link: lnk, followers: Array.from({ length: 14 }, (_, i) => ({ d: day(i + 14), f: 800 + i * 6 })),
      clicks: Array.from({ length: 30 }, (_, i) => ({ d: day(i - 2), c: 5 + (i % 6) * 4, u: 4 + (i % 5) * 3 })), clicks_total_window: 410, uniques_window: 320,
      sources: [{ s: "ads", c: 220 }, { s: "bot", c: 120 }], insights: [{ k: "since_added", gained: 84, clicks: 410 }, { k: "per_click", pct: 20.5 }] }),
    socialLinkRefresh: async () => ({ ok: true, ...(await demoSocial.socialLinkAnalytics()) }),
    socialLinkRemove: async () => ({ ok: true }),
    socialBio: async () => ({ enabled: true, title: "My links", url: "https://example.com/b/demo1234" }),
    marketHome: async () => ({ admin: false, categories: ["templates", "ebooks", "graphics", "other"], balance: 0, premium: { active: false }, monthly: { price: 500, list_price: 500, discount_pct: 0, days: 30 }, yearly: { price: 4200, list_price: 6000, discount_pct: 30, days: 365 } }),
    marketLegal: async () => ({ terms: [["Demo", "Demo mode"]], privacy: [["Demo", "Demo mode"]] }),
    spinOverview: async () => ({ enabled: true, maintenance: false, balance: 0, admin: false, wheels: [], stats: { total_spins: 0, rewards_won: 0, pending: 0, approved: 0 } }),
    spinHistory: async () => ({ items: [], more: false }),
    marketUpload: async () => ({ id: "demo", kind: "image", url: "" }),
    marketProducts: async () => ({ items: [], more: false }), marketMyProducts: async () => ({ items: [] }), marketOrders: async () => ({ items: [] }),
    socialBioSet: async (o) => ({ enabled: o.enabled ?? true, title: o.title ?? "My links", url: "https://example.com/b/demo1234" }),
  };
})();

export const api = demo ? Object.assign(mock.api, demoSocial) : real;
