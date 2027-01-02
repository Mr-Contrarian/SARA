from tests import timing


def test_limit_scales_by_the_environment_factor(monkeypatch):
    monkeypatch.delenv("SARA_TEST_TIME_FACTOR", raising=False)
    assert timing.limit(5) == 5
    monkeypatch.setenv("SARA_TEST_TIME_FACTOR", "3")
    assert timing.limit(5) == 15
    monkeypatch.setenv("SARA_TEST_TIME_FACTOR", "junk")
    assert timing.limit(5) == 5
    monkeypatch.setenv("SARA_TEST_TIME_FACTOR", "0.1")  # never tighter than written
    assert timing.limit(5) == 5
