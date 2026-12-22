CREATE TABLE IF NOT EXISTS seats (
    id integer PRIMARY KEY CHECK (id > 0),
    status text NOT NULL DEFAULT 'free' CHECK (status IN ('free', 'held', 'sold'))
);

CREATE TABLE IF NOT EXISTS bookings (
    id uuid PRIMARY KEY,
    seat_id integer NOT NULL REFERENCES seats(id),
    status text NOT NULL CHECK (status IN ('held', 'paid', 'expired', 'refunded')),
    expires_at timestamptz NOT NULL,
    paid_payment_id text,
    paid_at timestamptz,
    valid_until timestamptz,
    is_active boolean NOT NULL,
    created_at timestamptz NOT NULL,
    CONSTRAINT ck_booking_activity CHECK (
        (status = 'held' AND is_active)
        OR status = 'paid'
        OR (status IN ('expired', 'refunded') AND NOT is_active)
    ),
    CONSTRAINT ck_booking_payment CHECK (
        (status = 'paid' AND paid_payment_id IS NOT NULL AND paid_at IS NOT NULL
            AND (valid_until IS NULL OR valid_until > paid_at))
        OR (status <> 'paid' AND paid_payment_id IS NULL
            AND paid_at IS NULL AND valid_until IS NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_active_booking_per_seat
    ON bookings (seat_id) WHERE is_active;
CREATE INDEX IF NOT EXISTS ix_held_expiry
    ON bookings (expires_at) WHERE is_active AND status = 'held';
CREATE INDEX IF NOT EXISTS ix_ticket_expiry
    ON bookings (valid_until) WHERE is_active AND status = 'paid' AND valid_until IS NOT NULL;

CREATE TABLE IF NOT EXISTS settings (
    id boolean PRIMARY KEY DEFAULT true CHECK (id),
    hold_seconds integer NOT NULL CHECK (hold_seconds > 0)
);
