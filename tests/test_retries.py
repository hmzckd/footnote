from datetime import timedelta

from footnote.worker.retries import RetryPolicy

POLICY = RetryPolicy((timedelta(seconds=10), timedelta(seconds=60), timedelta(minutes=5)))


def test_each_failed_attempt_waits_longer() -> None:
    assert [POLICY.delay_after(attempts) for attempts in (1, 2, 3)] == [
        timedelta(seconds=10),
        timedelta(seconds=60),
        timedelta(minutes=5),
    ]


def test_there_is_no_retry_after_the_last_delay() -> None:
    assert POLICY.delay_after(4) is None
    assert POLICY.max_attempts == 4


def test_no_delays_means_one_attempt() -> None:
    policy = RetryPolicy(())

    assert policy.delay_after(1) is None
    assert policy.max_attempts == 1
