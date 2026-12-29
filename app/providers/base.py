
from abc import ABC, abstractmethod
from typing import Any


class ProviderError(Exception):
    """Base exception for acquisition provider errors."""


class BaseProvider(ABC):
    """Common interface for Shelfarr acquisition providers."""

    source_name: str

    @abstractmethod
    async def search_books(
        self,
        query: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Search the provider catalogue."""

    @abstractmethod
    async def acquire(
        self,
        identifier: str,
        filename: str | None = None,
    ) -> str:
        """Return the selected acquisition URL."""
