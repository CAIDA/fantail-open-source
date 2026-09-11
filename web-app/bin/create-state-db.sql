-- Defines SQLite tables and indexes for web accounts, queries, and API task state.
CREATE TABLE IF NOT EXISTS Accounts
(
  id           INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
  username     TEXT NOT NULL,
  password     TEXT NOT NULL,
  features     TEXT NOT NULL,
  full_name    TEXT NOT NULL,
  organization TEXT NOT NULL,
  notes        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS accounts_username_idx
  ON Accounts(username);

CREATE TABLE IF NOT EXISTS AccountRequests
(
  request_id   TEXT NOT NULL PRIMARY KEY,
  timestamp    INTEGER NOT NULL,
  ip_address   TEXT NOT NULL,
  user_id      INTEGER NOT NULL,
  status       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS AccountActivity
(
  user_id      INTEGER NOT NULL PRIMARY KEY,
  last_login   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS Queries
(
  id           INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
  type         TEXT NOT NULL,
  user_id      INTEGER NOT NULL,
  result_id    TEXT NOT NULL,
  timestamp    INTEGER NOT NULL,
  form_vars    TEXT NOT NULL,
  definition   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS queries_user_id_idx
  ON Queries(user_id);

CREATE INDEX IF NOT EXISTS queries_result_id_idx
  ON Queries(result_id);

CREATE TABLE IF NOT EXISTS Unfinished
(
  result_id    TEXT NOT NULL PRIMARY KEY,
  timestamp    INTEGER NOT NULL,
  status       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS Completed
(
  result_id    TEXT NOT NULL PRIMARY KEY,
  timestamp    INTEGER NOT NULL,
  status       TEXT NOT NULL
);


/*==========================================================================*/
/* FANTAIL API                                                              */
/*==========================================================================*/

CREATE TABLE IF NOT EXISTS FANTAIL_Accounts
(
  id           INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
  key          TEXT NOT NULL,
  full_name    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS fantail_accounts_key_idx
  ON FANTAIL_Accounts(key);

CREATE TABLE IF NOT EXISTS FANTAIL_Tasks
(
  id           INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
  user_id      INTEGER NOT NULL,
  created      INTEGER NOT NULL,
  updated      INTEGER NOT NULL,
  task_spec    TEXT NOT NULL,   -- fantail arguments in JSON
  status       TEXT NOT NULL,  -- queued, inprogress, finished, error
  details      TEXT   -- status details: e.g., result_path on success
);

CREATE INDEX IF NOT EXISTS fantail_tasks_user_id_idx
  ON FANTAIL_Tasks(user_id);
