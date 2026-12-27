-- Run once as administrator ONLY inside the empty timeseries_trial database.
-- Create the two LOGIN roles with distinct passwords and no elevated privileges first.
BEGIN;
DO $$ BEGIN
 IF current_database() <> 'timeseries_trial' THEN RAISE EXCEPTION 'Wrong database'; END IF;
END $$;
CREATE SCHEMA trial;
CREATE TABLE trial.samples(
    run_id uuid NOT NULL, seq bigint NOT NULL CHECK (seq >= 0),
    sampled_at timestamptz NOT NULL, time_ns bigint NOT NULL,
    entity_id text NOT NULL, payload jsonb NOT NULL,
    PRIMARY KEY(run_id, seq));
REVOKE ALL ON DATABASE timeseries_trial FROM PUBLIC;
GRANT CONNECT ON DATABASE timeseries_trial TO trial_writer, trial_cleaner;
GRANT USAGE ON SCHEMA trial TO trial_writer, trial_cleaner;
GRANT SELECT, INSERT ON trial.samples TO trial_writer;
GRANT SELECT, DELETE ON trial.samples TO trial_cleaner;
COMMIT;
