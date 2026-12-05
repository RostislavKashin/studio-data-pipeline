\set ON_ERROR_STOP on
\pset pager off
BEGIN;
SET LOCAL TIME ZONE 'UTC';

CREATE TEMP TABLE benchmark_visits (
    visit_id bigint PRIMARY KEY,
    studio_id varchar(64) NOT NULL,
    visited_at timestamptz NOT NULL,
    amount numeric(12, 2) NOT NULL
) ON COMMIT DROP;

-- 200 studios × 250 days × 10 visits per studio and day.
INSERT INTO benchmark_visits
SELECT n,
       'studio_' || lpad((n % 200)::text, 3, '0'),
       timestamptz '2025-01-01 09:00:00+00'
           + ((n / 200) % 250) * interval '1 day'
           + (n / 50000) * interval '1 minute',
       (50000 + n % 200000)::numeric / 100
FROM generate_series(0, 499999) AS series(n);

ANALYZE benchmark_visits;

\echo Before index
EXPLAIN (ANALYZE, BUFFERS)
SELECT visit_id, visited_at, amount
FROM benchmark_visits
WHERE studio_id = 'studio_042'
  AND visited_at >= timestamptz '2025-04-01 00:00:00+00'
  AND visited_at <  timestamptz '2025-04-09 00:00:00+00'
ORDER BY visited_at;

CREATE INDEX benchmark_studio_visited_at_idx ON benchmark_visits (studio_id, visited_at);

\echo After index
EXPLAIN (ANALYZE, BUFFERS)
SELECT visit_id, visited_at, amount
FROM benchmark_visits
WHERE studio_id = 'studio_042'
  AND visited_at >= timestamptz '2025-04-01 00:00:00+00'
  AND visited_at <  timestamptz '2025-04-09 00:00:00+00'
ORDER BY visited_at;

ROLLBACK;
