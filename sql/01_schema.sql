CREATE TABLE processed_files (
    sha256 text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    file_name text NOT NULL,
    accepted integer NOT NULL DEFAULT 0 CHECK (accepted >= 0),
    rejected integer NOT NULL DEFAULT 0 CHECK (rejected >= 0),
    duplicates integer NOT NULL DEFAULT 0 CHECK (duplicates >= 0),
    conflicts integer NOT NULL DEFAULT 0 CHECK (conflicts BETWEEN 0 AND rejected),
    processed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE visits (
    visit_id varchar(64) PRIMARY KEY,
    studio_id varchar(64) NOT NULL,
    trainer_id varchar(64) NOT NULL,
    visited_at timestamptz NOT NULL,
    service_type varchar(64) NOT NULL,
    amount numeric(12, 2) NOT NULL CHECK (amount BETWEEN 0 AND 9999999999.99),
    file_sha256 text NOT NULL REFERENCES processed_files (sha256),
    line_number integer NOT NULL CHECK (line_number >= 2)
);

CREATE TABLE rejected_rows (
    file_sha256 text NOT NULL REFERENCES processed_files (sha256),
    line_number integer NOT NULL CHECK (line_number >= 2),
    raw_content text NOT NULL,
    reason text NOT NULL,
    PRIMARY KEY (file_sha256, line_number)
);

CREATE TABLE visit_conflicts (
    file_sha256 text NOT NULL REFERENCES processed_files (sha256),
    line_number integer NOT NULL CHECK (line_number >= 2),
    raw_content text NOT NULL,
    visit_id varchar(64) NOT NULL REFERENCES visits (visit_id),
    different_fields text[] NOT NULL CHECK (cardinality(different_fields) > 0),
    PRIMARY KEY (file_sha256, line_number)
);
