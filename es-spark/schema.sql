-- Defines SQLite tables and indexes for tracking Comet job submissions and results.
CREATE TABLE IF NOT EXISTS Job
(
  id             INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
  result_id      TEXT NOT NULL,   -- arbitrary value provided by user
  user_id        INTEGER NOT NULL,  -- 0 == unknown/anonymous
  timestamp      INTEGER NOT NULL,  -- creation timestamp
  task           TEXT NOT NULL,  -- data processing task to perform
  es_index       TEXT NOT NULL,  -- Elasticsearch index to query
  query          TEXT NOT NULL   -- Elasticsearch query string
);

CREATE INDEX IF NOT EXISTS job_user_id ON Job(user_id, timestamp);

-- If 'attempt' is zero, then no attempt has yet been made to submit the
-- job to Comet.
CREATE TABLE IF NOT EXISTS ActiveJob
(
  job_id         INTEGER NOT NULL PRIMARY KEY,
  timestamp      INTEGER NOT NULL,  -- state/attempt change timestamp
  state          TEXT NOT NULL,  -- state: CREATED, SUBMITTED, FINISHED
  attempt        INTEGER NOT NULL,  -- current attempt number >= 0
  comet_job_id   TEXT        -- non-NULL for SUBMITTED and FINISHED state
);

CREATE INDEX IF NOT EXISTS activejob_state ON ActiveJob(state, timestamp);
CREATE INDEX IF NOT EXISTS activejob_comet_job_id ON ActiveJob(comet_job_id);

CREATE TABLE IF NOT EXISTS CompletedJob
(
  job_id         INTEGER NOT NULL PRIMARY KEY,
  timestamp      INTEGER NOT NULL,  -- status change timestamp
  state          TEXT NOT NULL,  -- SUCCESS, FAIL, FAIL-COPY
  comet_job_id   TEXT,
  comet_job_info  TEXT,  -- sacct job details from parse-sacct in JSON format
  error_message  TEXT    -- non-NULL for FAIL or FAIL-COPY
);

CREATE INDEX IF NOT EXISTS completedjob_timestamp
  ON CompletedJob(timestamp);
CREATE INDEX IF NOT EXISTS completedjob_comet_job_id
  ON CompletedJob(comet_job_id);
