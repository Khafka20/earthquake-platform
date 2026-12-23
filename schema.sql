-- ============================================================================
-- FINAL PROJECT IPDS: TIME-WINDOWED CLOUD DATA PLATFORM
-- Database Schema Script (PostgreSQL / Supabase)
-- ============================================================================

-- 1. FACT TABLE: Clean & Enriched Earthquake Events
CREATE TABLE IF NOT EXISTS earthquakes_fact (
    event_id VARCHAR(64) PRIMARY KEY,
    event_time_utc TIMESTAMPTZ NOT NULL,
    utc_date DATE NOT NULL,
    utc_hour SMALLINT NOT NULL CHECK (utc_hour BETWEEN 0 AND 23),
    day_of_week VARCHAR(15) NOT NULL,
    magnitude DOUBLE PRECISION NOT NULL,
    magnitude_category VARCHAR(20) NOT NULL, -- Minor, Light, Moderate, Strong
    depth_km DOUBLE PRECISION NOT NULL,
    depth_category VARCHAR(20) NOT NULL,     -- Shallow, Intermediate, Deep
    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    place_raw TEXT,
    country_region VARCHAR(100) NOT NULL,
    tsunami SMALLINT DEFAULT 0,              -- 0 or 1
    alert_level VARCHAR(20),                 -- green, yellow, orange, red, or 'None'
    event_type VARCHAR(50),
    significance INTEGER,
    run_id VARCHAR(64) NOT NULL,
    updated_at_utc TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes untuk mempercepat filter di Streamlit Dashboard
CREATE INDEX IF NOT EXISTS idx_eq_fact_time ON earthquakes_fact (event_time_utc);
CREATE INDEX IF NOT EXISTS idx_eq_fact_region ON earthquakes_fact (country_region);
CREATE INDEX IF NOT EXISTS idx_eq_fact_mag_cat ON earthquakes_fact (magnitude_category);
CREATE INDEX IF NOT EXISTS idx_eq_fact_depth_cat ON earthquakes_fact (depth_category);

-- 2. QUARANTINE TABLE: Rejected / Anomalous Records
CREATE TABLE IF NOT EXISTS earthquakes_quarantine (
    quarantine_id BIGSERIAL PRIMARY KEY,
    run_id VARCHAR(64) NOT NULL,
    event_id VARCHAR(64),
    event_time_raw TEXT,
    magnitude_raw DOUBLE PRECISION,
    depth_raw DOUBLE PRECISION,
    latitude_raw DOUBLE PRECISION,
    longitude_raw DOUBLE PRECISION,
    place_raw TEXT,
    rejection_reason TEXT NOT NULL,
    quarantined_at_utc TIMESTAMPTZ DEFAULT NOW()
);

-- 3. SUMMARY TABLE A: Aggregated by Magnitude Category
CREATE TABLE IF NOT EXISTS agg_by_magnitude (
    magnitude_category VARCHAR(20) PRIMARY KEY,
    event_count INTEGER NOT NULL,
    avg_magnitude DOUBLE PRECISION,
    max_magnitude DOUBLE PRECISION,
    avg_depth_km DOUBLE PRECISION,
    tsunami_count INTEGER,
    updated_at_utc TIMESTAMPTZ DEFAULT NOW()
);

-- 4. SUMMARY TABLE B: Aggregated by Depth Category
CREATE TABLE IF NOT EXISTS agg_by_depth (
    depth_category VARCHAR(20) PRIMARY KEY,
    event_count INTEGER NOT NULL,
    avg_magnitude DOUBLE PRECISION,
    avg_depth_km DOUBLE PRECISION,
    avg_significance DOUBLE PRECISION,
    tsunami_count INTEGER,
    updated_at_utc TIMESTAMPTZ DEFAULT NOW()
);

-- 5. SUMMARY TABLE C: Aggregated by UTC Daily & Hourly Trend
CREATE TABLE IF NOT EXISTS agg_utc_trend (
    utc_date DATE NOT NULL,
    utc_hour SMALLINT NOT NULL,
    event_count INTEGER NOT NULL,
    avg_magnitude DOUBLE PRECISION,
    max_magnitude DOUBLE PRECISION,
    updated_at_utc TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (utc_date, utc_hour)
);

-- 6. SUMMARY TABLE D: Aggregated by Country / Region
CREATE TABLE IF NOT EXISTS agg_by_region (
    country_region VARCHAR(100) PRIMARY KEY,
    event_count INTEGER NOT NULL,
    avg_magnitude DOUBLE PRECISION,
    max_magnitude DOUBLE PRECISION,
    avg_depth_km DOUBLE PRECISION,
    tsunami_count INTEGER,
    updated_at_utc TIMESTAMPTZ DEFAULT NOW()
);

-- 7. PIPELINE RUN AUDIT TABLE: Execution Metadata & Quality Metrics
CREATE TABLE IF NOT EXISTS pipeline_run_audit (
    run_id VARCHAR(64) PRIMARY KEY,
    window_start_utc TIMESTAMPTZ NOT NULL,
    window_end_utc TIMESTAMPTZ NOT NULL,
    raw_count INTEGER NOT NULL,
    clean_count INTEGER NOT NULL,
    rejected_count INTEGER NOT NULL,
    execution_duration_sec DOUBLE PRECISION NOT NULL,
    status VARCHAR(20) NOT NULL, -- SUCCESS, FAILED, PARTIAL
    error_message TEXT,
    executed_at_utc TIMESTAMPTZ DEFAULT NOW()
);
