"""Inference adapter factory.

`mock` is the default demo backend. `native` loads B's real pipeline from a
per-model controlled layout and fails closed on any missing/mismatched
artifact. Unknown backend names raise instead of silently defaulting to mock.
"""

from .base import (
    AdapterError,
    AdapterNotConfigured,
    AdapterResult,
    AdapterUnavailable,
    InferenceAdapter,
)
from .mock import MockAdapter
from .native import NativeAdapter

__all__ = [
    "AdapterError",
    "AdapterNotConfigured",
    "AdapterResult",
    "AdapterUnavailable",
    "InferenceAdapter",
    "MockAdapter",
    "NativeAdapter",
    "create_adapter",
]


def create_adapter(backend="mock", model=None, artifact_paths=None, device="cpu"):
    if backend == "mock":
        adapter = MockAdapter()
        adapter.load()
        return adapter
    if backend == "native":
        return NativeAdapter(model, artifact_paths or {}, device=device)
    raise AdapterNotConfigured("unknown inference backend: %r" % (backend,))
