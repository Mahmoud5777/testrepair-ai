"""Cooperative cancellation and stage notifications for the shared execution services."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event

_control: ContextVar[tuple[Event, Callable[[str], None]] | None] = ContextVar("operation_control", default=None)


class OperationCancelled(KeyboardInterrupt):
    pass


@contextmanager
def controlled_operation(cancel: Event, on_stage: Callable[[str], None]) -> Iterator[None]:
    token = _control.set((cancel, on_stage))
    try:
        yield
    finally:
        _control.reset(token)


def cancellation() -> Event | None:
    control = _control.get()
    return control[0] if control else None


def checkpoint() -> None:
    cancel = cancellation()
    if cancel is not None and cancel.is_set():
        raise OperationCancelled("Operation cancelled.")


def progress(stage: str) -> None:
    checkpoint()
    if (control := _control.get()) is not None:
        control[1](stage)
