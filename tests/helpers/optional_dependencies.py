"""Keep missing test dependencies visible when the test run requires them."""

import os
from typing import Never

import pytest


def dependency_required(flag: str) -> bool:
    return os.environ.get(flag) == "1"


def skip_or_fail(reason: str, *, flag: str) -> Never:
    if dependency_required(flag):
        pytest.fail(f"{flag}=1 but {reason}", pytrace=False)
    pytest.skip(reason)
