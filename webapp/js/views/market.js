// Marketplace: browse and buy digital products with Telegram Stars (held in escrow), Premium Seller subscription, seller tools,
// order / escrow log, terms and (for admins) pricing controls. All prices are computed on the server.
import { h, icon, fmt, sheet, toast, skeleton, compressImage } from "../ui.js";
import { api } from "../api.js";
import { fail } from "../state.js";
import { haptic, openLink, openInvoice, confirmDialog } from "../tg.js";
import { getLang } from "../i18n.js";

const TXT = {
  en: { title: "Marketplace", sub: "Digital products, paid with Stars in escrow", shop: "Shop", orders: "Orders", sell: "Sell", terms: "Terms", admin: "Admin",
    search: "Search products", all: "All", none: "Nothing here yet.", buy: "Buy", sold: "sold", escrow: "Your payment is held in escrow until you confirm delivery.", paid: "Paid. Your order is in escrow.", cancelled: "Payment was not completed.",
    purchases: "Purchases", sales: "Sales", confirm: "Confirm & release payment", confirm_q: "Release the payment to the seller? This cannot be undone.", dispute: "Open dispute", dispute_ph: "Describe the problem (at least 10 characters)", send: "Send",
    deliver: "Deliver", delivery_text: "Delivery message", delivery_link: "Delivery link (https://…)", delivered: "Delivered", released: "Payment released", disputed: "Dispute opened", your_share: "Your share",
    prem_title: "Premium Seller", prem_active: "Active until", prem_off: "Not active. Subscribe to list products.", monthly: "Monthly", yearly: "Yearly", renew: "Renew", subscribe: "Subscribe", off_pct: "off", balance: "Seller balance",
    new_product: "New product", edit: "Edit", pause: "Pause", activate: "Activate", remove: "Remove", remove_q: "Remove this product?", my_products: "My products", save: "Save", saved: "Saved",
    f_title: "Title", f_desc: "Description", f_cat: "Category", f_price: "Price (Stars)", f_notes: "Delivery notes (private, shown after purchase)", f_ref: "Delivery link (private, https://…)", hidden: "Your listings are hidden until Premium Seller is active.",
    cfg: "Pricing & rules", disputes: "Disputes", events: "Event log", release: "Release to seller", refund: "Refund buyer", resolve_q: "Are you sure? This is logged.", none_disp: "No open disputes.", legal_full: "Open full pages", st: { PENDING_PAYMENT: "Awaiting payment", IN_ESCROW: "In escrow", DELIVERED: "Delivered", COMPLETED: "Completed", DISPUTED: "Disputed", REFUNDED: "Refunded", CANCELLED: "Cancelled" },
    auto: "Auto-release at",
    f_media: "Preview media (buyers see it before ordering)", add_photo: "Add photo", add_video: "Add video", photos: "photos", video: "video", f_purl: "Product page link (public, https://…)", f_demo: "Live demo link (public, https://…)",
    open_product: "Product page", open_demo: "Live demo", link_warn: "Links are provided by the seller. Open them at your own risk.", uploading: "Uploading…", video_big: "Video must be 20 MB or smaller (MP4/MOV).", image_big: "Image is too large.", media_hint: "Up to 3 photos and 1 video." },
  bn: { title: "মার্কেটপ্লেস", sub: "ডিজিটাল পণ্য, Stars-এ এসক্রো সুরক্ষায়", shop: "শপ", orders: "অর্ডার", sell: "বিক্রি", terms: "শর্তাবলী", admin: "অ্যাডমিন",
    search: "পণ্য খুঁজুন", all: "সব", none: "এখনো কিছু নেই।", buy: "কিনুন", sold: "বিক্রি", escrow: "ডেলিভারি নিশ্চিত না করা পর্যন্ত আপনার পেমেন্ট এসক্রোতে থাকে।", paid: "পেমেন্ট হয়েছে। অর্ডার এসক্রোতে আছে।", cancelled: "পেমেন্ট সম্পন্ন হয়নি।",
    purchases: "ক্রয়", sales: "বিক্রয়", confirm: "নিশ্চিত করে পেমেন্ট ছাড়ুন", confirm_q: "সেলারকে পেমেন্ট ছাড়বেন? এটি ফেরানো যাবে না।", dispute: "বিতর্ক খুলুন", dispute_ph: "সমস্যাটি লিখুন (কমপক্ষে ১০ অক্ষর)", send: "পাঠান",
    deliver: "ডেলিভারি দিন", delivery_text: "ডেলিভারি বার্তা", delivery_link: "ডেলিভারি লিংক (https://…)", delivered: "ডেলিভার হয়েছে", released: "পেমেন্ট ছাড়া হয়েছে", disputed: "বিতর্ক খোলা হয়েছে", your_share: "আপনার অংশ",
    prem_title: "প্রিমিয়াম সেলার", prem_active: "মেয়াদ", prem_off: "সক্রিয় নয়। পণ্য যোগ করতে সাবস্ক্রাইব করুন।", monthly: "মাসিক", yearly: "বার্ষিক", renew: "রিনিউ", subscribe: "সাবস্ক্রাইব", off_pct: "ছাড়", balance: "সেলার ব্যালেন্স",
    new_product: "নতুন পণ্য", edit: "এডিট", pause: "বিরতি", activate: "চালু", remove: "সরান", remove_q: "পণ্যটি সরাবেন?", my_products: "আমার পণ্য", save: "সেভ", saved: "সেভ হয়েছে",
    f_title: "শিরোনাম", f_desc: "বর্ণনা", f_cat: "ক্যাটাগরি", f_price: "দাম (Stars)", f_notes: "ডেলিভারি নোট (গোপন, কেনার পরে দেখা যাবে)", f_ref: "ডেলিভারি লিংক (গোপন, https://…)", hidden: "প্রিমিয়াম সেলার সক্রিয় না হওয়া পর্যন্ত আপনার তালিকা লুকানো।",
    cfg: "দাম ও নিয়ম", disputes: "বিতর্ক", events: "ইভেন্ট লগ", release: "সেলারকে ছাড়ুন", refund: "ক্রেতাকে রিফান্ড", resolve_q: "নিশ্চিত? এটি লগ হবে।", none_disp: "কোনো খোলা বিতর্ক নেই।", legal_full: "পূর্ণ পেজ খুলুন", st: { PENDING_PAYMENT: "পেমেন্টের অপেক্ষা", IN_ESCROW: "এসক্রোতে", DELIVERED: "ডেলিভার হয়েছে", COMPLETED: "সম্পন্ন", DISPUTED: "বিতর্কে", REFUNDED: "রিফান্ড", CANCELLED: "বাতিল" },
    auto: "স্বয়ংক্রিয় ছাড়",
    f_media: "প্রিভিউ মিডিয়া (ক্রেতা অর্ডারের আগে দেখবে)", add_photo: "ছবি যোগ", add_video: "ভিডিও যোগ", photos: "ছবি", video: "ভিডিও", f_purl: "প্রোডাক্ট পেজের লিংক (পাবলিক, https://…)", f_demo: "লাইভ ডেমো লিংক (পাবলিক, https://…)",
    open_product: "প্রোডাক্ট পেজ", open_demo: "লাইভ ডেমো", link_warn: "লিংকগুলো সেলারের দেওয়া। নিজের ঝুঁকিতে খুলুন।", uploading: "আপলোড হচ্ছে…", video_big: "ভিডিও ২০ MB বা তার কম হতে হবে (MP4/MOV)।", image_big: "ছবিটি অনেক বড়।", media_hint: "সর্বোচ্চ ৩টি ছবি ও ১টি ভিডিও।" },
};
const tr = (k) => (TXT[getLang()] || TXT.en)[k] ?? TXT.en[k];
const st = (s) => (tr("st") || {})[s] || s;
export const cardTitle = () => tr("title");
export const cardSub = () => tr("sub");
const stars = (n) => fmt(n) + " ⭐";
const field = (label, input) => h("label", { class: "col", style: { gap: "4px" } }, h("span", { class: "small muted" }, label), input);
const when = (iso) => (iso ? new Date(iso).toLocaleString() : "");

