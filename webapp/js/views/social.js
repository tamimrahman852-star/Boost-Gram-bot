// Connected accounts: read-only OAuth links to YouTube / Facebook Pages / Instagram so owners can see their OWN growth.
// Nothing here posts, follows, buys or rewards followers, subscribers, likes or views.
import { h, icon, fmt, sheet, toast, skeleton } from "../ui.js";
import { api } from "../api.js";
import { S, fail } from "../state.js";
import { haptic, openLink, shareLink, confirmDialog, copyText } from "../tg.js";
import { getLang } from "../i18n.js";

const TXT = {
  en: {
    title: "Connected accounts", sub: "See your own growth in one place", read_only: "Read-only access. We never post, follow or message on your behalf, and you can disconnect any time.",
    connect: "Connect", soon: "Soon", reconnect: "Reconnect", off: "Social connections are not enabled yet.", none: "No account connected yet. Connect one to see your growth.",
    followers: "Followers", subscribers: "Subscribers", d7: "7 days", views28: "Views · 28d", reach28: "Reach · 28d", daily: "Daily views", top: "Top content",
    refresh: "Refresh", share: "Share my growth", disconnect: "Disconnect", confirm_dc: "Disconnect this account? Your saved stats will be deleted.", dc_ok: "Disconnected",
    wait: "Open the page that appeared, allow read-only access, then come back here.", refreshed: "Updated", share_text: "{name} · {n} followers. Track your own channel growth here:",
    youtube: "YouTube", meta: "Facebook + Instagram", facebook: "Facebook", instagram: "Instagram", needs: "Reconnect needed", max: "Account limit reached",
    collecting: "Collecting data. Come back tomorrow to see your growth trend.", growth: "{d7} in 7 days ({pct}%){d30}", d30: " · {n} in 30 days",
    stalled: "Growth is flat this week. Post more consistently and reuse what worked in your top content.", best_day: "Your best day for views is {day}. Publish shortly before it.",
    top_share: "Your top video brings {pct}% of recent views. Make more like it.",
    disclaimer: "Numbers come from the official API of each platform and can lag by a day or two.",
    link_title: "Add by link", link_sub: "No login needed. Paste a channel or page link.", link_ph: "youtube.com/@channel or facebook.com/yourpage", link_add: "Add",
    link_added: "Added", link_rm: "Remove", link_rm_confirm: "Remove this link and its saved stats?", link_rm_ok: "Removed", link_limit: "Link limit reached",
    clicks: "Clicks", uniques: "Unique visitors", clicks30: "Clicks · {n} days", gained: "Gained since added", tracked: "Your tracked link", copy: "Copy link", copied: "Copied", open_page: "Open page",
    tracked_hint: "Send visitors through this link and every click is counted. Add ?s=name to label a source.", sources: "Sources", links_none: "No link added yet.",
    since_added: "Since you added it: {gained} followers from {clicks} clicks.", per_click: "About {pct} new followers per 100 clicks.",
    no_public_stats: "Public follower numbers are not available for this platform, so clicks are tracked. Connect the account (Google or Meta) later to see full analytics.",
    no_clicks: "No clicks yet. Share the tracked link to start counting.", other: "Link",
    bio_title: "Link-in-bio page", bio_sub: "One public page with all your links as buttons. Every click is counted.", bio_on: "Page is on", bio_name: "Page title", bio_save: "Save", bio_saved: "Saved", bio_share: "Copy page link",
  },
  bn: {
    title: "সংযুক্ত অ্যাকাউন্ট", sub: "আপনার নিজের গ্রোথ এক জায়গায় দেখুন", read_only: "শুধু দেখার (read-only) অনুমতি। আমরা আপনার হয়ে পোস্ট, ফলো বা মেসেজ করি না, আর যেকোনো সময় সংযোগ বিচ্ছিন্ন করতে পারবেন।",
    connect: "সংযুক্ত করুন", soon: "শীঘ্রই", reconnect: "আবার সংযুক্ত করুন", off: "সোশ্যাল সংযোগ এখনো চালু হয়নি।", none: "কোনো অ্যাকাউন্ট সংযুক্ত নেই। গ্রোথ দেখতে একটি সংযুক্ত করুন।",
    followers: "ফলোয়ার", subscribers: "সাবস্ক্রাইবার", d7: "৭ দিন", views28: "ভিউ · ২৮ দিন", reach28: "রিচ · ২৮ দিন", daily: "দৈনিক ভিউ", top: "সেরা কনটেন্ট",
    refresh: "রিফ্রেশ", share: "আমার গ্রোথ শেয়ার করুন", disconnect: "বিচ্ছিন্ন করুন", confirm_dc: "অ্যাকাউন্টটি বিচ্ছিন্ন করবেন? জমানো পরিসংখ্যান মুছে যাবে।", dc_ok: "বিচ্ছিন্ন হয়েছে",
    wait: "যে পেজটি খুলেছে সেখানে শুধু দেখার অনুমতি দিন, তারপর এখানে ফিরে আসুন।", refreshed: "আপডেট হয়েছে", share_text: "{name} · {n} ফলোয়ার। আপনার নিজের চ্যানেলের গ্রোথ এখানে ট্র্যাক করুন:",
    youtube: "YouTube", meta: "Facebook + Instagram", facebook: "Facebook", instagram: "Instagram", needs: "আবার সংযুক্ত করতে হবে", max: "অ্যাকাউন্টের সীমা শেষ",
    collecting: "ডেটা জমা হচ্ছে। গ্রোথের ট্রেন্ড দেখতে কাল আবার আসুন।", growth: "৭ দিনে {d7} ({pct}%){d30}", d30: " · ৩০ দিনে {n}",
    stalled: "এই সপ্তাহে গ্রোথ থেমে আছে। নিয়মিত পোস্ট করুন আর সেরা কনটেন্টের মতো আরও বানান।", best_day: "ভিউয়ের জন্য আপনার সেরা দিন {day}। তার একটু আগে পাবলিশ করুন।",
top_share: "আপনার সেরা ভিডিও সাম্প্রতিক ভিউয়ের {pct}% আনছে। এমন আরও বানান।",
    disclaimer: "সংখ্যাগুলো প্রতিটি প্ল্যাটফর্মের অফিসিয়াল API থেকে আসে, এক-দুই দিন দেরি হতে পারে।",
    link_title: "লিংক দিয়ে যোগ করুন", link_sub: "লগইন লাগবে না। চ্যানেল বা পেজের লিংক পেস্ট করুন।", link_ph: "youtube.com/@channel বা facebook.com/yourpage", link_add: "যোগ করুন",
    link_added: "যোগ হয়েছে", link_rm: "মুছুন", link_rm_confirm: "লিংকটি ও জমানো পরিসংখ্যান মুছে ফেলবেন?", link_rm_ok: "মুছে গেছে", link_limit: "লিংকের সীমা শেষ",
    clicks: "ক্লিক", uniques: "আলাদা ভিজিটর", clicks30: "ক্লিক · {n} দিন", gained: "যোগ করার পর বেড়েছে", tracked: "আপনার ট্র্যাকড লিংক", copy: "লিংক কপি", copied: "কপি হয়েছে", open_page: "পেজ খুলুন",
    tracked_hint: "ভিজিটরদের এই লিংক দিয়ে পাঠান, প্রতিটি ক্লিক গোনা হবে। সোর্স চিনতে ?s=নাম যোগ করুন।", sources: "সোর্স", links_none: "এখনো কোনো লিংক যোগ হয়নি।",
    since_added: "যোগ করার পর {clicks} ক্লিকে {gained} ফলোয়ার বেড়েছে।", per_click: "প্রতি ১০০ ক্লিকে প্রায় {pct} নতুন ফলোয়ার।",
    no_public_stats: "এই প্ল্যাটফর্মের পাবলিক ফলোয়ার সংখ্যা পাওয়া যায় না, তাই ক্লিক ট্র্যাক হচ্ছে। পূর্ণ অ্যানালিটিক্সের জন্য পরে অ্যাকাউন্ট (Google বা Meta) সংযুক্ত করুন।",
    no_clicks: "এখনো কোনো ক্লিক নেই। গোনা শুরু করতে ট্র্যাকড লিংক শেয়ার করুন।", other: "লিংক",
    bio_title: "লিংক-ইন-বায়ো পেজ", bio_sub: "আপনার সব লিংক বাটন হিসেবে একটি পাবলিক পেজে। প্রতিটি ক্লিক গোনা হয়।", bio_on: "পেজ চালু", bio_name: "পেজের নাম", bio_save: "সেভ", bio_saved: "সেভ হয়েছে", bio_share: "পেজের লিংক কপি",
  },
};
const tr = (k, p = {}) => ((TXT[getLang()] || TXT.en)[k] ?? TXT.en[k] ?? k).replace(/\{(\w+)\}/g, (_, n) => (p[n] ?? ""));
export const cardTitle = () => tr("title");
export const cardSub = () => tr("sub");

