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
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'bookings'::regclass AND conname = 'ck_booking_status_v2'
    ) THEN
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

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'seats'::regclass AND attname = 'film_id' AND NOT attisdropped
    ) THEN
        ALTER TABLE seats ADD COLUMN film_id smallint NOT NULL DEFAULT 1
            CHECK (film_id BETWEEN 1 AND 4);
        ALTER TABLE bookings ADD COLUMN film_id smallint NOT NULL DEFAULT 1;
        ALTER TABLE bookings DROP CONSTRAINT bookings_seat_id_fkey;
        ALTER TABLE seats DROP CONSTRAINT seats_pkey;
        ALTER TABLE seats ADD PRIMARY KEY (film_id, id);
        ALTER TABLE bookings ADD CONSTRAINT bookings_film_seat_fkey
            FOREIGN KEY (film_id, seat_id) REFERENCES seats (film_id, id);
        DROP INDEX IF EXISTS uq_active_booking_per_seat;
        INSERT INTO seats (film_id, id)
        SELECT film, s.id FROM seats s CROSS JOIN generate_series(2, 4) AS film
        WHERE s.film_id = 1;
    END IF;
END $$;

ALTER TABLE bookings ADD COLUMN IF NOT EXISTS requires_code boolean NOT NULL DEFAULT false;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS payment_code text;
-- Keep a detached fingerprint after the code is removed from the booking.
CREATE TABLE IF NOT EXISTS issued_codes (digest bytea PRIMARY KEY);
DO $$
DECLARE
    old_check text;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'bookings'::regclass AND conname = 'ck_booking_code_v10'
    ) THEN
        -- PostgreSQL auto-names a check spanning several columns bookings_check[1..n].
        FOR old_check IN
            SELECT conname FROM pg_constraint WHERE conrelid = 'bookings'::regclass
            AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%payment_code%[0-9]{6}%'
        LOOP
            EXECUTE format('ALTER TABLE bookings DROP CONSTRAINT %I', old_check);
        END LOOP;
        UPDATE bookings SET payment_code = lpad(payment_code, 10, '0')
        WHERE payment_code ~ '^[0-9]{6}$';
        ALTER TABLE bookings ADD CONSTRAINT ck_booking_code_v10 CHECK (
            payment_code IS NULL OR
            (status = 'held' AND requires_code AND payment_code ~ '^[0-9]{10}$')
        );
        INSERT INTO issued_codes (digest)
        SELECT sha256(convert_to(payment_code, 'UTF8')) FROM bookings
        WHERE payment_code IS NOT NULL ON CONFLICT DO NOTHING;
    END IF;
END $$;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS code_failures smallint NOT NULL DEFAULT 0
    CHECK (code_failures BETWEEN 0 AND 4);
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS code_blocked_until timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_payment_code
    ON bookings (payment_code) WHERE payment_code IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_active_booking_per_film_seat
    ON bookings (film_id, seat_id) WHERE is_active;
CREATE INDEX IF NOT EXISTS ix_held_expiry
    ON bookings (expires_at) WHERE is_active AND status = 'held';
CREATE INDEX IF NOT EXISTS ix_ticket_expiry
    ON bookings (valid_until) WHERE is_active AND status = 'paid' AND valid_until IS NOT NULL;

CREATE TABLE IF NOT EXISTS settings (
    id boolean PRIMARY KEY DEFAULT true CHECK (id),
    hold_seconds integer NOT NULL CHECK (hold_seconds > 0)
);
