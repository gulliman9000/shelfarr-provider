from typing import Any
from urllib.parse import parse_qs, quote, urljoin, urlparse

import httpx

from app.providers.base import BaseProvider, ProviderError


class LibGenError(ProviderError):
    """Raised when a LibGen API request fails."""


class LibGenClient(BaseProvider):
    """Shelfarr adapter for the LibGen catalogue and acquisition API."""

    source_name = "libgen"

    def __init__(
        self,
        timeout: int = 30,
        domain: str = "https://libgen.xyz",
    ):
        self.timeout = timeout
        self.domain = domain.rstrip("/")

    async def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
            ) as client:
                response = await client.get(
                    f"{self.domain}{path}",
                    params=params,
                )
                response.raise_for_status()
                data = response.json()

        except (httpx.HTTPError, ValueError) as exc:
            raise LibGenError(
                f"LibGen API request failed: {exc}"
            ) from exc

        if data.get("isError"):
            raise LibGenError(
                f"LibGen API returned an error: {data}"
            )

        return data.get("result") or {}

    async def search(
        self,
        query: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        query = " ".join(query.strip().split())

        if len(query) < 3:
            return []

        result = await self._get(
            "/api/search/by-params",
            params={
                "query": query,
                "collection": "libgen",
                "from": 0,
            },
        )

        books = result.get("books") or []
        results = []

        for book in books:
            identifier = book.get("id")
            title = book.get("title")

            if not identifier or not title:
                continue

            authors = book.get("author") or []

            if isinstance(authors, str):
                authors = [authors]

            authors = [
                str(author).strip()
                for author in authors
                if author and str(author).strip()
            ]

            try:
                size_bytes = int(book.get("fileSize"))
            except (TypeError, ValueError):
                size_bytes = None

            file_format = (
                str(book.get("fileExtension") or "").strip().upper()
                or None
            )


            results.append({
                "source": self.source_name,
                "id": str(identifier),
                "identifier": str(identifier),
                "title": str(title).strip(),
                "authors": authors,
                "year": book.get("year"),
                "language": book.get("language"),
                "format": file_format,
                "size": size_bytes,
                "info_url": (
                    f"{self.domain}/book/{quote(str(identifier))}"
                ),
                "downloads": [{
                    "filename": (
                        f"{identifier}.{file_format.lower()}"
                        if file_format else str(identifier)
                    ),
                    "format": file_format,
                    "size": size_bytes,
                    "url": None,
                }],
            })


            if len(results) >= limit:
                break

        return results

    async def search_books(
        self,
        query: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Return catalogue records in the common provider format."""

        return await self.search(query, limit)

    async def get_metadata(
        self,
        identifier: str,
    ) -> dict[str, Any]:
        if not identifier:
            raise ValueError("Missing LibGen book ID.")

        return await self._get(
            "/api/search/by-id",
            params={"id": identifier},
        )

    async def get_download_links(
        self,
        identifier: str,
    ) -> dict[str, Any]:
        if not identifier:
            raise ValueError("Missing LibGen book ID.")

        return await self._get(
            "/api/download/links-by-id",
            params={"id": identifier},
        )

    async def _resolve_mirror(
        self,
        client: httpx.AsyncClient,
        mirror_url: str,
    ) -> str:
        """Resolve one LibGen mirror to its final artifact URL."""

        parsed = urlparse(mirror_url)

        if parsed.scheme != "https" or not parsed.hostname:
            raise LibGenError("Invalid LibGen mirror URL.")

        token = parse_qs(parsed.query).get("l", [None])[0]

        if not token:
            raise LibGenError("Mirror URL does not contain an acquisition token.")

        base_url = f"{parsed.scheme}://{parsed.netloc}/"

        # Ask the mirror to decrypt its acquisition token.
        response = await client.post(
            urljoin(base_url, "/api/decrypt"),
            params={"l": token},
        )
        response.raise_for_status()

        try:
            metadata = response.json()
        except ValueError as exc:
            raise LibGenError(
                "Mirror returned an invalid decryption response."
            ) from exc

        download_link = metadata.get("downloadLink")

        if not download_link:
            raise LibGenError(
                "Mirror did not return a downloadLink."
            )

        # Resolve the relative download endpoint against the mirror.
        download_url = urljoin(base_url, download_link)

        # Follow redirects, but do not read or save the response body.
        async with client.stream("GET", download_url) as download:
            download.raise_for_status()

            disposition = download.headers.get(
                "content-disposition", ""
            ).lower()

            if "attachment" not in disposition:
                raise LibGenError(
                    "Mirror did not return a direct attachment URL."
                )

            return str(download.url)

    async def acquire(
        self,
        identifier: str,
        filename: str | None = None,
    ) -> str:
        """
        Resolve available LibGen mirrors and return one direct artifact URL.

        Does not download or save the artifact.
        """

        if not identifier:
            raise ValueError("Missing LibGen book ID.")

        destinations = await self.get_download_links(identifier)
        mirror_links = destinations.get("links") or []

        if not mirror_links:
            raise LibGenError(
                "LibGen returned no acquisition mirrors."
            )

        errors = []

        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=True,
        ) as client:

            for mirror_url in mirror_links:
                try:
                    return await self._resolve_mirror(
                        client,
                        mirror_url,
                    )

                except (httpx.HTTPError, LibGenError, ValueError) as exc:
                    errors.append(
                        f"{urlparse(mirror_url).hostname}: {exc}"
                    )

        raise LibGenError(
            "No LibGen mirror could provide a direct artifact URL. "
            + "; ".join(errors)
        )
