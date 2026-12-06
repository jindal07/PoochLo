-- PoochLo metrics (spec §10). Apply with:  infra/setup_bigquery.sh <project> [dataset] [location]
-- ${DATASET} is replaced by the setup script. Every statement is idempotent.
-- Columns beyond the spec's list are marked "added".

CREATE TABLE IF NOT EXISTS `${DATASET}.turns` (
  session_id STRING NOT NULL,
  turn_id STRING NOT NULL,
  tech_id STRING,                    -- added
  origin STRING,                     -- added: app | trial | test | bench. Dashboards count only app and trial
  lang STRING,
  ttfa_ms INT64,                     -- end-of-turn signal to first agent audio, gateway clock (spec §8.2)
  response_gap_ms INT64,             -- added: end of speech to first audio arriving, timed on the device
  interrupted BOOL,
  barge_local_ms INT64,              -- timed on the device
  barge_server_ms INT64,             -- speech onset on the device to the server's `interrupted` arriving back
  vad_mode STRING,
  transcript_in STRING,
  transcript_out STRING,
  ts TIMESTAMP NOT NULL
) PARTITION BY DATE(ts);

CREATE TABLE IF NOT EXISTS `${DATASET}.tool_calls` (
  session_id STRING NOT NULL,
  call_id STRING,
  name STRING NOT NULL,
  args STRING,                       -- JSON
  ok BOOL,
  duration_ms INT64,
  origin STRING,
  ts TIMESTAMP NOT NULL
) PARTITION BY DATE(ts);

CREATE TABLE IF NOT EXISTS `${DATASET}.audit` (
  session_id STRING NOT NULL,
  tech_id STRING,
  role STRING,
  event STRING NOT NULL,             -- action_proposed | action_confirmed | action_cancelled | action_expired | action_superseded | loto_confirmed | loto_withdrawn | fix_note_saved | fix_note_approved
  detail STRING,                     -- JSON
  transcript STRING,                 -- what the technician had just said
  origin STRING,
  ts TIMESTAMP NOT NULL
) PARTITION BY DATE(ts);

-- Replaced in full on every sync from Atlas.
CREATE TABLE IF NOT EXISTS `${DATASET}.work_orders` (
  work_order_id INT64 NOT NULL,
  number STRING,
  asset STRING,
  fault_code STRING,
  cohort STRING,                     -- seed_simulated | poochlo | poochlo_trial | control_trial
  status STRING,
  title STRING,
  resolution STRING,
  raised_by STRING,
  attempt_id STRING,                 -- trial attempt this work order belongs to, if any
  opened_at TIMESTAMP,               -- simulated date for seeded and trial work orders, Atlas's own otherwise
  closed_at TIMESTAMP,
  simulated_dates BOOL,
  ftf_status STRING,                 -- first_time_fixed | repeated | pending | open | not_corrective | scripted (backend/app/metrics/ftfr.py)
  repeated_by INT64,
  synced_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS `${DATASET}.trial_attempts` (
  attempt_id STRING NOT NULL,
  participant STRING NOT NULL,       -- initials or first name only
  consent BOOL NOT NULL,
  participant_group STRING,          -- A | B (counterbalancing)
  scenario_id STRING NOT NULL,
  condition STRING NOT NULL,         -- poochlo | control
  language STRING,
  chosen_option STRING,
  chosen_kind STRING,                -- root | quick | wrong
  correct_first_attempt BOOL,
  time_to_decision_s FLOAT64,
  lookups INT64,                     -- tool calls (PoochLo) or documents opened (control)
  turns INT64,                       -- spoken turns (PoochLo)
  work_order_id INT64,
  repeat_work_order_id INT64,        -- the scripted repeat failure, when the choice was not the root-cause fix
  wo_created_ok BOOL,
  is_test BOOL,                      -- pipeline self-test rows; never counted
  ts TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS `${DATASET}.bench_runs` (
  run_id STRING NOT NULL,
  valid_for_language_claims BOOL,    -- false when any text-to-speech placeholder clip was in the run
  mode STRING,
  snr STRING,
  lang STRING,
  source STRING,                     -- human | tts
  speaker STRING,
  clip STRING,
  kind STRING,                       -- query | barge
  ttfa_ms INT64,
  barge_server_ms INT64,
  barge_outcome STRING,
  false_barge BOOL,
  tool_ok BOOL,
  cer FLOAT64,
  error STRING,
  loaded_at TIMESTAMP NOT NULL
);
