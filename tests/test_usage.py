import unittest
from datetime import datetime, timezone

from usage_monitor.usage import Usage, UsageError, UsageState, parse_usage, reset_countdown


def snapshot(five=25, weekly=60):
    return {"rateLimitsByLimitId": {"codex": {
        "limitId": "codex",
        "primary": {"windowDurationMins": 10080, "usedPercent": weekly},
        "secondary": {"windowDurationMins": 300, "usedPercent": five},
    }}}


class UsageTests(unittest.TestCase):
    def test_windows_match_duration_not_order_and_are_consumed(self):
        self.assertEqual(parse_usage(snapshot()), Usage(25, 60))

    def test_legacy_bucket(self):
        bucket = snapshot()["rateLimitsByLimitId"]["codex"]
        self.assertEqual(parse_usage({"rateLimits": bucket}), Usage(25, 60))

    def test_other_buckets_do_not_override_codex(self):
        data = snapshot()
        data["rateLimits"] = {"limitId": "other"}
        data["rateLimitsByLimitId"]["other"] = {"primary": {"usedPercent": 99}}
        self.assertEqual(parse_usage(data), Usage(25, 60))

    def test_invalid_percentages(self):
        for value in (True, "25", None, -1, 101, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(UsageError):
                parse_usage(snapshot(five=value))

    def test_invalid_or_missing_windows(self):
        bucket = snapshot()["rateLimitsByLimitId"]["codex"]
        for data in (None, {}, {"rateLimitsByLimitId": []},
                     {"rateLimits": {"limitId": "other"}},
                     {"rateLimits": {"primary": bucket["primary"]}},
                     {"rateLimits": {"primary": bucket["primary"],
                                     "secondary": bucket["primary"]}}):
            with self.subTest(data=data), self.assertRaises(UsageError):
                parse_usage(data)

    def test_zero_and_full_consumption_are_valid(self):
        self.assertEqual(parse_usage(snapshot(0, 100)), Usage(0, 100))

    def test_failure_preserves_values_and_timestamp_then_recovers(self):
        state = UsageState()
        state.fail("Unavailable")
        self.assertIsNone(state.usage)
        self.assertIsNone(state.updated_at)
        first = datetime(2026, 1, 1, tzinfo=timezone.utc)
        second = datetime(2026, 1, 2, tzinfo=timezone.utc)
        state.accept(Usage(25, 60), first)
        state.fail("Offline")
        self.assertEqual(state.usage, Usage(25, 60))
        self.assertEqual(state.updated_at, first)
        state.accept(Usage(30, 65), second)
        self.assertIsNone(state.error)
        self.assertEqual(state.updated_at, second)


    def test_reset_timestamps_follow_window_duration(self):
        data = snapshot()
        bucket = data["rateLimitsByLimitId"]["codex"]
        bucket["primary"]["resetsAt"] = 2000000000
        bucket["secondary"]["resetsAt"] = 1900000000
        self.assertEqual(parse_usage(data), Usage(25, 60, 1900000000, 2000000000))

    def test_invalid_reset_time_preserves_valid_usage(self):
        for reset in (None, True, "tomorrow", -1, float("nan"), float("inf"), 10**1000):
            data = snapshot()
            data["rateLimitsByLimitId"]["codex"]["primary"]["resetsAt"] = reset
            self.assertEqual(parse_usage(data), Usage(25, 60))

    def test_reset_countdown_units_and_expiration(self):
        for remaining, expected in ((90061, "1d 1h 1m"), (3661, "1h 1m"),
                                    (61, "1m 1s"), (1, "1s"), (0, "0s"), (-1, "0s")):
            self.assertEqual(reset_countdown(1000 + remaining, 1000), expected)
        self.assertEqual(reset_countdown(None, 1000), "unknown")

    def test_stale_snapshot_retains_reset_times(self):
        state = UsageState()
        state.accept(Usage(25, 60, 1900000000, 2000000000))
        state.fail("Offline")
        self.assertEqual(state.usage.five_hour_resets_at, 1900000000)
        self.assertEqual(state.usage.weekly_resets_at, 2000000000)
