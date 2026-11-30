-- Discovery Lite schema (portable SQLite / MySQL subset).
-- Apply through app.db.Database.init_schema(). Indexes live in app.db.INDEXES.

CREATE TABLE IF NOT EXISTS schema_meta (
  key_name VARCHAR(64) PRIMARY KEY,
  value_text VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
  source_id VARCHAR(120) PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  type VARCHAR(40) NOT NULL,
  url VARCHAR(1024) NOT NULL,
  tier VARCHAR(40) NOT NULL,
  enabled INTEGER NOT NULL,
  license VARCHAR(120),
  notes TEXT,
  config TEXT,
  last_fetched_at BIGINT NOT NULL,
  last_status VARCHAR(40),
  last_error TEXT,
  created_at BIGINT NOT NULL,
  updated_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS signals (
  signal_id VARCHAR(64) PRIMARY KEY,
  source_id VARCHAR(120) NOT NULL,
  url VARCHAR(1024) NOT NULL,
  url_key VARCHAR(64) NOT NULL,
  dedup_key VARCHAR(64) NOT NULL,
  title VARCHAR(512) NOT NULL,
  summary TEXT,
  content_type VARCHAR(40) NOT NULL,
  lang VARCHAR(16),
  regions VARCHAR(255),
  published_at BIGINT NOT NULL,
  fetched_at BIGINT NOT NULL,
  topics TEXT,
  entities TEXT,
  evidence TEXT,
  relevance REAL NOT NULL,
  analysis TEXT
);

CREATE TABLE IF NOT EXISTS channels (
  channel_id VARCHAR(120) PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  description TEXT,
  status VARCHAR(40) NOT NULL,
  regions TEXT,
  created_at BIGINT NOT NULL,
  updated_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS channel_sources (
  channel_id VARCHAR(120) NOT NULL,
  source_id VARCHAR(120) NOT NULL,
  note VARCHAR(255),
  PRIMARY KEY (channel_id, source_id)
);

CREATE TABLE IF NOT EXISTS channel_rules (
  rule_id VARCHAR(120) PRIMARY KEY,
  channel_id VARCHAR(120) NOT NULL,
  name VARCHAR(255),
  mode VARCHAR(20) NOT NULL,
  priority INTEGER NOT NULL,
  conditions TEXT NOT NULL,
  enabled INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS channel_entries (
  channel_id VARCHAR(120) NOT NULL,
  signal_id VARCHAR(64) NOT NULL,
  matched_via TEXT NOT NULL,
  matched_at BIGINT NOT NULL,
  PRIMARY KEY (channel_id, signal_id)
);

CREATE TABLE IF NOT EXISTS briefs (
  brief_id VARCHAR(64) PRIMARY KEY,
  kind VARCHAR(20) NOT NULL,
  day VARCHAR(20) NOT NULL,
  title VARCHAR(255) NOT NULL,
  markdown TEXT,
  html_path VARCHAR(512),
  created_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_runs (
  run_id VARCHAR(64) PRIMARY KEY,
  job VARCHAR(40) NOT NULL,
  started_at BIGINT NOT NULL,
  finished_at BIGINT NOT NULL,
  status VARCHAR(20) NOT NULL,
  stats TEXT
);

CREATE TABLE IF NOT EXISTS onboarding_runs (
  run_id VARCHAR(64) PRIMARY KEY,
  url VARCHAR(1024) NOT NULL,
  status VARCHAR(40) NOT NULL,
  result TEXT,
  created_at BIGINT NOT NULL
);
