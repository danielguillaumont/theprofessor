"""Test-wide configuration.

Hypothesis is derandomized for every test (hard rule 3: seed every random source), so a CI
failure reproduces exactly on any machine. Per-test ``@settings`` inherit this profile.
"""

from hypothesis import settings

settings.register_profile("professor", derandomize=True, database=None, print_blob=True)
settings.load_profile("professor")
