"""FastAPI backend for resembl – Research Paper Similarity Analysis."""
from __future__ import annotations

import os
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app_core import create_app_state
from app_core.routes import (
    analyze_router,
    search_router,
    system_router,
    progress_router,
    trends_router,
    qa_router,
)

app = FastAPI(title="resembl API", version="1.0.0")

# CORS – allow the Next.js dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared application state
app_state = create_app_state()
app.state.app_state = app_state

# Mount static files if directory exists (wordclouds now stored in DB)
if os.path.isdir("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

# Register routers
app.include_router(analyze_router, prefix="/api")
app.include_router(search_router, prefix="/api")
app.include_router(system_router, prefix="/api")
app.include_router(progress_router, prefix="/api")
app.include_router(trends_router, prefix="/api")
app.include_router(qa_router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    print("Initializing resembl – Research Paper Similarity Analysis...")
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
