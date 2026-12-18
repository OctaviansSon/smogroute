from datetime import datetime

from scripts.autoload import next_run_at, run_forever


def test_next_slot_is_the_next_hour_plus_delay():
    assert next_run_at(datetime(2026, 12, 18, 9, 17), 60) == datetime(2026, 12, 18, 10, 2)
    assert next_run_at(datetime(2026, 12, 18, 9, 0), 60) == datetime(2026, 12, 18, 10, 2)


def test_next_slot_for_thirty_minutes_and_midnight():
    assert next_run_at(datetime(2026, 12, 18, 9, 10), 30) == datetime(2026, 12, 18, 9, 32)
    assert next_run_at(datetime(2026, 12, 18, 23, 50), 60) == datetime(2026, 12, 19, 0, 2)


def test_loop_backfills_first_then_uses_short_window_and_survives_errors():
    calls = []
    def fake_pass(days):
        calls.append(days)
        if len(calls) == 2:
            raise RuntimeError("provider exploded")
        return {"ok": True, "problems": []}
    clock = {"t": datetime(2026, 12, 18, 9, 0)}
    def now():
        return clock["t"]
    def sleep(sec):
        clock["t"] = clock["t"].replace(hour=(clock["t"].hour + 1) % 24)
    n = run_forever(fake_pass, every_minutes=60, max_passes=3, now_fn=now, sleep_fn=sleep)
    assert n == 3
    assert calls == [7, 2, 2]          # backfill once, then short windows; the crash did not stop the loop
