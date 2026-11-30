CREATE TABLE seam_localizations (
    test_ref text PRIMARY KEY,
    barrel_code text NOT NULL,
    seam_tag text,
    outcome text NOT NULL CHECK (outcome IN ('located', 'ambiguous', 'insufficient-wet')),
    peak_deg numeric(5,2) CHECK (peak_deg >= 0 AND peak_deg < 360),
    sample_digest char(64) NOT NULL,
    sample_count smallint NOT NULL CHECK (sample_count BETWEEN 8 AND 36),
    wet_count smallint NOT NULL CHECK (wet_count BETWEEN 0 AND sample_count),
    bandwidth_deg smallint NOT NULL CHECK (bandwidth_deg > 0),
    FOREIGN KEY (test_ref, barrel_code) REFERENCES ring_soaks(test_ref, barrel_code),
    FOREIGN KEY (barrel_code, seam_tag) REFERENCES barrel_seams(barrel_code, tag),
    UNIQUE (test_ref, seam_tag),
    UNIQUE (test_ref, barrel_code),
    CHECK ((outcome = 'located') = (seam_tag IS NOT NULL))
);

CREATE TABLE seam_scores (
    test_ref text NOT NULL,
    barrel_code text NOT NULL,
    seam_tag text NOT NULL,
    density numeric(13,10) NOT NULL CHECK (density >= 0),
    supporting_drops smallint NOT NULL CHECK (supporting_drops >= 0),
    PRIMARY KEY (test_ref, seam_tag),
    FOREIGN KEY (test_ref, barrel_code) REFERENCES seam_localizations(test_ref, barrel_code),
    FOREIGN KEY (barrel_code, seam_tag) REFERENCES barrel_seams(barrel_code, tag)
);
