CREATE TABLE seam_repairs (
    ticket text PRIMARY KEY,
    baseline_ref text NOT NULL UNIQUE,
    seam_tag text NOT NULL,
    phase text NOT NULL DEFAULT 'open' CHECK (
        phase IN ('open', 'ready_for_retest', 'in_retest', 'rework', 'ready_to_sign', 'signed')
    ),
    opened_by text NOT NULL,
    signed_by text,
    FOREIGN KEY (baseline_ref, seam_tag) REFERENCES seam_localizations(test_ref, seam_tag),
    CHECK ((phase = 'signed') = (signed_by IS NOT NULL))
);

CREATE TABLE seam_work (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ticket text NOT NULL REFERENCES seam_repairs(ticket),
    turn_no int NOT NULL CHECK (turn_no >= 1),
    technique text NOT NULL CHECK (technique IN ('seat-hoop', 'replace-rush', 'dress-seam')),
    note text NOT NULL,
    operator text NOT NULL,
    UNIQUE (ticket, turn_no),
    UNIQUE (id, ticket)
);

CREATE TABLE seam_retests (
    test_ref text PRIMARY KEY REFERENCES ring_soaks(test_ref),
    ticket text NOT NULL REFERENCES seam_repairs(ticket),
    work_id bigint NOT NULL UNIQUE,
    outcome text CHECK (outcome IN ('still-leaks', 'watertight')),
    maximum_ml numeric(6,2),
    total_ml numeric(8,2),
    FOREIGN KEY (work_id, ticket) REFERENCES seam_work(id, ticket),
    CHECK ((outcome IS NULL AND maximum_ml IS NULL AND total_ml IS NULL)
        OR (outcome IS NOT NULL AND maximum_ml IS NOT NULL AND total_ml IS NOT NULL
            AND maximum_ml >= 0 AND total_ml >= maximum_ml))
);
