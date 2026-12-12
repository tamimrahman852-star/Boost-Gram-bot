-- Lucky Spin Wheel: admin-built wheels, prizes with probabilities and stock, spin records, claims, delivery + admin logs.
-- Purely additive (new spin_* tables). The bot creates the same tables automatically at start-up and, on the very first start,
-- converts the old hard-coded prize list into a published wheel; running this file first is optional (review / Supabase-managed migrations).
--
-- Security model: the Mini App never talks to these tables directly. All sensitive operations (spin, coin deduction, prize selection,
-- stock locking, claim approval) run in the bot backend inside database transactions with row locks, using the bot's database role.
-- RLS is enabled with NO policies, so Supabase anon / authenticated roles (PostgREST, client SDKs) cannot read or write anything here.
BEGIN;

CREATE TABLE IF NOT EXISTS spin_settings (
    key         VARCHAR(48) PRIMARY KEY,
    value       TEXT        NOT NULL DEFAULT '',
    updated_by  BIGINT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS spin_wheels (
    id                  VARCHAR(36) PRIMARY KEY,
    name                VARCHAR(80)  NOT NULL,
    description         VARCHAR(300) NOT NULL DEFAULT '',
    status              VARCHAR(10)  NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'disabled', 'archived')),
    spin_cost           NUMERIC(18,4) CHECK (spin_cost IS NULL OR spin_cost >= 0),      -- NULL = global default
    daily_limit         INTEGER       CHECK (daily_limit IS NULL OR daily_limit BETWEEN 1 AND 1000),
    min_level           INTEGER      NOT NULL DEFAULT 1,
    start_at            TIMESTAMPTZ,
    end_at              TIMESTAMPTZ,
    redistribute        VARCHAR(12)  NOT NULL DEFAULT 'proportional' CHECK (redistribute IN ('proportional', 'no_reward')),
    allow_free_ticket   INTEGER      NOT NULL DEFAULT 1,
    show_probabilities  INTEGER      NOT NULL DEFAULT 0,                              -- winning chances hidden from users unless switched on
    sort                INTEGER      NOT NULL DEFAULT 0,
    created_by          BIGINT,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ck_spin_wheel_window CHECK (end_at IS NULL OR start_at IS NULL OR end_at > start_at)
);
CREATE INDEX IF NOT EXISTS ix_spin_wheels_status ON spin_wheels (status);

CREATE TABLE IF NOT EXISTS spin_prizes (
    id                  VARCHAR(36) PRIMARY KEY,
    wheel_id            VARCHAR(36)  NOT NULL REFERENCES spin_wheels(id) ON DELETE CASCADE,
    position            INTEGER      NOT NULL DEFAULT 0,
    name                VARCHAR(60)  NOT NULL,
    icon                VARCHAR(16)  NOT NULL DEFAULT '🎁',
    color               VARCHAR(9)   NOT NULL DEFAULT '#7c3aed',
    ptype               VARCHAR(10)  NOT NULL DEFAULT 'coins' CHECK (ptype IN ('coins', 'premium', 'seller', 'promotion', 'gift', 'custom', 'none')),
    value               NUMERIC(18,4) NOT NULL DEFAULT 0 CHECK (value >= 0),
    duration_days       INTEGER      NOT NULL DEFAULT 0 CHECK (duration_days BETWEEN 0 AND 730),
    description         VARCHAR(300) NOT NULL DEFAULT '',
    probability         NUMERIC(7,3) NOT NULL DEFAULT 0 CHECK (probability BETWEEN 0 AND 100),
    quantity            INTEGER      CHECK (quantity IS NULL OR quantity >= 0),          -- remaining stock, NULL = unlimited
    max_winners         INTEGER      CHECK (max_winners IS NULL OR max_winners >= 1),
    per_user_limit      INTEGER      CHECK (per_user_limit IS NULL OR per_user_limit >= 1),
    awarded             INTEGER      NOT NULL DEFAULT 0 CHECK (awarded >= 0),
    delivery_mode       VARCHAR(8)   NOT NULL DEFAULT 'auto' CHECK (delivery_mode IN ('auto', 'manual')),
    claim_expiry_hours  INTEGER      CHECK (claim_expiry_hours IS NULL OR claim_expiry_hours >= 1),
    status              VARCHAR(10)  NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled', 'removed')),
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_spin_prizes_wheel_id  ON spin_prizes (wheel_id);
CREATE INDEX IF NOT EXISTS ix_spin_prize_wheel_pos  ON spin_prizes (wheel_id, position);
-- Probabilities of ACTIVE prizes must total exactly 100 when a wheel is published: enforced by the backend in the same transaction
-- that publishes (a table CHECK cannot span rows, and drafts are allowed to be incomplete).

CREATE TABLE IF NOT EXISTS spin_records (
    id                    VARCHAR(36) PRIMARY KEY,
    request_id            VARCHAR(64)  NOT NULL,
    user_id               BIGINT       NOT NULL REFERENCES users(id),
    wheel_id              VARCHAR(36)  NOT NULL,
    prize_id              VARCHAR(36)  NOT NULL,
    wheel_name            VARCHAR(80)  NOT NULL,
    prize_name            VARCHAR(60)  NOT NULL,
    prize_icon            VARCHAR(16)  NOT NULL DEFAULT '',
    prize_type            VARCHAR(10)  NOT NULL,
    prize_value           NUMERIC(18,4) NOT NULL DEFAULT 0,
    cost                  NUMERIC(18,4) NOT NULL DEFAULT 0 CHECK (cost >= 0),
    free_ticket           INTEGER      NOT NULL DEFAULT 0,
    delivery_mode         VARCHAR(8)   NOT NULL,                                  -- snapshot at spin time
    segment_index         INTEGER      NOT NULL DEFAULT 0,
    probability_snapshot  TEXT         NOT NULL DEFAULT '{}',                     -- the exact odds used for this draw
    claim_id              VARCHAR(36),
    created_at            TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_spin_user_request UNIQUE (user_id, request_id)                  -- idempotency: a repeated request can never charge or reward twice
);
CREATE INDEX IF NOT EXISTS ix_spin_records_user_id    ON spin_records (user_id);
CREATE INDEX IF NOT EXISTS ix_spin_records_wheel_id   ON spin_records (wheel_id);
CREATE INDEX IF NOT EXISTS ix_spin_records_prize_id   ON spin_records (prize_id);
CREATE INDEX IF NOT EXISTS ix_spin_records_claim_id   ON spin_records (claim_id);
CREATE INDEX IF NOT EXISTS ix_spin_records_created_at ON spin_records (created_at);
CREATE INDEX IF NOT EXISTS ix_spin_user_wheel_day     ON spin_records (user_id, wheel_id, created_at);

CREATE TABLE IF NOT EXISTS spin_claims (
    id                 VARCHAR(36) PRIMARY KEY,
    code               VARCHAR(12)  NOT NULL UNIQUE,                              -- human claim id, e.g. BG7K2M9Q
    spin_id            VARCHAR(36)  NOT NULL UNIQUE,
    user_id            BIGINT       NOT NULL REFERENCES users(id),
    wheel_id           VARCHAR(36)  NOT NULL,
    prize_id           VARCHAR(36)  NOT NULL,
    wheel_name         VARCHAR(80)  NOT NULL,
    prize_name         VARCHAR(60)  NOT NULL,
    prize_type         VARCHAR(10)  NOT NULL,
    prize_value        NUMERIC(18,4) NOT NULL DEFAULT 0,
    duration_days      INTEGER      NOT NULL DEFAULT 0,
    prize_description  VARCHAR(300) NOT NULL DEFAULT '',
    delivery_mode      VARCHAR(8)   NOT NULL CHECK (delivery_mode IN ('auto', 'manual')),   -- snapshot: later edits never change an existing claim
    status             VARCHAR(10)  NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'delivered', 'expired')),
    admin_note         TEXT         NOT NULL DEFAULT '',
    reject_reason      VARCHAR(300) NOT NULL DEFAULT '',
    note               VARCHAR(200) NOT NULL DEFAULT '',
    decided_by         BIGINT,
    decided_at         TIMESTAMPTZ,
    delivered_at       TIMESTAMPTZ,
    expires_at         TIMESTAMPTZ,
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_spin_claims_user_id        ON spin_claims (user_id);
CREATE INDEX IF NOT EXISTS ix_spin_claims_created_at     ON spin_claims (created_at);
CREATE INDEX IF NOT EXISTS ix_spin_claim_status_created  ON spin_claims (status, created_at);

