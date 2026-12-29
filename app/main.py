from urllib.parse import quote, unquote

from fastapi import FastAPI, HTTPException

from app.models import (
    SearchRequest,
    SearchResponse,
    SearchResult,
    AcquireRequest,
    DownloadOption,
)


from app.providers import get_providers
from app.providers.base import ProviderError

import logging

logger = logging.getLogger(__name__)


app = FastAPI(
    title="Shelfarr Acquisition Provider",
    version="0.2.0",
    description="Multi-source book search and acquisition provider for Shelfarr.",
)


# ---------------------------------------------------------
# Source registry
# ---------------------------------------------------------

sources = get_providers()


# ---------------------------------------------------------
# Health
# ---------------------------------------------------------

@app.get("/health")
async def health():
    return {"status": "ok"}


# ---------------------------------------------------------
# normalise dates for shelfarr
# ---------------------------------------------------------

def normalise_published_at(year: any) -> str | None:
    if not year:
        return None

    value = str(year).strip()

    if value.isdigit() and len(value) == 4:
        return f"{value}-01-01"

    return value


# ---------------------------------------------------------
# Search

# ---------------------------------------------------------

@app.post("/search", response_model=SearchResponse)
async def search(request: SearchRequest):

    query = request.query.strip()

    if not query:
        return SearchResponse(results=[])

    results = []
    failed_sources = []
    successful_sources = 0

    for source_id, client in sources.items():

        try:
            books = await client.search_books(
                query=query,
                limit=20,
            )

        except ProviderError as exc:
            failed_sources.append(f"{source_id}: {exc}")
            logger.warning("%s search failed: %s", source_id, exc)
            continue

        except Exception as exc:
            failed_sources.append(f"{source_id}: {exc}")
            logger.exception("%s provider error", source_id)
            continue

        successful_sources += 1

        for book in books:

            identifier = book.get("identifier") or book.get("id")
            title = book.get("title")

            if not identifier or not title:
                continue

            authors = book.get("authors") or []

            if isinstance(authors, str):
                authors = [authors]

            author = ", ".join(
                str(item) for item in authors if item
            ) or None

            language = book.get("language")

            if isinstance(language, list):
                language = language[0] if language else None

            year = book.get("year") or book.get("publication_date")

            downloads = [
                DownloadOption.model_validate(item)
                for item in (book.get("downloads") or [])
            ]

            # Process each available acquisition option.
            for download in downloads:

                filename = download.filename

                if not filename:
                    continue

                file_format = download.format

                if not file_format:
                    file_format = filename.rsplit(".", 1)[-1].upper()

                size_bytes = download.size

                result_id = (
                    f"{source_id}:"
                    f"{quote(str(identifier), safe='')}:"
                    f"{quote(str(filename), safe='')}"
                )

                results.append(
                    SearchResult(
                        id=result_id,
                        title=title,
                        author=author,
                        format=file_format,
                        language=language,
                        size_bytes=size_bytes,
                        download_type="direct",
                        availability="available",
                        info_url=book.get("info_url"),
                        published_at=normalise_published_at(year),
                        provider_payload={
                            "source": source_id,
                            "identifier": identifier,
                            "filename": filename,
                            "url": download.url,
                        },
                    )
                )

    if successful_sources == 0:
        raise HTTPException(
            status_code=502,
            detail={
                "message": "All acquisition providers failed.",
                "errors": failed_sources,
            },
        )

    return SearchResponse(results=results)


# ---------------------------------------------------------
# Acquire
# ---------------------------------------------------------

@app.post("/acquire")
async def acquire(request: AcquireRequest):

    result_id = request.provider_result_id

    try:
        source_id, encoded_identifier, encoded_filename = result_id.split(
            ":",
            2,
        )
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid provider result ID.",
        )

    client = sources.get(source_id)

    if client is None:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown acquisition source: {source_id}",
        )

    identifier = unquote(encoded_identifier)
    filename = unquote(encoded_filename)

    try:
        download_url = await client.acquire(
            identifier=identifier,
            filename=filename,
        )

        if not isinstance(download_url, str) or not download_url.strip():
            raise ProviderError(
                f"{source_id} returned an empty or invalid acquisition URL."
            )

        if not download_url.startswith(("https://", "http://")):
            raise ProviderError(
                f"{source_id} returned a URL that is not HTTP or HTTPS."
            )
    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except ProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"{source_id} acquisition failed: {exc}",
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"{source_id} provider error: {exc}",
        ) from exc

    return {
        "download_type": "direct",
        "direct_url": download_url,
    }
