\pset pager off
SELECT studio_id, visit_day, visits, revenue_rub, revenue_7d_rub
FROM studio_daily_summary
ORDER BY studio_id, visit_day;

SELECT file_name, sha256, accepted, rejected, duplicates, conflicts, processed_at
FROM processed_files
ORDER BY file_name, sha256;

SELECT file_name, line_number, to_json(raw_content) AS raw_content, reason
FROM rejected_rows
JOIN processed_files ON file_sha256 = sha256
ORDER BY file_name, sha256, line_number;

SELECT file_name, line_number, visit_id, different_fields
FROM visit_conflicts
JOIN processed_files ON file_sha256 = sha256
ORDER BY file_name, sha256, line_number;
