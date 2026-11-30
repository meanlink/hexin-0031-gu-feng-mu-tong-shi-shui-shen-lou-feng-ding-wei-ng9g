-- A water gauge may be mounted forward or reversed while its zero mark stays
-- aligned with the barrel datum. Every raw reading is therefore interpreted in
-- both orientations until the mounting direction is confirmed.

CREATE TABLE gauge_directions (
    test_ref text PRIMARY KEY REFERENCES ring_soaks(test_ref),
    direction text NOT NULL CHECK (direction IN ('forward', 'reversed')),
    confirmed_by text NOT NULL,
    confirmed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE gauge_orientations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    test_ref text NOT NULL,
    barrel_code text NOT NULL,
    version_no int NOT NULL CHECK (version_no >= 1),
    orientation text NOT NULL CHECK (orientation IN ('forward', 'reversed')),
    outcome text NOT NULL CHECK (outcome IN ('located', 'ambiguous', 'insufficient-wet')),
    seam_tag text,
    peak_deg numeric(5,2) CHECK (peak_deg IS NULL OR (peak_deg >= 0 AND peak_deg < 360)),
    sample_digest char(64) NOT NULL,
    sample_count smallint NOT NULL CHECK (sample_count BETWEEN 8 AND 36),
    wet_count smallint NOT NULL CHECK (wet_count BETWEEN 0 AND sample_count),
    bandwidth_deg smallint NOT NULL CHECK (bandwidth_deg > 0),
    UNIQUE (test_ref, orientation),
    UNIQUE (test_ref, version_no),
    FOREIGN KEY (test_ref, barrel_code) REFERENCES ring_soaks(test_ref, barrel_code),
    FOREIGN KEY (barrel_code, seam_tag) REFERENCES barrel_seams(barrel_code, tag),
    CHECK ((outcome = 'located') = (seam_tag IS NOT NULL))
);

CREATE TABLE gauge_orientation_scores (
    orientation_id bigint NOT NULL REFERENCES gauge_orientations(id),
    barrel_code text NOT NULL,
    seam_tag text NOT NULL,
    density numeric(13,10) NOT NULL CHECK (density >= 0),
    supporting_drops smallint NOT NULL CHECK (supporting_drops >= 0),
    PRIMARY KEY (orientation_id, seam_tag),
    FOREIGN KEY (barrel_code, seam_tag) REFERENCES barrel_seams(barrel_code, tag)
);

-- Repairs may open before the gauge direction is confirmed when both
-- orientations converge on the same seam, so the ticket cannot reference the
-- direction-specific canonical row in seam_localizations. Point it at the
-- surveyed seam instead.
ALTER TABLE seam_repairs DROP CONSTRAINT seam_repairs_baseline_ref_seam_tag_fkey;
ALTER TABLE seam_repairs ADD COLUMN barrel_code text;
UPDATE seam_repairs r SET barrel_code = s.barrel_code
FROM ring_soaks s WHERE s.test_ref = r.baseline_ref;
ALTER TABLE seam_repairs ALTER COLUMN barrel_code SET NOT NULL;
ALTER TABLE seam_repairs
    ADD FOREIGN KEY (baseline_ref, barrel_code) REFERENCES ring_soaks(test_ref, barrel_code),
    ADD FOREIGN KEY (barrel_code, seam_tag) REFERENCES barrel_seams(barrel_code, tag),
    ADD COLUMN gauge_direction text
        CHECK (gauge_direction IS NULL OR gauge_direction IN ('forward', 'reversed'));

-- Orientation versions admitted as evidence when the ticket opened.
-- One row means the direction had been confirmed; two rows mean the ticket was
-- allowed because both orientations converged on the same seam.
CREATE TABLE seam_repair_basis (
    ticket text NOT NULL,
    test_ref text NOT NULL,
    barrel_code text NOT NULL,
    orientation text NOT NULL CHECK (orientation IN ('forward', 'reversed')),
    seam_tag text NOT NULL,
    PRIMARY KEY (ticket, orientation),
    FOREIGN KEY (ticket) REFERENCES seam_repairs(ticket),
    FOREIGN KEY (test_ref, barrel_code) REFERENCES ring_soaks(test_ref, barrel_code),
    FOREIGN KEY (test_ref, orientation) REFERENCES gauge_orientations(test_ref, orientation),
    FOREIGN KEY (barrel_code, seam_tag) REFERENCES barrel_seams(barrel_code, tag)
);
