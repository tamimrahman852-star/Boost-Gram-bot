-- Premium Seller subscription + digital marketplace + Stars escrow.
-- Purely additive: creates new mk_* tables only; no existing table or column is changed.
-- The bot also creates these tables automatically at start-up if they are missing (same definitions), so running this
-- script first is optional; it is provided so the schema can be reviewed and managed through Supabase migrations.
--
-- RLS / access: the bot connects to Postgres directly with its database role (postgres / service role), which bypasses
-- Row Level Security. RLS is enabled below with NO policies, so the Supabase anon / authenticated roles (PostgREST, client
-- SDKs) cannot read or write any of these tables. Never expose them through the public API; they contain order and
-- payment-reference data.

BEGIN;

CREATE TABLE IF NOT EXISTS mk_config (
    key         VARCHAR(48) PRIMARY KEY,
    value       TEXT        NOT NULL DEFAULT '',
    updated_by  BIGINT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mk_admin_audit (
    id          VARCHAR(36) PRIMARY KEY,
    key         VARCHAR(64) NOT NULL,
    old_value   TEXT,
    new_value   TEXT,
    changed_by  BIGINT      NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_mk_admin_audit_key        ON mk_admin_audit (key);
CREATE INDEX IF NOT EXISTS ix_mk_admin_audit_created_at ON mk_admin_audit (created_at);

CREATE TABLE IF NOT EXISTS mk_events (
    id          VARCHAR(36) PRIMARY KEY,
    kind        VARCHAR(40) NOT NULL,
    actor_id    BIGINT,
    entity      VARCHAR(20) NOT NULL,
    entity_id   VARCHAR(36) NOT NULL,
    data        TEXT        NOT NULL DEFAULT '{}',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_mk_events_kind       ON mk_events (kind);
CREATE INDEX IF NOT EXISTS ix_mk_events_entity_id  ON mk_events (entity_id);
CREATE INDEX IF NOT EXISTS ix_mk_events_created_at ON mk_events (created_at);

CREATE TABLE IF NOT EXISTS mk_user_discount (
    user_id     BIGINT PRIMARY KEY REFERENCES users(id),
    pct         INTEGER     NOT NULL CHECK (pct BETWEEN 0 AND 90),
    note        VARCHAR(120) NOT NULL DEFAULT '',
    expires_at  TIMESTAMPTZ,
    created_by  BIGINT      NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mk_subscription (
    id             VARCHAR(36) PRIMARY KEY,
    user_id        BIGINT      NOT NULL REFERENCES users(id),
    plan           VARCHAR(8)  NOT NULL CHECK (plan IN ('monthly', 'yearly')),
    status         VARCHAR(10) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'active', 'expired', 'cancelled')),
    list_price     INTEGER     NOT NULL CHECK (list_price > 0),
    discount_pct   INTEGER     NOT NULL DEFAULT 0 CHECK (discount_pct BETWEEN 0 AND 100),   -- 100 = admin gift
    discount_rule  VARCHAR(80) NOT NULL DEFAULT 'none',
    price_stars    INTEGER     NOT NULL CHECK (price_stars >= 0),                          -- 0 = admin gift (no payment)
    starts_at      TIMESTAMPTZ,
    expires_at     TIMESTAMPTZ,
    charge_id      VARCHAR(128) UNIQUE,                 -- Telegram payment charge id: makes activation idempotent
    reminded       INTEGER     NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_mk_subscription_user_id     ON mk_subscription (user_id);
CREATE INDEX IF NOT EXISTS ix_mk_subscription_expires_at  ON mk_subscription (expires_at);
CREATE INDEX IF NOT EXISTS ix_mk_sub_user_status          ON mk_subscription (user_id, status);

CREATE TABLE IF NOT EXISTS mk_product (
    id              VARCHAR(36) PRIMARY KEY,
    seller_id       BIGINT       NOT NULL REFERENCES users(id),
    title           VARCHAR(120) NOT NULL,
    description     TEXT         NOT NULL,
    category        VARCHAR(24)  NOT NULL,
    price_stars     INTEGER      NOT NULL CHECK (price_stars > 0),
    delivery_notes  TEXT         NOT NULL DEFAULT '',
    delivery_ref    VARCHAR(500) NOT NULL DEFAULT '',
    status          VARCHAR(10)  NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'removed')),
    sales           INTEGER      NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_mk_product_seller_id ON mk_product (seller_id);
CREATE INDEX IF NOT EXISTS ix_mk_product_listing   ON mk_product (status, category);

CREATE TABLE IF NOT EXISTS mk_order (
    id               VARCHAR(36) PRIMARY KEY,
    product_id       VARCHAR(36)  NOT NULL REFERENCES mk_product(id),
    buyer_id         BIGINT       NOT NULL REFERENCES users(id),
    seller_id        BIGINT       NOT NULL REFERENCES users(id),
    title_snap       VARCHAR(120) NOT NULL,
    status           VARCHAR(16)  NOT NULL DEFAULT 'PENDING_PAYMENT'
                     CHECK (status IN ('PENDING_PAYMENT', 'IN_ESCROW', 'DELIVERED', 'COMPLETED', 'DISPUTED', 'REFUNDED', 'CANCELLED')),
    gross_stars      INTEGER      NOT NULL CHECK (gross_stars > 0),
    seller_stars     INTEGER      NOT NULL DEFAULT 0 CHECK (seller_stars >= 0),
    affiliate_stars  INTEGER      NOT NULL DEFAULT 0 CHECK (affiliate_stars >= 0),
    platform_stars   INTEGER      NOT NULL DEFAULT 0 CHECK (platform_stars >= 0),
    referral_source  VARCHAR(80)  NOT NULL DEFAULT 'none',   -- 'none' or 'affiliate:<ref>'
    charge_id        VARCHAR(128) UNIQUE,
    delivery_text    TEXT         NOT NULL DEFAULT '',
    delivery_ref     VARCHAR(500) NOT NULL DEFAULT '',
    delivered_at     TIMESTAMPTZ,
    release_at       TIMESTAMPTZ,
    completed_at     TIMESTAMPTZ,
    dispute_reason   VARCHAR(500) NOT NULL DEFAULT '',
    dispute_by       BIGINT,
    resolution       VARCHAR(24)  NOT NULL DEFAULT '' CHECK (resolution IN ('', 'RELEASE_TO_SELLER', 'REFUND_TO_BUYER')),
    resolved_by      BIGINT,
    resolved_at      TIMESTAMPTZ,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    -- the three shares can never exceed what the buyer paid (they equal it once the order is funded)
    CONSTRAINT ck_mk_order_split CHECK (seller_stars + affiliate_stars + platform_stars <= gross_stars)
);
CREATE INDEX IF NOT EXISTS ix_mk_order_product_id     ON mk_order (product_id);
CREATE INDEX IF NOT EXISTS ix_mk_order_buyer_id       ON mk_order (buyer_id);
CREATE INDEX IF NOT EXISTS ix_mk_order_seller_id      ON mk_order (seller_id);
CREATE INDEX IF NOT EXISTS ix_mk_order_status         ON mk_order (status);
CREATE INDEX IF NOT EXISTS ix_mk_order_created_at     ON mk_order (created_at);
CREATE INDEX IF NOT EXISTS ix_mk_order_status_release ON mk_order (status, release_at);

CREATE TABLE IF NOT EXISTS mk_ledger (
    id          VARCHAR(36) PRIMARY KEY,
    order_id    VARCHAR(36),
    user_id     BIGINT       NOT NULL DEFAULT 0,        -- 0 = platform
    kind        VARCHAR(12)  NOT NULL CHECK (kind IN ('seller', 'affiliate', 'platform', 'refund', 'payout')),
    stars       INTEGER      NOT NULL,                  -- negative for payouts
    note        VARCHAR(160) NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_mk_ledger_order_kind UNIQUE (order_id, kind)   -- releasing an order twice cannot double-credit
);
CREATE INDEX IF NOT EXISTS ix_mk_ledger_order_id ON mk_ledger (order_id);
CREATE INDEX IF NOT EXISTS ix_mk_ledger_user_id  ON mk_ledger (user_id);

CREATE TABLE IF NOT EXISTS mk_attribution (
    user_id        BIGINT PRIMARY KEY,
    ref            VARCHAR(64) NOT NULL,
    first_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Default settings (admin can change them in the bot with /mkset or in the Mini App; every change is written to mk_admin_audit).
INSERT INTO mk_config (key, value) VALUES
    ('base_monthly_stars', '500'),   ('yearly_discount_pct', '30'),
    ('new_user_discount_pct', '0'),  ('renewal_discount_pct', '0'),
    ('promo_discount_pct', '0'),     ('promo_start', ''), ('promo_end', ''), ('promo_month', '0'),
    ('discount_rule', 'highest'),    ('max_discount_pct', '90'),
    ('seller_pct', '80'),            ('affiliate_pct', '15'), ('affiliate_window_days', '30'), ('affiliate_param_prefix', 'aff_'),
    ('auto_release_hours', '72'),    ('renewal_reminder_days', '3'),
    ('min_product_stars', '1'),      ('max_product_stars', '10000'), ('max_products_per_seller', '50')
ON CONFLICT (key) DO NOTHING;

-- Row Level Security: enabled, no policies = closed to anon/authenticated; the bot's database role bypasses RLS.
ALTER TABLE mk_config         ENABLE ROW LEVEL SECURITY;
ALTER TABLE mk_admin_audit    ENABLE ROW LEVEL SECURITY;
ALTER TABLE mk_events         ENABLE ROW LEVEL SECURITY;
ALTER TABLE mk_user_discount  ENABLE ROW LEVEL SECURITY;
ALTER TABLE mk_subscription   ENABLE ROW LEVEL SECURITY;
ALTER TABLE mk_product        ENABLE ROW LEVEL SECURITY;
ALTER TABLE mk_order          ENABLE ROW LEVEL SECURITY;
ALTER TABLE mk_ledger         ENABLE ROW LEVEL SECURITY;
ALTER TABLE mk_attribution    ENABLE ROW LEVEL SECURITY;

COMMIT;
