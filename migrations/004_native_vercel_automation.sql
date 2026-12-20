-- Explicit operator migration for the native Vercel coordinator.
-- No automatic activation; no new grants or publication authority.
CREATE TABLE IF NOT EXISTS public.hdvia_native_automation_tick (
    slot bigint PRIMARY KEY CHECK (slot >= 0),
    status text NOT NULL CHECK (status IN ('STARTED','WEATHER_COMPLETED','WEATHER_DEGRADED','HOLD_RECONCILE')),
    started_at timestamptz NOT NULL,
    finished_at timestamptz,
    weather_count integer CHECK (weather_count BETWEEN 0 AND 3),
    weather_failed integer CHECK (weather_failed BETWEEN 0 AND 3)
);
