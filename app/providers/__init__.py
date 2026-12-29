from app.providers.base import BaseProvider
from app.providers.internetarchive import InternetArchiveClient
from app.providers.libgen import LibGenClient


def get_providers() -> dict[str, BaseProvider]:
    """Create and return all registered acquisition providers."""

    return {
        "ia": InternetArchiveClient(timeout=15),
        "libgen": LibGenClient(timeout=15),
    }