const EMOJI = { youtube: "▶️", facebook: "📘", instagram: "📸", meta: "📘", other: "🔗" };
const signed = (n) => (n == null ? "–" : (n > 0 ? "+" : "") + fmt(n));
const tone = (n) => (n == null || n === 0 ? "" : n > 0 ? " ok" : " warn");

export async function render({ root }) {
  root.append(h("div", { class: "pagehead" }, h("div", { class: "h1" }, tr("title")), h("div", { class: "small muted" }, tr("sub"))));
  const body = h("div", { class: "col gap-lg" }, ...skeleton(2, 90));
  root.append(body);
  let D = null, L = null, B = null;
  const onVisible = () => { if (document.visibilityState === "visible") load(); };       // coming back from the OAuth page
  document.addEventListener("visibilitychange", onVisible);

  async function load() {
    try { D = await api.socialAccounts(); } catch (e) { return body.replaceChildren(h("div", { class: "empty" }, "⚠️")); }
    await loadLinks();
    draw();
  }
  async function connect(provider) {
    haptic.press();
    try { const r = await api.socialConnect(provider); openLink(r.url); toast(tr("wait"), "ok"); } catch (e) { fail(e); }
  }
  async function loadLinks() {
    if (!D.links_enabled) { L = null; return; }
    try { L = await api.socialLinks(); } catch (e) { L = null; }
    try { B = await api.socialBio(); } catch (e) { B = null; }
  }
  async function addLink(input, btn) {
    const url = input.value.trim();
    if (!url) return;
    btn.disabled = true;
    try { await api.socialLinkAdd(url); input.value = ""; toast(tr("link_added"), "ok"); await loadLinks(); draw(); } catch (e) { fail(e); btn.disabled = false; }
  }
  function linksSection() {
    if (!D.links_enabled) return null;
    const input = h("input", { class: "input", type: "url", placeholder: tr("link_ph"), autocomplete: "off", style: { flex: 1 } });
    const btn = h("button", { class: "btn sm", onclick: () => addLink(input, btn) }, tr("link_add"));
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") addLink(input, btn); });
    const items = (L && L.items) || [];
    return h("div", { class: "col" },
      h("div", { class: "h3" }, "🔗 " + tr("link_title")), h("div", { class: "small muted" }, tr("link_sub")),
      h("div", { class: "row", style: { gap: "8px" } }, input, btn),
      items.length ? h("div", { class: "col" }, ...items.map(linkCard)) : h("div", { class: "small muted center" }, tr("links_none")),
      bioBox());
  }
  function bioBox() {
    if (!B || !(L && L.items && L.items.length)) return null;
    const name = h("input", { class: "input", value: B.title, maxlength: 80, placeholder: tr("bio_name"), style: { flex: 1 } });
    const save = async (patch) => { try { B = await api.socialBioSet(patch); toast(tr("bio_saved"), "ok"); draw(); } catch (e) { fail(e); } };
    return h("div", { class: "card flat col" },
      h("div", { class: "h3" }, "🌐 " + tr("bio_title")), h("div", { class: "small muted" }, tr("bio_sub")),
      h("label", { class: "row", style: { gap: "8px" } }, h("input", { type: "checkbox", checked: B.enabled, onchange: (e) => save({ enabled: e.target.checked, title: name.value }) }), h("span", null, tr("bio_on"))),
      h("div", { class: "row", style: { gap: "8px" } }, name, h("button", { class: "btn sm sec", onclick: () => save({ title: name.value }) }, tr("bio_save"))),
      B.enabled && B.url ? h("div", { class: "col" }, h("div", { class: "small", style: { wordBreak: "break-all" } }, B.url),
        h("button", { class: "btn sm sec", onclick: async () => { if (await copyText(B.url)) toast(tr("copied"), "ok"); } }, icon("copy", 16), " " + tr("bio_share"))) : null);
  }
  function linkCard(l) {
    return h("div", { class: "card tap", onclick: () => linkDetail(l, async () => { await loadLinks(); draw(); }) }, h("div", { class: "row" },
      h("div", { class: "ico g2" }, EMOJI[l.provider] || EMOJI.other), h("div", { class: "grow" }, h("div", { class: "h3 ellipsis" }, l.name), h("div", { class: "small muted" }, tr(l.provider) + (l.username ? " · " + l.username : ""))),
      h("div", { style: { textAlign: "right" } }, h("div", { class: "h3 num" }, fmt(l.clicks)), h("span", { class: "tag" + tone(l.gained) }, l.has_stats && l.gained != null ? signed(l.gained) : tr("clicks")))));
  }
  function draw() {
    const links = linksSection();
    if (!D.enabled) return body.replaceChildren(...(links ? [links] : [h("div", { class: "card center" }, h("div", { class: "small muted" }, tr("off")))]));
    const full = D.items.length >= D.max;
    body.replaceChildren(
      links,
      h("div", { class: "small muted" }, "🔒 " + tr("read_only")),
      D.items.length ? h("div", { class: "col" }, ...D.items.map(accountCard)) : h("div", { class: "empty" }, h("div", { class: "big" }, "📊"), h("div", { class: "small muted" }, tr("none"))),
      h("div", { class: "col" }, ...D.providers.map((p) => h("div", { class: "card flat" }, h("div", { class: "row" },
        h("div", { class: "ico g1" }, EMOJI[p.id]), h("div", { class: "grow" }, h("div", { class: "h3" }, tr(p.id))),
        h("button", { class: "btn sm", disabled: !p.enabled || full, onclick: () => connect(p.id) }, !p.enabled ? tr("soon") : full ? tr("max") : tr("connect")))))),
      h("div", { class: "tiny muted center" }, tr("disclaimer")));
  }
  function accountCard(a) {
    const bad = a.status !== "active";
    return h("div", { class: "card tap", onclick: () => (bad ? connect(a.provider === "youtube" ? "youtube" : "meta") : detail(a, load)) }, h("div", { class: "row" },
      h("div", { class: "ico g2" }, EMOJI[a.provider]), h("div", { class: "grow" }, h("div", { class: "h3 ellipsis" }, a.name), h("div", { class: "small muted" }, tr(a.provider) + (a.username ? " · " + a.username : ""))),
      bad ? h("span", { class: "tag warn" }, tr("reconnect")) : h("div", { style: { textAlign: "right" } }, h("div", { class: "h3 num" }, fmt(a.followers)), h("span", { class: "tag" + tone(a.delta7) }, signed(a.delta7)))));
  }
  await load();
  return () => document.removeEventListener("visibilitychange", onVisible);
}