CREATE TABLE IF NOT EXISTS spin_delivery_logs (
    id          VARCHAR(36) PRIMARY KEY,
    claim_id    VARCHAR(36) NOT NULL,
    action      VARCHAR(40) NOT NULL,
    detail      TEXT        NOT NULL DEFAULT '',
    actor_id    BIGINT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_spin_delivery_claim_action UNIQUE (claim_id, action)            -- a grant can be logged exactly once
);
CREATE INDEX IF NOT EXISTS ix_spin_delivery_logs_claim_id ON spin_delivery_logs (claim_id);

CREATE TABLE IF NOT EXISTS spin_admin_logs (
    id          VARCHAR(36) PRIMARY KEY,
    admin_id    BIGINT      NOT NULL,
    action      VARCHAR(40) NOT NULL,
    entity      VARCHAR(20) NOT NULL,
    entity_id   VARCHAR(64) NOT NULL,
    old_value   TEXT        NOT NULL DEFAULT '',
    new_value   TEXT        NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_spin_admin_logs_admin_id   ON spin_admin_logs (admin_id);
CREATE INDEX IF NOT EXISTS ix_spin_admin_logs_entity_id  ON spin_admin_logs (entity_id);
CREATE INDEX IF NOT EXISTS ix_spin_admin_logs_created_at ON spin_admin_logs (created_at);

CREATE TABLE IF NOT EXISTS spin_user_limits (
    user_id      BIGINT       NOT NULL REFERENCES users(id),
    wheel_id     VARCHAR(36)  NOT NULL DEFAULT '',                                -- '' = all wheels
    daily_limit  INTEGER      NOT NULL CHECK (daily_limit BETWEEN 1 AND 1000),
    note         VARCHAR(120) NOT NULL DEFAULT '',
    created_by   BIGINT       NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, wheel_id)
);

ALTER TABLE spin_settings       ENABLE ROW LEVEL SECURITY;
ALTER TABLE spin_wheels         ENABLE ROW LEVEL SECURITY;
ALTER TABLE spin_prizes         ENABLE ROW LEVEL SECURITY;
ALTER TABLE spin_records        ENABLE ROW LEVEL SECURITY;
ALTER TABLE spin_claims         ENABLE ROW LEVEL SECURITY;
ALTER TABLE spin_delivery_logs  ENABLE ROW LEVEL SECURITY;
ALTER TABLE spin_admin_logs     ENABLE ROW LEVEL SECURITY;
ALTER TABLE spin_user_limits    ENABLE ROW LEVEL SECURITY;
COMMIT;
