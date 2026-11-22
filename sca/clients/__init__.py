"""Backend clients (ADR-003): `DataBackend` protocol, mock fixtures, live HTTP adapters."""

from pathlib import Path

from sca.clients.base import DataBackend
from sca.clients.live import LiveBackend
from sca.clients.mock import MockBackend
from sca.config import Settings

__all__ = ["DataBackend", "LiveBackend", "MockBackend", "get_backend"]


def get_backend(settings: Settings) -> DataBackend:
    """Factory: ``mock`` -> fixture-backed MockBackend; ``live`` -> HTTP adapters."""
    if settings.sca_backend == "mock":
        return MockBackend(Path(settings.sca_fixture_dir))
    return LiveBackend(settings)
