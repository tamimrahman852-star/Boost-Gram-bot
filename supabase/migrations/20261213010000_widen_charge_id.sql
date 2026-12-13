-- Telegram payment charge ids can be longer than 128 chars
ALTER TABLE IF EXISTS mk_subscription ALTER COLUMN charge_id TYPE VARCHAR(512);
ALTER TABLE IF EXISTS mk_order ALTER COLUMN charge_id TYPE VARCHAR(512);
ALTER TABLE IF EXISTS stars_payments ALTER COLUMN charge_id TYPE VARCHAR(512);
