"""Await thread work that must finish before its caller can release resources."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from contextlib import suppress
from typing import Any, TypeVar

import anyio

_T = TypeVar("_T")


async def finish_on_cancel(
    operation: Coroutine[Any, Any, _T], *, discard: Callable[[_T], None] | None = None
) -> _T:
    task = asyncio.create_task(operation)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Cancellation of the request cannot stop the thread. Shield the drain
        # from AnyIO cancel scopes so we wait once without spinning, while keeping
        # inputs and locks alive until the worker exits.
        with anyio.CancelScope(shield=True):
            while not task.done():
                with suppress(asyncio.CancelledError):
                    await asyncio.wait({task})
            if not task.cancelled() and task.exception() is None and discard is not None:
                await finish_on_cancel(asyncio.to_thread(discard, task.result()))
        raise
