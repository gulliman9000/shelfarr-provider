
from typing import Any
from pydantic import BaseModel, Field


class BookRequest(BaseModel):
    id: int | None = None
    title: str | None = None
    author: str | None = None
    book_type: str | None = None
    year: int | None = None
    language: str | None = None
    isbn: str | None = None


class ShelfarrRequest(BaseModel):
    id: int | None = None
    language: str | None = None


class SearchRequest(BaseModel):
    query: str
    request: ShelfarrRequest | None = None
    book: BookRequest | None = None

class DownloadOption(BaseModel):
    filename: str
    format: str | None = None
    size: int | None = None
    url: str | None = None

class SearchResult(BaseModel):
    id: str
    title: str
    author: str | None = None
    format: str | None = None
    language: str | None = None
    size_bytes: int | None = None
    download_type: str = "direct"
    availability: str = "unknown"
    info_url: str | None = None
    published_at: str | None = None
    provider_payload: dict[str, Any] = Field(default_factory=dict)


class SearchResponse(BaseModel):
    results: list[SearchResult]


class AcquireRequest(BaseModel):
    provider_result_id: str
    result: dict[str, Any] = Field(default_factory=dict)
    request: dict[str, Any] = Field(default_factory=dict)
    book: dict[str, Any] = Field(default_factory=dict)
