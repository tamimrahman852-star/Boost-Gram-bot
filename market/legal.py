"""Plain-language Terms and Privacy summary for the marketplace (shown in the bot and the Mini App; the full pages are
webapp/terms.html and webapp/privacy.html). This is a template: have it reviewed by a lawyer for your country."""

TERMS = {
    "en": [
        ("Digital products and payment", "The marketplace sells digital products and projects. All payments are made in Telegram Stars. Only Premium Sellers can list products; everyone can browse and buy."),
        ("Escrow", "When you buy, the Stars are held in escrow (order states: PENDING_PAYMENT, IN_ESCROW, DELIVERED, COMPLETED, DISPUTED, REFUNDED, CANCELLED). The seller delivers inside the bot. You then confirm to release the payment. If you do nothing after delivery, the payment is released automatically after the review period shown in the order (default 72 hours) unless you open a dispute."),
        ("Commission", "From every completed order the seller receives 80%. If the buyer arrived through an active affiliate link (inside the affiliate window), 15% goes to the affiliate and 5% stays with the platform. Otherwise 20% stays with the platform. The exact split is stored on every order."),
        ("Disputes and refunds", "A buyer can open a dispute before the payment is released. An admin reviews the order and either releases the payment to the seller or refunds the buyer in Stars. Admin decisions are logged. Refunds go back to the buyer's Telegram Stars payment."),
        ("Premium Seller subscription", "Listing products needs an active Premium Seller subscription (monthly or yearly, paid in Stars; prices and discounts are set by the admin and calculated on the server). When it expires you cannot list new products and your listings are hidden, but orders already in escrow can be completed. Renewal reminders are sent before it ends."),
        ("Seller rules", "Sell only products you have the right to sell. No illegal, harmful, stolen, fake or misleading products, and nothing that breaks Telegram's rules. We may remove products and suspend sellers who break these rules. Photos, videos, product links and demo links must show and lead to the product you actually sell, with no malware, phishing or misleading pages. Buyers open external links at their own risk."),
        ("Seller earnings", "Released Stars are recorded in your seller balance. Telegram does not let bots send Stars to users, so payouts are handled manually by the platform owner. Contact support for payout details."),
    ],
    "bn": [
        ("ডিজিটাল পণ্য ও পেমেন্ট", "মার্কেটপ্লেসে ডিজিটাল পণ্য ও প্রজেক্ট বিক্রি হয়। সব পেমেন্ট Telegram Stars-এ। শুধু প্রিমিয়াম সেলাররা পণ্য তালিকাভুক্ত করতে পারেন; সবাই দেখতে ও কিনতে পারেন।"),
        ("এসক্রো", "কেনার সময় Stars এসক্রোতে জমা থাকে (অবস্থা: PENDING_PAYMENT, IN_ESCROW, DELIVERED, COMPLETED, DISPUTED, REFUNDED, CANCELLED)। সেলার বটের ভেতরেই ডেলিভারি দেন। আপনি নিশ্চিত করলে পেমেন্ট ছাড়া হয়। ডেলিভারির পর কিছু না করলে এবং বিতর্ক না খুললে নির্দিষ্ট সময় (ডিফল্ট ৭২ ঘণ্টা) পর পেমেন্ট নিজে থেকে ছাড়া হয়।"),
        ("কমিশন", "সম্পন্ন প্রতিটি অর্ডার থেকে সেলার ৮০% পান। ক্রেতা সক্রিয় অ্যাফিলিয়েট লিংকের মাধ্যমে (নির্দিষ্ট সময়ের মধ্যে) এলে ১৫% অ্যাফিলিয়েট এবং ৫% প্ল্যাটফর্ম পায়। না হলে ২০% প্ল্যাটফর্ম পায়। প্রতিটি অর্ডারে সঠিক ভাগ সংরক্ষিত থাকে।"),
        ("বিতর্ক ও রিফান্ড", "পেমেন্ট ছাড়ার আগে ক্রেতা বিতর্ক খুলতে পারেন। অ্যাডমিন পর্যালোচনা করে সেলারকে পেমেন্ট দেন অথবা Stars-এ ক্রেতাকে রিফান্ড করেন। অ্যাডমিনের সিদ্ধান্ত লগ থাকে।"),
        ("প্রিমিয়াম সেলার সাবস্ক্রিপশন", "পণ্য তালিকাভুক্ত করতে সক্রিয় প্রিমিয়াম সেলার সাবস্ক্রিপশন লাগে (মাসিক বা বার্ষিক, Stars-এ; দাম ও ছাড় অ্যাডমিন ঠিক করেন এবং সার্ভারে হিসাব হয়)। মেয়াদ শেষ হলে নতুন পণ্য যোগ করা যায় না ও তালিকা লুকানো থাকে, তবে এসক্রোতে থাকা অর্ডার শেষ করা যায়। মেয়াদ শেষের আগে রিমাইন্ডার পাঠানো হয়।"),
        ("সেলারের নিয়ম", "শুধু যে পণ্য বিক্রির অধিকার আপনার আছে তাই বিক্রি করুন। অবৈধ, ক্ষতিকর, চুরি করা, নকল বা বিভ্রান্তিকর পণ্য এবং Telegram-এর নিয়মবিরোধী কিছু নিষিদ্ধ। নিয়ম ভাঙলে পণ্য সরানো ও সেলার স্থগিত করা হতে পারে। ছবি, ভিডিও, প্রোডাক্ট লিংক ও ডেমো লিংক অবশ্যই আপনার বিক্রি করা আসল পণ্যটিই দেখাবে বা সেখানেই নিয়ে যাবে; ম্যালওয়্যার, ফিশিং বা বিভ্রান্তিকর পেজ নিষিদ্ধ। বাইরের লিংক ক্রেতা নিজের ঝুঁকিতে খোলেন।"),
        ("সেলারের আয়", "ছাড়া হওয়া Stars আপনার সেলার ব্যালেন্সে জমা হয়। Telegram বটকে ব্যবহারকারীর কাছে Stars পাঠাতে দেয় না, তাই পেআউট প্ল্যাটফর্ম মালিক নিজে করেন। বিস্তারিত জানতে সাপোর্টে যোগাযোগ করুন।"),
    ],
}
PRIVACY = {
    "en": [
        ("What we store", "For the marketplace we store your Telegram ID and language, products you list (including the photos and video you upload, kept as Telegram file references, and the public product and demo links), orders (amounts, status, delivery text or link, dispute text), subscription purchases, the commission split of every order, and an event log of important actions."),
        ("Referral and affiliate tracking", "If you open the bot through an affiliate link we store which link it was and when, to apply the affiliate window to your purchases."),
        ("Who can see what", "Buyers and sellers see only what is needed for their own order. Delivery content is visible to the buyer and seller of that order. Admins can view orders, disputes and logs to resolve problems."),
        ("Payments", "Payments are handled by Telegram Stars. We keep the Telegram payment charge ID for refunds and accounting; we never see your card details."),
        ("Retention", "Order, ledger and log records are kept as long as needed for accounting and dispute handling, up to 24 months after your last activity, and are then deleted or anonymised. You can ask for your data to be deleted unless we must keep it for these purposes."),
        ("Messages", "We only send order, payment, subscription and safety messages for the marketplace. No unsolicited promotions."),
    ],
    "bn": [
        ("কী সংরক্ষণ করি", "মার্কেটপ্লেসের জন্য আপনার Telegram ID ও ভাষা, তালিকাভুক্ত পণ্য (আপলোড করা ছবি ও ভিডিও Telegram ফাইল রেফারেন্স হিসেবে এবং পাবলিক প্রোডাক্ট ও ডেমো লিংকসহ), অর্ডার (পরিমাণ, অবস্থা, ডেলিভারির লেখা বা লিংক, বিতর্কের লেখা), সাবস্ক্রিপশন ক্রয়, প্রতিটি অর্ডারের কমিশন ভাগ এবং গুরুত্বপূর্ণ কাজের ইভেন্ট লগ সংরক্ষণ করি।"),
        ("রেফারেল ও অ্যাফিলিয়েট ট্র্যাকিং", "অ্যাফিলিয়েট লিংক দিয়ে বট খুললে কোন লিংক ও কখন তা সংরক্ষণ করি, যাতে আপনার ক্রয়ে অ্যাফিলিয়েটের সময়সীমা প্রয়োগ করা যায়।"),
        ("কে কী দেখে", "ক্রেতা ও সেলার শুধু নিজের অর্ডারের প্রয়োজনীয় তথ্য দেখেন। ডেলিভারির কনটেন্ট ওই অর্ডারের ক্রেতা ও সেলার দেখেন। সমস্যা সমাধানে অ্যাডমিন অর্ডার, বিতর্ক ও লগ দেখতে পারেন।"),
        ("পেমেন্ট", "পেমেন্ট Telegram Stars-এর মাধ্যমে হয়। রিফান্ড ও হিসাবের জন্য Telegram-এর চার্জ আইডি রাখি; কার্ডের তথ্য আমরা দেখি না।"),
        ("সংরক্ষণকাল", "অর্ডার, লেজার ও লগ হিসাব ও বিতর্ক নিষ্পত্তির প্রয়োজনে আপনার শেষ কার্যকলাপের পর সর্বোচ্চ ২৪ মাস রাখা হয়, তারপর মুছে বা বেনামি করা হয়। এসব প্রয়োজনে রাখতে না হলে আপনি ডেটা মুছতে বলতে পারেন।"),
        ("বার্তা", "মার্কেটপ্লেসের জন্য শুধু অর্ডার, পেমেন্ট, সাবস্ক্রিপশন ও নিরাপত্তার বার্তা পাঠাই। অনাকাঙ্ক্ষিত প্রচার নয়।"),
    ],
}


def sections(kind: str, lang: str):
    d = TERMS if kind == "terms" else PRIVACY
    return d["bn" if lang == "bn" else "en"]