export async function render({ root }) {
  root.append(h("div", { class: "pagehead" }, h("div", { class: "h1" }, tr("title")), h("div", { class: "small muted" }, tr("sub"))));
  const bar = h("div", { class: "row", style: { gap: "6px", flexWrap: "wrap", margin: "8px 0" } });
  const body = h("div", { class: "col gap-lg" }, ...skeleton(2, 90));
  root.append(bar, body);
  let H = null, tab = "shop", role = "b", cat = "", q = "";
  try { H = await api.marketHome(); } catch (e) { fail(e); return body.replaceChildren(h("div", { class: "empty" }, "⚠️")); }

  const tabs = () => ["shop", "orders", "sell", "terms", ...(H.admin ? ["admin"] : [])];
  function drawBar() { bar.replaceChildren(...tabs().map((k) => h("button", { class: "btn sm " + (k === tab ? "" : "sec"), onclick: () => { tab = k; go(); } }, tr(k)))); }
  async function go() { drawBar(); body.replaceChildren(...skeleton(2, 80)); try { await ({ shop, orders, sell, terms, admin })[tab](); } catch (e) { fail(e); body.replaceChildren(h("div", { class: "empty" }, "⚠️")); } }

  // ---------------------------------------------------------------- shop
  async function shop() {
    const r = await api.marketProducts({ category: cat, q });
    const search = h("input", { class: "input", placeholder: tr("search"), value: q, onkeydown: (e) => { if (e.key === "Enter") { q = e.target.value.trim(); go(); } } });
    const chips = h("div", { class: "row", style: { gap: "6px", flexWrap: "wrap" } }, ...["", ...H.categories].map((c) => h("button", { class: "btn sm " + (c === cat ? "" : "sec"), onclick: () => { cat = c; go(); } }, c || tr("all"))));
    body.replaceChildren(search, chips, ...(r.items.length ? r.items.map(productCard) : [h("div", { class: "small muted center" }, tr("none"))]));
  }
  const productCard = (p) => h("div", { class: "card tap", onclick: () => productSheet(p.id) }, h("div", { class: "row", style: { gap: "10px", alignItems: "flex-start" } },
    p.thumb ? h("img", { src: p.thumb, loading: "lazy", alt: "", style: { width: "64px", height: "64px", objectFit: "cover", borderRadius: "10px", flex: "0 0 auto" } }) : null,
    h("div", { class: "col grow", style: { gap: "2px", minWidth: 0 } }, h("div", { class: "row between" }, h("div", { class: "h3 ellipsis" }, p.title), h("div", { class: "h3 num" }, stars(p.price))),
      h("div", { class: "small muted" }, p.category + " · " + p.sales + " " + tr("sold") + (p.has_video ? " · 🎬" : "") + (p.demo_url ? " · ▶️" : "")), h("div", { class: "small", style: { marginTop: "4px" } }, p.description))));
  function gallery(p) {
    const imgs = (p.media || []).filter((m) => m.kind === "image"), vid = (p.media || []).find((m) => m.kind === "video");
    return h("div", { class: "col", style: { gap: "8px", margin: "8px 0" } },
      imgs.length ? h("div", { class: "row", style: { gap: "8px", overflowX: "auto", paddingBottom: "4px" } }, ...imgs.map((m) => h("img", { src: m.url, loading: "lazy", alt: "", style: { height: "190px", maxWidth: "88%", objectFit: "cover", borderRadius: "12px", flex: "0 0 auto" } }))) : null,
      vid ? h("video", { src: vid.url, controls: true, playsinline: true, preload: "metadata", style: { width: "100%", maxHeight: "260px", borderRadius: "12px", background: "#000" } }) : null);
  }
  function productSheet(id) {
    sheet((s) => {
      s.render(...skeleton(1, 120));
      api.marketProduct(id).then((p) => s.render(h("div", { class: "h2" }, p.title), h("div", { class: "small muted" }, p.category + " · " + stars(p.price) + " · " + p.sales + " " + tr("sold")),
        gallery(p), h("div", { style: { margin: "10px 0", whiteSpace: "pre-wrap" } }, p.description),
        p.product_url || p.demo_url ? h("div", { class: "col", style: { gap: "6px" } }, h("div", { class: "row", style: { gap: "8px", flexWrap: "wrap" } },
          p.product_url ? h("button", { class: "btn sm sec", onclick: () => openLink(p.product_url) }, "🔗 " + tr("open_product")) : null,
          p.demo_url ? h("button", { class: "btn sm sec", onclick: () => openLink(p.demo_url) }, "▶️ " + tr("open_demo")) : null), h("div", { class: "tiny muted" }, "⚠️ " + tr("link_warn"))) : null,
        h("div", { class: "tiny muted", style: { marginTop: "8px" } }, "🔒 " + tr("escrow")),
        p.mine ? null : h("button", { class: "btn", style: { marginTop: "12px", width: "100%" }, onclick: () => buy(p, s) }, tr("buy") + " · " + stars(p.price)))).catch((e) => { fail(e); s.close(); });
    });
  }
  async function buy(p, s) {
    haptic.press();
    try {
      const r = await api.marketBuy(p.id);
      openInvoice(r.link, (status) => { if (status === "paid") { toast(tr("paid"), "ok"); s.close(); tab = "orders"; role = "b"; go(); } else if (status !== "pending") toast(tr("cancelled"), "warn"); });
    } catch (e) { fail(e); }
  }

  // ---------------------------------------------------------------- orders
  async function orders() {
    const r = await api.marketOrders(role);
    const sw = h("div", { class: "row", style: { gap: "6px" } }, h("button", { class: "btn sm " + (role === "b" ? "" : "sec"), onclick: () => { role = "b"; go(); } }, tr("purchases")), h("button", { class: "btn sm " + (role === "s" ? "" : "sec"), onclick: () => { role = "s"; go(); } }, tr("sales")));
    body.replaceChildren(sw, ...(r.items.length ? r.items.map((o) => h("div", { class: "card tap", onclick: () => orderSheet(o.id) }, h("div", { class: "row between" }, h("div", { class: "h3 ellipsis" }, o.title), h("div", { class: "num" }, stars(o.gross))),
      h("div", { class: "small muted" }, st(o.status) + " · " + when(o.created_at)))) : [h("div", { class: "small muted center" }, tr("none"))]));
  }
  function orderSheet(id) {
    sheet((s) => {
      s.render(...skeleton(1, 120));
      const draw = (o) => {
        const btn = (label, fn, cls = "") => h("button", { class: "btn " + cls, style: { width: "100%", marginTop: "8px" }, onclick: fn }, label);
        s.render(h("div", { class: "h2" }, o.title), h("div", { class: "small muted" }, "#" + o.id.slice(0, 8) + " · " + st(o.status) + " · " + stars(o.gross) + (o.my_share != null ? " · " + tr("your_share") + " " + stars(o.my_share) : "")),
          o.delivery_text ? h("div", { class: "card flat", style: { margin: "10px 0", whiteSpace: "pre-wrap" } }, o.delivery_text) : null,
          o.delivery_link ? btn("🔗 " + o.delivery_link.slice(0, 40), () => openLink(o.delivery_link), "sec") : null,
          o.has_file ? h("div", { class: "tiny muted" }, "📎 " + (getLang() === "bn" ? "ফাইলটি বটের চ্যাটে পাঠানো হয়েছে।" : "The file was sent in the bot chat.")) : null,
          o.dispute_reason ? h("div", { class: "small", style: { margin: "8px 0" } }, "⚠️ " + o.dispute_reason) : null,
          o.status === "DELIVERED" && o.release_at && o.role === "buyer" ? h("div", { class: "tiny muted" }, "⏱ " + tr("auto") + " " + when(o.release_at)) : null,
          ...o.actions.map((a) => a === "confirm" ? btn("✅ " + tr("confirm"), async () => { if (!(await confirmDialog(tr("confirm_q")))) return; try { draw(await api.marketConfirm(id)); toast(tr("released"), "ok"); } catch (e) { fail(e); } })
            : a === "dispute" ? btn("⚠️ " + tr("dispute"), () => textSheet(tr("dispute"), tr("dispute_ph"), async (v) => { draw(await api.marketDispute(id, v)); toast(tr("disputed"), "ok"); }), "sec")
            : btn("📦 " + tr("deliver"), () => deliverSheet(id, draw))));
      };
      api.marketOrder(id).then(draw).catch((e) => { fail(e); s.close(); });
    });
  }
  function textSheet(title, ph, onSend) {
    sheet((s) => { const ta = h("textarea", { class: "input", rows: 4, placeholder: ph, maxlength: 500 });
      s.render(h("div", { class: "h2" }, title), ta, h("button", { class: "btn", style: { width: "100%", marginTop: "10px" }, onclick: async () => { try { await onSend(ta.value.trim()); s.close(); } catch (e) { fail(e); } } }, tr("send"))); });
  }
  function deliverSheet(id, draw) {
    sheet((s) => { const t = h("textarea", { class: "input", rows: 3, placeholder: tr("delivery_text"), maxlength: 2000 }), l = h("input", { class: "input", placeholder: tr("delivery_link"), autocapitalize: "none" });
      s.render(h("div", { class: "h2" }, tr("deliver")), field(tr("delivery_text"), t), field(tr("delivery_link"), l),
        h("button", { class: "btn", style: { width: "100%", marginTop: "10px" }, onclick: async () => { try { draw(await api.marketDeliver(id, { text: t.value.trim(), link: l.value.trim() })); toast(tr("delivered"), "ok"); s.close(); } catch (e) { fail(e); } } }, tr("send"))); });
  }

  // ---------------------------------------------------------------- sell
  async function sell() {
    H = await api.marketHome();
    const mine = H.premium.active ? (await api.marketMyProducts()).items : (await api.marketMyProducts().catch(() => ({ items: [] }))).items;
    const plan = (k) => { const p = H[k]; return h("button", { class: "btn " + (H.premium.plan === k && H.premium.active ? "sec" : ""), style: { flex: 1 }, onclick: () => subscribe(k) },
      h("div", null, tr(k) + " · " + stars(p.price)), p.discount_pct ? h("div", { class: "tiny" }, "−" + p.discount_pct + "% " + tr("off_pct") + " (" + fmt(p.list_price) + ")") : null); };
    body.replaceChildren(
      h("div", { class: "card flat col" }, h("div", { class: "h3" }, "⭐ " + tr("prem_title")),
        h("div", { class: "small " + (H.premium.active ? "" : "muted") }, H.premium.active ? "✅ " + tr("prem_active") + " " + when(H.premium.until).split(",")[0] : tr("prem_off")),
        h("div", { class: "row", style: { gap: "8px" } }, plan("monthly"), plan("yearly")),
        H.balance ? h("div", { class: "small" }, "💰 " + tr("balance") + ": " + stars(H.balance)) : null),
      H.premium.active ? h("button", { class: "btn", onclick: () => productForm() }, "➕ " + tr("new_product")) : null,
      mine.length && !H.premium.active ? h("div", { class: "small warn" }, tr("hidden")) : null,
      h("div", { class: "h3" }, tr("my_products")), ...(mine.length ? mine.map(mineCard) : [h("div", { class: "small muted" }, tr("none"))]));
  }
  async function subscribe(plan) {
    haptic.press();
    try { const r = await api.marketPremiumBuy(plan); openInvoice(r.link, (s) => { if (s === "paid") { toast("✅", "ok"); setTimeout(go, 800); } }); } catch (e) { fail(e); }
  }
  const mineCard = (p) => h("div", { class: "card flat col" }, h("div", { class: "row between" }, h("div", { class: "h3 ellipsis" }, p.title), h("div", { class: "num" }, stars(p.price))),
    h("div", { class: "small muted" }, p.status + " · " + p.sales + " " + tr("sold")),
    h("div", { class: "row", style: { gap: "6px", flexWrap: "wrap" } }, h("button", { class: "btn sm sec", onclick: () => productForm(p) }, tr("edit")),
      h("button", { class: "btn sm sec", onclick: () => setStatus(p, p.status === "active" ? "paused" : "active") }, p.status === "active" ? tr("pause") : tr("activate")),
      h("button", { class: "btn sm sec", onclick: async () => { if (await confirmDialog(tr("remove_q"))) setStatus(p, "removed"); } }, tr("remove"))));
  async function setStatus(p, status) { try { await api.marketStatus(p.id, status); go(); } catch (e) { fail(e); } }
  function productForm(p) {
    sheet((s) => {
      let media = (p?.media || []).map((m) => ({ ...m }));
      const f = { title: h("input", { class: "input", value: p?.title || "", maxlength: 120 }), desc: h("textarea", { class: "input", rows: 4, maxlength: 2000 }, p?.description || ""),
        cat: h("select", { class: "input" }, ...H.categories.map((c) => h("option", { value: c, selected: c === (p?.category || "other") }, c))), price: h("input", { class: "input", type: "number", inputmode: "numeric", min: 1, value: p?.price || "" }),
        notes: h("textarea", { class: "input", rows: 2, maxlength: 2000 }, p?.delivery_notes || ""), ref: h("input", { class: "input", value: p?.delivery_ref || "", placeholder: "https://…", autocapitalize: "none" }),
        purl: h("input", { class: "input", value: p?.product_url || "", placeholder: "https://…", autocapitalize: "none" }), demo: h("input", { class: "input", value: p?.demo_url || "", placeholder: "https://…", autocapitalize: "none" }) };
      const mbox = h("div", { class: "col", style: { gap: "8px" } });
      const count = (k) => media.filter((m) => m.kind === k).length;
      let busy = false;
      const pick = (kind) => {
        const inp = h("input", { type: "file", accept: kind === "image" ? "image/jpeg,image/png,image/webp" : "video/mp4,video/quicktime", style: { display: "none" } });
        inp.addEventListener("change", async () => {
          const file = inp.files && inp.files[0]; if (!file || busy) return;
          busy = true; toast(tr("uploading"), "ok");
          try {
            let blob = file;
            if (kind === "image") blob = await compressImage(file, 1600, 0.85);
            if (kind === "video" && file.size > 20 * 1048576) { toast(tr("video_big"), "err"); return; }
            if (kind === "image" && blob.size > 5 * 1048576) { toast(tr("image_big"), "err"); return; }
            const m = await api.marketUpload(blob, kind);
            media.push(m); haptic.ok(); drawMedia();
          } catch (e) { fail(e); } finally { busy = false; }
        });
        return h("button", { class: "btn sm sec", onclick: () => inp.click() }, (kind === "image" ? "🖼 " + tr("add_photo") + " (" + count("image") + "/3)" : "🎬 " + tr("add_video") + " (" + count("video") + "/1)"), inp);
      };
      const drawMedia = () => mbox.replaceChildren(
        media.length ? h("div", { class: "row", style: { gap: "10px", flexWrap: "wrap" } }, ...media.map((m) => h("div", { style: { position: "relative", width: "84px", height: "84px" } },
          m.kind === "image" ? h("img", { src: m.url, alt: "", style: { width: "100%", height: "100%", objectFit: "cover", borderRadius: "10px" } }) : h("div", { class: "card flat center", style: { width: "100%", height: "100%", fontSize: "28px" } }, "🎬"),
          h("button", { class: "btn sm sec", style: { position: "absolute", top: "-8px", right: "-8px", padding: "0 7px", minWidth: 0 }, onclick: () => { media = media.filter((x) => x.id !== m.id); drawMedia(); } }, "✕")))) : null,
        h("div", { class: "row", style: { gap: "8px", flexWrap: "wrap" } }, count("image") < 3 ? pick("image") : null, count("video") < 1 ? pick("video") : null),
        h("div", { class: "tiny muted" }, tr("media_hint")));
      drawMedia();
      s.render(h("div", { class: "h2" }, p ? tr("edit") : tr("new_product")), field(tr("f_title"), f.title), field(tr("f_desc"), f.desc), field(tr("f_cat"), f.cat), field(tr("f_price"), f.price),
        field(tr("f_media"), mbox), field(tr("f_purl"), f.purl), field(tr("f_demo"), f.demo),
        field(tr("f_notes"), f.notes), field(tr("f_ref"), f.ref),
        h("button", { class: "btn", style: { width: "100%", marginTop: "10px" }, onclick: async () => {
          const body_ = { title: f.title.value, description: f.desc.value, category: f.cat.value, price_stars: f.price.value, delivery_notes: f.notes.value, delivery_ref: f.ref.value,
            product_url: f.purl.value.trim(), demo_url: f.demo.value.trim(), media_ids: media.map((m) => m.id) };
          try { p ? await api.marketUpdate(p.id, body_) : await api.marketCreate(body_); toast(tr("saved"), "ok"); s.close(); go(); } catch (e) { fail(e); } } }, tr("save")));
    });
  }

  // ---------------------------------------------------------------- terms
  async function terms() {
    const r = await api.marketLegal();
    const sec = (title, items) => h("div", { class: "card flat col" }, h("div", { class: "h3" }, title), ...items.map(([t, b]) => h("div", null, h("div", { class: "small", style: { fontWeight: 600 } }, t), h("div", { class: "small muted" }, b))));
    body.replaceChildren(sec("📄 " + tr("terms"), r.terms), sec("🔒 Privacy", r.privacy),
      h("div", { class: "row", style: { gap: "8px" } }, h("button", { class: "btn sm sec", onclick: () => openLink(new URL("terms.html", location.href).href) }, "📄 " + tr("legal_full")), h("button", { class: "btn sm sec", onclick: () => openLink(new URL("privacy.html", location.href).href) }, "🔒 " + tr("legal_full"))));
  }

  // ---------------------------------------------------------------- admin
  async function admin() {
    const [c, d, ev] = await Promise.all([api.marketAdminConfig(), api.marketAdminDisputes(), api.marketAdminEvents()]);
    const row = (k) => { const inp = h("input", { class: "input", value: c.values[k], style: { flex: 1 } });
      return h("div", { class: "row", style: { gap: "6px", alignItems: "center" } }, h("div", { class: "small", style: { width: "46%", wordBreak: "break-all" } }, k), inp,
        h("button", { class: "btn sm sec", onclick: async () => { try { const r = await api.marketAdminSet(k, inp.value); toast(r.old + " → " + r.new, "ok"); } catch (e) { fail(e); } } }, tr("save"))); };
    const res = (o, action) => async () => { if (!(await confirmDialog(tr("resolve_q")))) return; try { await api.marketAdminResolve(o.id, action); toast("✅", "ok"); go(); } catch (e) { fail(e); } };
    body.replaceChildren(
      h("div", { class: "h3" }, "⚖️ " + tr("disputes")),
      ...(d.items.length ? d.items.map((o) => h("div", { class: "card flat col" }, h("div", { class: "h3" }, o.title + " · " + stars(o.gross)), h("div", { class: "small" }, "⚠️ " + o.reason), o.delivery_text ? h("div", { class: "small muted" }, "📦 " + o.delivery_text) : null,
        h("div", { class: "row", style: { gap: "6px" } }, h("button", { class: "btn sm", onclick: res(o, "RELEASE_TO_SELLER") }, tr("release")), h("button", { class: "btn sm sec", onclick: res(o, "REFUND_TO_BUYER") }, tr("refund"))))) : [h("div", { class: "small muted" }, tr("none_disp"))]),
      h("div", { class: "h3" }, "⚙️ " + tr("cfg")), ...Object.keys(c.keys).map(row),
      h("div", { class: "h3" }, "📜 " + tr("events")), ...c_audit(ev));
  }
  const c_audit = (ev) => [...ev.audit.map((a) => h("div", { class: "tiny" }, "🛠 " + when(a.at) + " · " + a.key + ": " + (a.old ?? "") + " → " + (a.new ?? "") + " · " + a.by)),
    ...ev.events.map((e) => h("div", { class: "tiny muted" }, when(e.at) + " · " + e.kind + " · " + e.entity))];

  go();
}
