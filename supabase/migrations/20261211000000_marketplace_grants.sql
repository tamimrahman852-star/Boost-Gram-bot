-- Only needed if you already ran 20261207000000_marketplace.sql BEFORE admin gifts existed.
-- Admin-gifted Premium Seller periods are stored with price_stars = 0 and discount_pct = 100 (no payment happens).
-- Safe to run more than once. (Tables created by the bot itself have no such CHECKs, so nothing to do there.)
BEGIN;
ALTER TABLE mk_subscription DROP CONSTRAINT IF EXISTS mk_subscription_price_stars_check;
ALTER TABLE mk_subscription ADD  CONSTRAINT mk_subscription_price_stars_check CHECK (price_stars >= 0);
ALTER TABLE mk_subscription DROP CONSTRAINT IF EXISTS mk_subscription_discount_pct_check;
ALTER TABLE mk_subscription ADD  CONSTRAINT mk_subscription_discount_pct_check CHECK (discount_pct BETWEEN 0 AND 100);
COMMIT;
