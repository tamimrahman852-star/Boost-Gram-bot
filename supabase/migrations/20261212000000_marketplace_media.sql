-- Product preview media (up to 3 images + 1 video per product, enforced by the application) and public product / demo links.
-- Run after 20261207000000_marketplace.sql. Safe to run more than once. (The bot also applies these at start-up.)
-- The files themselves are kept in Telegram; this table only stores the Telegram file_id reference.
BEGIN;

ALTER TABLE mk_product ADD COLUMN IF NOT EXISTS product_url VARCHAR(500) NOT NULL DEFAULT '';
ALTER TABLE mk_product ADD COLUMN IF NOT EXISTS demo_url    VARCHAR(500) NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS mk_media (
    id          VARCHAR(36) PRIMARY KEY,
    seller_id   BIGINT       NOT NULL REFERENCES users(id),
    product_id  VARCHAR(36),                                  -- NULL until the product is saved (orphans are purged after 24 h)
    kind        VARCHAR(8)   NOT NULL CHECK (kind IN ('image', 'video')),
    tg_file_id  VARCHAR(256) NOT NULL,
    tg_kind     VARCHAR(10)  NOT NULL,
    size        INTEGER      NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_mk_media_seller_id  ON mk_media (seller_id);
CREATE INDEX IF NOT EXISTS ix_mk_media_product_id ON mk_media (product_id);
CREATE INDEX IF NOT EXISTS ix_mk_media_created_at ON mk_media (created_at);

ALTER TABLE mk_media ENABLE ROW LEVEL SECURITY;               -- no policies: closed to anon/authenticated, bot role bypasses RLS
COMMIT;
