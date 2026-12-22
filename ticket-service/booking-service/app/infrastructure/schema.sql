CREATE TABLE IF NOT EXISTS seats (
    id integer PRIMARY KEY CHECK (id > 0),
    status text NOT NULL DEFAULT 'free' CHECK (status IN ('free', 'held', 'sold'))
);

CREATE TABLE IF NOT EXISTS bookings (
    id uuid PRIMARY KEY,
    seat_id integer NOT NULL REFERENCES seats(id),
    status text NOT NULL,
    expires_at timestamptz NOT NULL,
    paid_payment_id text,
    paid_at timestamptz,
    valid_until timestamptz,
    is_active boolean NOT NULL,
    created_at timestamptz NOT NULL,
    refund_payment_id text,
    cancelled_at timestamptz,
    CONSTRAINT ck_booking_status_v2 CHECK (
        status IN ('held', 'paid', 'expired', 'refunded', 'cancelled')
    ),
    CONSTRAINT ck_booking_activity_v2 CHECK (
        (status = 'held' AND is_active)
        OR status = 'paid'
        OR (status IN ('expired', 'refunded', 'cancelled') AND NOT is_active)
    ),
    CONSTRAINT ck_booking_payment_v2 CHECK (
        (status = 'paid' AND paid_payment_id IS NOT NULL AND paid_at IS NOT NULL
            AND (valid_until IS NULL OR valid_until > paid_at))
        OR (status <> 'paid' AND paid_payment_id IS NULL AND valid_until IS NULL
            AND (paid_at IS NULL OR refund_payment_id IS NOT NULL))
    )
);

-- Databases created before cancellation existed: add the columns and swap the checks once.
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS refund_payment_id text;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS cancelled_at timestamptz;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_booking_status_v2') THEN
        ALTER TABLE bookings DROP CONSTRAINT IF EXISTS bookings_status_check;
        ALTER TABLE bookings DROP CONSTRAINT IF EXISTS ck_booking_activity;
        ALTER TABLE bookings DROP CONSTRAINT IF EXISTS ck_booking_payment;
        ALTER TABLE bookings ADD CONSTRAINT ck_booking_status_v2 CHECK (
            status IN ('held', 'paid', 'expired', 'refunded', 'cancelled'));
        ALTER TABLE bookings ADD CONSTRAINT ck_booking_activity_v2 CHECK (
            (status = 'held' AND is_active)
            OR status = 'paid'
            OR (status IN ('expired', 'refunded', 'cancelled') AND NOT is_active));
        ALTER TABLE bookings ADD CONSTRAINT ck_booking_payment_v2 CHECK (
            (status = 'paid' AND paid_payment_id IS NOT NULL AND paid_at IS NOT NULL
                AND (valid_until IS NULL OR valid_until > paid_at))
            OR (status <> 'paid' AND paid_payment_id IS NULL AND valid_until IS NULL
                AND (paid_at IS NULL OR refund_payment_id IS NOT NULL)));
    END IF;
END $$;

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
