
from fastapi import FastAPI, HTTPException

from app.models import (
    SearchRequest,
    SearchResponse,
    AcquireRequest,
)

app = FastAPI(
    title="Shelfarr Acquisition Provider",
    version="0.1.0",
)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/search", response_model=SearchResponse)
async def search(request: SearchRequest):
    # Catalogue adapters will be connected here.
    return SearchResponse(results=[])


@app.post("/acquire")
async def acquire(request: AcquireRequest):
    raise HTTPException(
        status_code=501,
        detail="No authorised acquisition source configured",
    )


