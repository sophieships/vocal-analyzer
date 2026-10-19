"""Practice takes scored against the served pitch band: the goal dwell counts
frames inside the raw inclusive band, with no near margin widening it. The
cases live in ``tests/web_golden/practice_flow_target_cases.mjs`` and run with
the rest of ``practice_flow.mjs`` through the ``flow`` fixture."""

from __future__ import annotations


def test_goal_dwell_uses_raw_inclusive_band_for_one_second_of_frames(flow) -> None:
    inside, below, low, high = flow["goal_dwell_uses_raw_band"]
    assert inside == {"dwell": 1, "scored": 1, "cells": ["0:01", "100%"]}
    assert below == {"dwell": 0, "scored": 1, "cells": ["0:00", "0%"]}
    assert low == {"dwell": 1, "scored": 1, "cells": ["0:01", "100%"]}
    assert high == {"dwell": 1, "scored": 1, "cells": ["0:01", "100%"]}
