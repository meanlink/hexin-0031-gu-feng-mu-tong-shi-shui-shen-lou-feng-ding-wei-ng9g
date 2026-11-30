CREATE TABLE ring_soaks (
    test_ref text PRIMARY KEY,
    barrel_code text NOT NULL REFERENCES workshop_barrels(code),
    kind text NOT NULL CHECK (kind IN ('baseline', 'retest')),
    fill_l numeric(6,2) NOT NULL CHECK (fill_l BETWEEN 1 AND 600),
    hold_minutes int NOT NULL CHECK (hold_minutes BETWEEN 10 AND 240),
    phase text NOT NULL DEFAULT 'collecting' CHECK (phase IN ('collecting', 'sealed')),
    opened_by text NOT NULL,
    UNIQUE (test_ref, barrel_code)
);

CREATE TABLE soak_drops (
    test_ref text NOT NULL REFERENCES ring_soaks(test_ref),
    angle_deg numeric(5,2) NOT NULL CHECK (angle_deg >= 0 AND angle_deg < 360),
    recovered_ml numeric(6,2) NOT NULL CHECK (recovered_ml BETWEEN 0 AND 300),
    operator text NOT NULL,
    PRIMARY KEY (test_ref, angle_deg)
);
