import re
from typing import Any
from urllib.parse import quote

import httpx

from app.providers.base import BaseProvider, ProviderError


SEARCH_URL = "https://archive.org/advancedsearch.php"
METADATA_URL = "https://archive.org/metadata"


SEARCH_FIELDS = [
    "identifier",
    "title",
    "creator",
    "date",
    "year",
    "description",
    "language",
    "licenseurl",
    "rights",
    "mediatype",
    "isbn",
]


class InternetArchiveError(ProviderError):
    """Raised when an Internet Archive request fails."""


class InternetArchiveClient(BaseProvider):
    """Client for searching and retrieving Internet Archive books."""

    source_name = "internetarchive"

    def __init__(self, timeout: int = 15):
        self.timeout = timeout
        self.headers = {
            "User-Agent": "ShelfarrProvider/0.1"
        }

    async def search(
        self,
        query: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        query = " ".join(query.strip().casefold().split())

        if not query:
            return []

        terms = re.findall(r"[\w]+", query)

        if not terms:
            return []

        term_clauses = [
            f'(title:({term}) OR creator:({term}))'
            for term in terms
        ]

        search_query = (
            "mediatype:texts AND "
            + " AND ".join(term_clauses)
        )

        params = {
            "q": search_query,
            "fl[]": SEARCH_FIELDS,
            "rows": max(1, min(limit * 3, 100)),
            "page": 1,
            "output": "json",
        }

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                headers=self.headers,
            ) as client:
                response = await client.get(SEARCH_URL, params=params)
                response.raise_for_status()

        except httpx.HTTPError as exc:
            raise InternetArchiveError(
                f"Internet Archive search failed: {exc}"
            ) from exc

        try:
            data = response.json()
            documents = data.get("response", {}).get("docs", [])
        except (ValueError, AttributeError) as exc:
            raise InternetArchiveError(
                "Internet Archive returned invalid search data."
            ) from exc

        results = []

        for record in documents:
            identifier = record.get("identifier")
            title = record.get("title")

            if not identifier or not title:
                continue

            if record.get("mediatype") != "texts":
                continue

            creators = record.get("creator") or []

            if isinstance(creators, str):
                creators = [creators]

            searchable_text = " ".join(
                [str(title)] + [str(author) for author in creators]
            ).casefold()

            if not all(term in searchable_text for term in terms):
                continue

            results.append(self._normalise_record(record))

            if len(results) >= limit:
                break

        return results

    async def get_metadata(
        self,
        identifier: str,
    ) -> dict[str, Any]:

        if not identifier.strip():
            raise ValueError("An item identifier is required.")

        url = f"{METADATA_URL}/{quote(identifier, safe='')}"

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                headers=self.headers,
            ) as client:
                response = await client.get(url)
                response.raise_for_status()

        except httpx.HTTPError as exc:
            raise InternetArchiveError(
                f"Internet Archive metadata request failed: {exc}"
            ) from exc

        try:
            return response.json()
        except ValueError as exc:
            raise InternetArchiveError(
                "Internet Archive returned invalid metadata JSON."
            ) from exc

    async def inspect_downloads(
        self,
        identifier: str,
    ) -> dict[str, Any]:

        data = await self.get_metadata(identifier)

        metadata = data.get("metadata", {})
        files = data.get("files", [])

        restricted_value = metadata.get(
            "access-restricted-item",
            False,
        )

        access_restricted = str(restricted_value).lower() in (
            "true", "1", "yes"
        )

        creator = metadata.get("creator", [])
        if isinstance(creator, str):
            creator = [creator]

        isbns = metadata.get("isbn", [])
        if isinstance(isbns, str):
            isbns = [isbns]

        candidates = []

        if not access_restricted:
            for file in files:
                filename = file.get("name", "")

                if not filename.lower().endswith((".epub", ".pdf")):
                    continue

                private_value = file.get("private", False)
                is_private = str(private_value).lower() in (
                    "true", "1", "yes"
                )

                if is_private:
                    continue

                candidates.append({
                    "filename": filename,
                    "format": filename.rsplit(".", 1)[-1].upper(),
                    "size": file.get("size"),
                    "private": False,
                    "url": (
                        f"https://archive.org/download/"
                        f"{quote(identifier, safe='')}/"
                        f"{quote(filename, safe='/')}"
                    ),
                })

        return {
            "identifier": identifier,
            "title": metadata.get("title"),
            "authors": creator,
            "year": metadata.get("year") or metadata.get("date"),
            "language": metadata.get("language"),
            "isbns": isbns,
            "rights": metadata.get("rights"),
            "license_url": metadata.get("licenseurl"),
            "access_restricted": access_restricted,
            "downloadable": bool(candidates),
            "downloads": candidates,
        }

    async def search_books(
        self,
        query: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Search for books and return records with downloadable files."""

        records = await self.search(query, limit)
        results = []

        for record in records:
            details = await self.inspect_downloads(record["id"])

            if not details["downloadable"]:
                continue

            results.append({
                **record,
                **details,
                "source": self.source_name,
            })

        return results

    async def acquire(
        self,
        identifier: str,
        filename: str | None = None,
    ) -> str:
        """Resolve a selected Internet Archive file."""

        if not filename:
            raise ValueError("A filename is required for Internet Archive acquisition.")

        details = await self.inspect_downloads(identifier)

        for file in details["downloads"]:
            if file["filename"] == filename:
                return file["url"]

        raise ValueError("Requested download file is unavailable.")

    @staticmethod
    def _normalise_record(
        record: dict[str, Any],
    ) -> dict[str, Any]:

        identifier = record.get("identifier")

        creators = record.get("creator", [])
        if isinstance(creators, str):
            creators = [creators]

        languages = record.get("language", [])
        if isinstance(languages, str):
            languages = [languages]

        isbns = record.get("isbn", [])
        if isinstance(isbns, str):
            isbns = [isbns]

        return {
            "source": "internetarchive",
            "id": identifier,
            "title": record.get("title"),
            "authors": creators,
            "publication_date": record.get("date"),
            "year": record.get("year"),
            "description": record.get("description"),
            "languages": languages,
            "license_url": record.get("licenseurl"),
            "rights": record.get("rights"),
            "media_type": record.get("mediatype"),
            "info_url": f"https://archive.org/details/{identifier}",
            "cover_url": f"https://archive.org/services/img/{identifier}",
            "isbns": isbns,
        }
