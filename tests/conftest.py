"""Settings for every property test."""

from hypothesis import HealthCheck, settings

# The speed of the computer is not under test. Hypothesis allows an example 200 ms. On
# an emulated ARMv7 one took longer, which counts as a fault, and the search for the
# smallest such example ran into CI's time limit.
settings.register_profile(
    "any-speed",
    # Hypothesis has a profile for CI, which takes the same examples in each run.
    parent=settings(),
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("any-speed")
