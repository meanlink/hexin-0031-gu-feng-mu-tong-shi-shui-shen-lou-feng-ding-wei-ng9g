CREATE TABLE workshop_barrels (
    code text PRIMARY KEY,
    bench text NOT NULL,
    timber text NOT NULL CHECK (timber IN ('oak', 'cedar', 'chestnut')),
    capacity_l numeric(6,2) NOT NULL CHECK (capacity_l BETWEEN 10 AND 600)
);

CREATE TABLE barrel_seams (
    barrel_code text NOT NULL REFERENCES workshop_barrels(code),
    tag text NOT NULL,
    angle_deg numeric(5,2) NOT NULL CHECK (angle_deg >= 0 AND angle_deg < 360),
    PRIMARY KEY (barrel_code, tag),
    UNIQUE (barrel_code, angle_deg)
);
