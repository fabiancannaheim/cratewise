-- 0002_job_result: machine-readable job summary (counts) for the UI and CLI.
ALTER TABLE jobs ADD COLUMN result TEXT;
