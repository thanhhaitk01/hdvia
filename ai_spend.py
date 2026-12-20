"""Shared, fail-closed USD accounting for approved outbound AI calls."""
from dataclasses import dataclass
from datetime import date, timedelta
import json
import logging
import os
from uuid import uuid4

LIMIT = 25_000_000  # USD micros, shared across provider/model and deployments.
MONTHLY_REQUEST_LIMIT = 10_000
ALERT_LEVELS = (50, 75, 90)
ROLE = "hdvia_ai_budget_runtime"
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rates:
    input_per_million: int
    output_per_million: int
    per_request: int

    def cost(self, input_tokens, output_tokens):
        total = input_tokens * self.input_per_million + output_tokens * self.output_per_million
        return self.per_request + (total + 999_999) // 1_000_000


@dataclass(frozen=True)
class Reservation:
    request_id: str
    month: date
    input_limit: int
    output_limit: int
    reserved: int
    rates: Rates


class BudgetHold(RuntimeError):
    pass


def _alert(month, level):
    LOG.warning("hdvia_ai_budget_threshold month=%s threshold_percent=%d limit_usd_micros=%d",
                month, level, LIMIT)


class MonthlySpend:
    def __init__(self, connect):
        self.connect = connect

    @classmethod
    def from_env(cls):
        # Preview and development use injected local fixtures, with no live-provider credentials.
        dsn = os.getenv("HDVIA_AI_BUDGET_DATABASE_URL", "").strip()
        if not dsn or os.getenv("VERCEL_ENV") != "production":
            raise BudgetHold("HOLD_AI_BUDGET_UNAVAILABLE")
        from psycopg import Error, connect as postgres_connect
        from psycopg.conninfo import conninfo_to_dict

        try:
            config = conninfo_to_dict(dsn)
        except Error:
            raise BudgetHold("HOLD_AI_BUDGET_CONFIGURATION") from None
        host = config.get("host", "")
        if (config.get("user") != ROLE or config.get("sslmode") != "verify-full"
                or not host or "," in host or host.startswith("/") or not config.get("dbname")
                or config.get("hostaddr") or config.get("service")):
            raise BudgetHold("HOLD_AI_BUDGET_CONFIGURATION")

        def connect():
            return postgres_connect(dsn, connect_timeout=2)

        return cls(connect)

    @staticmethod
    def _guard(c):
        c.execute("SET LOCAL lock_timeout = '1s'")
        c.execute("SET LOCAL statement_timeout = '2s'")
        if not c.execute("""SELECT current_user = %s AND current_user = session_user
            AND NOT pg_is_in_recovery() AND NOT
            (rolsuper OR rolinherit OR rolcreatedb OR rolcreaterole OR
             rolreplication OR rolbypassrls OR EXISTS
                 (SELECT 1 FROM pg_catalog.pg_auth_members WHERE member = r.oid))
            FROM pg_catalog.pg_roles r WHERE rolname = current_user""", (ROLE,)).fetchone() == (True,):
            raise BudgetHold("HOLD_AI_BUDGET_ROLE")

    @staticmethod
    def _month(c):
        return c.execute("""SELECT date_trunc('month', stamp)::date,
            (date_trunc('month', stamp) + interval '1 month') - stamp
            FROM (SELECT clock_timestamp() AT TIME ZONE 'UTC' AS stamp) snapshot""").fetchone()

    @staticmethod
    def _locked_month(c, month):
        return c.execute("""SELECT charged, alert_level, attempts
            FROM hdvia_ai_budget.monthly WHERE month_start = %s FOR UPDATE""", (month,)).fetchone()

    @staticmethod
    def _threshold(charged, previous):
        return max((previous, *(level for level in ALERT_LEVELS if charged * 100 >= LIMIT * level)))

    def reserve(self, provider, model, input_limit, output_limit, rates):
        amount = rates.cost(input_limit, output_limit)
        request_id = str(uuid4())
        try:
            with self.connect() as c:
                self._guard(c)
                month, left = self._month(c)
                if left <= timedelta(seconds=60):
                    raise BudgetHold("HOLD_AI_BUDGET_MONTH_ROLLOVER")
                c.execute("""INSERT INTO hdvia_ai_budget.monthly (month_start) VALUES (%s)
                    ON CONFLICT (month_start) DO NOTHING""", (month,))
                charged, alert, attempts = self._locked_month(c, month)
                if self._month(c)[0] != month:
                    raise BudgetHold("HOLD_AI_BUDGET_MONTH_ROLLOVER")
                if c.execute("SELECT 1 FROM hdvia_ai_budget.monthly WHERE circuit_open LIMIT 1").fetchone():
                    raise BudgetHold("HOLD_AI_USAGE_REVIEW_REQUIRED")
                if charged + amount > LIMIT or attempts >= MONTHLY_REQUEST_LIMIT:
                    raise BudgetHold("HOLD_AI_MONTHLY_LIMIT")
                level = self._threshold(charged + amount, alert)
                c.execute("""INSERT INTO hdvia_ai_budget.attempt
                    (id, month_start, provider, model, input_limit, output_limit, reserved, charged,
                     input_rate, output_rate, request_rate)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (request_id, month, provider, model, input_limit, output_limit, amount, amount,
                     rates.input_per_million, rates.output_per_million, rates.per_request))
                c.execute("""UPDATE hdvia_ai_budget.monthly
                    SET charged = charged + %s, attempts = attempts + 1, alert_level = %s
                    WHERE month_start = %s""", (amount, level, month))
        except BudgetHold:
            raise
        except Exception:
            raise BudgetHold("HOLD_AI_BUDGET_UNAVAILABLE") from None
        if level > alert:
            for crossed in ALERT_LEVELS:
                if alert < crossed <= level:
                    _alert(month, crossed)
        return Reservation(request_id, month, input_limit, output_limit, amount, rates)

    def settle(self, reservation, usage=None, *, review=False):
        amount, confirmed = reservation.reserved, 0
        state = "UNCERTAIN"
        if usage is not None:
            input_tokens, output_tokens = usage
            confirmed = reservation.rates.cost(input_tokens, output_tokens)
            review |= input_tokens > reservation.input_limit or output_tokens > reservation.output_limit
            amount = max(amount, confirmed) if review else confirmed
            state = "OUT_OF_POLICY" if review else "SETTLED"
        try:
            with self.connect() as c:
                self._guard(c)
                charged, alert, _ = self._locked_month(c, reservation.month)
                changed = c.execute("""UPDATE hdvia_ai_budget.attempt
                    SET state = %s, charged = %s, input_tokens = %s, output_tokens = %s
                    WHERE id = %s AND month_start = %s AND state = 'RESERVED' RETURNING id""",
                    (state, amount, *(usage or (None, None)), reservation.request_id,
                     reservation.month)).fetchone()
                if not changed:
                    # A repeated finalization can never refund the same reserve twice.
                    raise BudgetHold("HOLD_AI_ACCOUNTING_UNCONFIRMED")
                change = amount - reservation.reserved
                level = self._threshold(charged + change, alert)
                c.execute("""UPDATE hdvia_ai_budget.monthly SET charged = charged + %s,
                    confirmed = confirmed + %s, alert_level = %s, circuit_open = circuit_open OR %s
                    WHERE month_start = %s""", (change, confirmed, level, review, reservation.month))
        except BudgetHold:
            raise
        except Exception:
            raise BudgetHold("HOLD_AI_ACCOUNTING_UNCONFIRMED") from None
        if level > alert:
            for crossed in ALERT_LEVELS:
                if alert < crossed <= level:
                    _alert(reservation.month, crossed)
        return not review

    def snapshot(self):
        try:
            with self.connect() as c:
                self._guard(c)
                month, _ = self._month(c)
                return c.execute("""SELECT charged, confirmed, attempts, alert_level,
                    EXISTS (SELECT 1 FROM hdvia_ai_budget.monthly WHERE circuit_open)
                    FROM (SELECT %s::date AS month_start) current_month
                    LEFT JOIN hdvia_ai_budget.monthly USING (month_start)""", (month,)).fetchone(), month
        except Exception:
            raise BudgetHold("HOLD_AI_BUDGET_UNAVAILABLE") from None


def report():
    """Operator-only aggregate output with no prompt, identity, credentials or endpoint."""
    try:
        (charged, confirmed, attempts, level, stopped), month = MonthlySpend.from_env().snapshot()
        return {"status": "HOLD_AI_USAGE_REVIEW_REQUIRED" if stopped else "ACCOUNTING_READY",
                "month_utc": month.isoformat(), "limit_usd_micros": LIMIT,
                "charged_usd_micros": charged or 0, "confirmed_usage_usd_micros": confirmed or 0,
                "attempts": attempts or 0, "crossed_threshold_percent": level or 0}
    except BudgetHold as exc:
        return {"status": str(exc), "limit_usd_micros": LIMIT}


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True))