function lineChart(series) {
  if (series.length < 2) return null;
  const W = 300, H = 80, vs = series.map((p) => p.f), min = Math.min(...vs), max = Math.max(...vs), span = Math.max(1, max - min);
  const pts = series.map((p, i) => `${((i / (series.length - 1)) * W).toFixed(1)},${(H - 6 - ((p.f - min) / span) * (H - 12)).toFixed(1)}`).join(" ");
  const el = h("div", { style: { margin: "12px 0 4px" } });
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" preserveAspectRatio="none"><polyline points="${pts}" fill="none" stroke="var(--gold, #ffc24a)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  return el;
}

function bars(daily) {
  if (!daily.length) return null;
  const max = Math.max(1, ...daily.map((x) => x.v));
  return h("div", { class: "row", style: { alignItems: "flex-end", gap: "2px", height: "60px", margin: "8px 0 4px" } },
    ...daily.map((x) => h("div", { title: x.d + ": " + x.v, style: { flex: 1, height: Math.max(3, (x.v / max) * 60) + "px", background: "var(--gold, #ffc24a)", borderRadius: "2px" } })));
}

const kpi = (v, k) => h("div", { class: "stat center" }, h("div", { class: "v num" }, v), h("div", { class: "k" }, k));

function insightText(i) {
  const lang = getLang() === "bn" ? "bn" : "en";
  if (i.k === "growth") return tr("growth", { d7: signed(i.d7), pct: i.pct, d30: i.d30 == null ? "" : tr("d30", { n: signed(i.d30) }) });
  if (i.k === "best_day") return tr("best_day", { day: new Intl.DateTimeFormat(lang, { weekday: "long" }).format(new Date(2024, 0, 1 + i.wd)) });
  if (i.k === "top_share") return tr("top_share", { pct: i.pct });
  return tr(i.k);
}

function detail(a, reload) {
  sheet((s) => {
    const box = h("div", null, h("div", { class: "h2" }, a.name), ...skeleton(2, 90));
    s.render(box);
    const show = (d) => {
      const acc = d.account, subs = acc.provider === "youtube";
      const share = () => shareLink(`https://t.me/${S.config.bot_username}?start=ref_${S.user.referral_code}`, tr("share_text", { name: acc.name, n: fmt(acc.followers) }));
      const refresh = h("button", { class: "btn sec grow", onclick: async () => {
        refresh.disabled = true;
        try { const r = await api.socialRefresh(acc.id); show(r); toast(tr("refreshed"), "ok"); } catch (e) { fail(e); refresh.disabled = false; }
      } }, icon("refresh", 16), " " + tr("refresh"));
      const drop = h("button", { class: "btn sec grow", onclick: async () => {
        if (!(await confirmDialog(tr("confirm_dc")))) return;
        try { await api.socialDisconnect(acc.id); toast(tr("dc_ok"), "ok"); s.close(); reload(); } catch (e) { fail(e); }
      } }, icon("trash", 16), " " + tr("disconnect"));
      box.replaceChildren(
        h("div", { class: "h2" }, EMOJI[acc.provider] + " " + acc.name),
        h("div", { class: "grid3 mt" }, kpi(fmt(acc.followers), subs ? tr("subscribers") : tr("followers")), kpi(signed(acc.delta7), tr("d7")), kpi(fmt(d.views28), acc.provider === "instagram" ? tr("reach28") : tr("views28"))),
        lineChart(d.followers), bars(d.daily) && h("div", { class: "small muted" }, tr("daily")), bars(d.daily),
        ...d.insights.map((i) => h("div", { class: "card flat", style: { marginTop: "8px" } }, h("div", { class: "small" }, "💡 " + insightText(i)))),
        d.top.length ? h("div", { class: "h3", style: { marginTop: "14px" } }, tr("top")) : null,
        ...d.top.map((t) => h("div", { class: "row between small tap", style: { padding: "8px 0" }, onclick: () => t.url && openLink(t.url) }, h("span", { class: "ellipsis" }, t.title), h("span", { class: "num muted" }, fmt(t.value)))),
        h("div", { class: "row", style: { gap: "8px", marginTop: "14px" } }, refresh, drop),
        h("button", { class: "btn", style: { marginTop: "8px", width: "100%" }, onclick: share }, icon("share", 16), " " + tr("share")));
    };
    api.socialAnalytics(a.id).then(show).catch((e) => { fail(e); s.close(); });
  });
}

function clickBars(clicks) {
  if (!clicks.length) return null;
  const max = Math.max(1, ...clicks.map((x) => x.c));
  return h("div", { class: "row", style: { alignItems: "flex-end", gap: "2px", height: "60px", margin: "8px 0 4px" } },
    ...clicks.map((x) => h("div", { title: x.d + ": " + x.c, style: { flex: 1, height: Math.max(3, (x.c / max) * 60) + "px", background: "var(--gold, #ffc24a)", borderRadius: "2px" } })));
}

function linkInsight(i) {
  if (i.k === "since_added") return tr("since_added", { gained: signed(i.gained), clicks: fmt(i.clicks) });
  if (i.k === "per_click") return tr("per_click", { pct: i.pct });
  return tr(i.k);
}

function linkDetail(l, reload) {
  sheet((s) => {
    const box = h("div", null, h("div", { class: "h2" }, l.name), ...skeleton(2, 90));
    s.render(box);
    const show = (d) => {
      const x = d.link;
      const copy = h("button", { class: "btn sec grow", onclick: async () => { if (await copyText(x.tracked_url)) toast(tr("copied"), "ok"); } }, icon("copy", 16), " " + tr("copy"));
      const open = h("button", { class: "btn sec grow", onclick: () => openLink(x.url) }, tr("open_page"));
      const refresh = x.has_stats ? h("button", { class: "btn sec grow", onclick: async () => {
        refresh.disabled = true;
        try { show(await api.socialLinkRefresh(x.id)); toast(tr("refreshed"), "ok"); } catch (e) { fail(e); refresh.disabled = false; }
      } }, icon("refresh", 16), " " + tr("refresh")) : null;
      const drop = h("button", { class: "btn sec grow", onclick: async () => {
        if (!(await confirmDialog(tr("link_rm_confirm")))) return;
        try { await api.socialLinkRemove(x.id); toast(tr("link_rm_ok"), "ok"); s.close(); reload(); } catch (e) { fail(e); }
      } }, icon("trash", 16), " " + tr("link_rm"));
      const kp = [kpi(fmt(x.clicks), tr("clicks")), kpi(fmt(d.uniques_window), tr("uniques"))];
      if (x.has_stats) kp.push(kpi(signed(x.gained), tr("gained")));
      box.replaceChildren(
        h("div", { class: "h2" }, (EMOJI[x.provider] || EMOJI.other) + " " + x.name),
        h("div", { class: "grid3 mt" }, ...kp),
        x.has_stats && x.followers != null ? h("div", { class: "small muted", style: { marginTop: "6px" } }, tr(x.provider === "youtube" ? "subscribers" : "followers") + ": " + fmt(x.followers)) : null,
        h("div", { class: "small muted", style: { marginTop: "10px" } }, tr("clicks30", { n: d.clicks.length })), clickBars(d.clicks),
        x.has_stats ? lineChart(d.followers) : null,
        ...d.insights.map((i) => h("div", { class: "card flat", style: { marginTop: "8px" } }, h("div", { class: "small" }, "💡 " + linkInsight(i)))),
        d.sources.length ? h("div", { class: "h3", style: { marginTop: "14px" } }, tr("sources")) : null,
        ...d.sources.map((r) => h("div", { class: "row between small", style: { padding: "6px 0" } }, h("span", { class: "ellipsis" }, r.s), h("span", { class: "num muted" }, fmt(r.c)))),
        h("div", { class: "h3", style: { marginTop: "14px" } }, tr("tracked")),
        h("div", { class: "small", style: { wordBreak: "break-all", margin: "4px 0" } }, x.tracked_url),
        h("div", { class: "tiny muted" }, tr("tracked_hint")),
        h("div", { class: "row", style: { gap: "8px", marginTop: "12px" } }, copy, open),
        h("div", { class: "row", style: { gap: "8px", marginTop: "8px" } }, ...(refresh ? [refresh] : []), drop));
    };
    api.socialLinkAnalytics(l.id).then(show).catch((e) => { fail(e); s.close(); });
  });
}
