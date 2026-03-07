"""System-oriented routes (FastAPI)."""
from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
import threading
from typing import Optional

import arxiv
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from ..utils.converters import convert_numpy_types
from ..database import get_db_session
from ..models import PdfCache, WordcloudCache

router = APIRouter(tags=["system"])


@router.get("/status")
async def status(request: Request):
    state = request.app.state.app_state
    try:
        if state.df is not None and state.embeddings is not None:
            # Count cached wordclouds from database
            cached_wordclouds = 0
            db = get_db_session()
            try:
                cached_wordclouds = db.query(WordcloudCache).count()
            except Exception:
                pass
            finally:
                db.close()
            status_data = {
                "status": "ready",
                "papers_loaded": int(len(state.df)),
                "clusters": int(state.kmeans.n_clusters) if state.kmeans else 0,
                "cached_wordclouds": cached_wordclouds,
            }
            return convert_numpy_types(status_data)
        return {"status": "not_ready"}
    except Exception as exc:
        print(f"⚠️ Status check error: {exc}")
        return {"status": "error", "message": "Failed to check system status."}


@router.post("/clear-cache")
async def clear_cache(request: Request):
    state = request.app.state.app_state
    try:
        state.visualisation.clear_wordcloud_cache()
        return {"success": True, "message": "Wordcloud cache cleared successfully"}
    except Exception as exc:
        print(f"⚠️ Cache clear error: {exc}")
        return {"success": False, "message": "Failed to clear cache. Please try again."}


class LoadWordcloudsBody(BaseModel):
    assigned_cluster: Optional[int] = None


@router.post("/load-wordclouds")
async def load_remaining_wordclouds(body: LoadWordcloudsBody, request: Request):
    state = request.app.state.app_state
    df = state.df
    topic_model = state.topic_model
    visualisation = state.visualisation

    try:
        if df is None:
            return {"error": "Data not loaded"}

        assigned_cluster = body.assigned_cluster
        if assigned_cluster is None:
            return {"error": "No assigned cluster specified"}

        wordclouds = {}
        generated_count = 0

        for cluster_id in sorted(df["cluster"].unique()):
            if cluster_id == assigned_cluster:
                continue
            try:
                existing_wc = visualisation.generate_wordcloud_base64(None, cluster_id)
                if existing_wc:
                    wordclouds[str(cluster_id)] = existing_wc
                    continue
                cluster_papers = df[df["cluster"] == cluster_id]
                lda_model, _ = topic_model.apply_topic_modeling_to_cluster(cluster_papers, num_topics=5)
                if lda_model:
                    new_wc = visualisation.generate_wordcloud_base64(lda_model, cluster_id)
                    if new_wc:
                        wordclouds[str(cluster_id)] = new_wc
                        generated_count += 1
            except Exception:
                continue

        return {
            "success": True,
            "wordclouds": wordclouds,
            "generated_count": generated_count,
            "total_loaded": len(wordclouds),
        }
    except Exception as exc:
        print(f"⚠️ Background loading error: {exc}")
        return {"error": "Failed to load wordclouds. Please try again."}


class LoadAbstractBody(BaseModel):
    arxiv_id: str = ""


@router.post("/load-abstract")
async def load_abstract(body: LoadAbstractBody, request: Request):
    try:
        arxiv_id = body.arxiv_id.strip()
        if not arxiv_id:
            return {"success": False, "error": "No ArXiv ID provided", "abstract": "ArXiv ID not available.", "arxiv_id": ""}

        if "arxiv.org" in arxiv_id:
            arxiv_id = arxiv_id.split("/")[-1]
        arxiv_id = arxiv_id.replace(".pdf", "")
        arxiv_id = re.sub(r"v\d+$", "", arxiv_id)

        if not arxiv_id:
            return {"success": False, "error": "Invalid ArXiv ID format", "abstract": "Unable to extract valid ArXiv ID.", "arxiv_id": arxiv_id}

        client = arxiv.Client()
        search = arxiv.Search(id_list=[arxiv_id])

        try:
            arxiv_paper = next(client.results(search), None)
        except Exception as api_error:
            print(f"⚠️ ArXiv API error: {api_error}")
            return {"success": False, "error": "Could not reach arXiv. Please try again later.", "abstract": "Error accessing ArXiv API.", "arxiv_id": arxiv_id}

        if arxiv_paper and arxiv_paper.summary:
            abstract = arxiv_paper.summary.strip()
            return {"success": True, "abstract": abstract, "title": arxiv_paper.title.strip(), "arxiv_id": arxiv_id}

        return {"success": False, "error": "Paper not found on ArXiv", "abstract": f"Abstract not available for {arxiv_id}.", "arxiv_id": arxiv_id}
    except Exception as exc:
        print(f"⚠️ Abstract load error: {exc}")
        return {"success": False, "error": "Something went wrong while loading the abstract.", "abstract": "Unexpected error.", "arxiv_id": ""}


class SummarizeSectionsBody(BaseModel):
    arxiv_id: Optional[str] = None
    pdf_url: Optional[str] = None
    title: Optional[str] = None
    session_id: Optional[str] = None
    existing_sections: Optional[list] = None


@router.post("/summarize-sections")
async def summarize_sections(body: SummarizeSectionsBody, request: Request):
    state = request.app.state.app_state
    summarizer = state.summarizer
    progress_manager = state.progress

    if body.session_id:
        progress_manager.create_session(body.session_id)

    def emit(step, message, completed=False, progress=None, extra=None):
        if body.session_id:
            progress_manager.send(body.session_id, step, message, completed=completed, progress=progress, extra=extra)

    if summarizer is None or not summarizer.is_configured:
        emit("summary", "Section summarisation is not configured.", True, 0.0)
        emit("complete", "Section summarisation finished.", True, 0.0)
        return {"success": False, "message": "Section summarisation is not configured."}

    if not body.arxiv_id and not body.pdf_url:
        emit("summary", "An ArXiv ID or PDF URL is required.", True, 0.0)
        emit("complete", "Section summarisation finished.", True, 0.0)
        return {"success": False, "message": "An ArXiv ID or PDF URL is required."}

    try:
        # Resolve pdf_url for local temp files
        resolved_pdf_url = body.pdf_url
        if resolved_pdf_url:
            resolved_pdf_url = str(resolved_pdf_url)
            if resolved_pdf_url.startswith("/api/temp-pdf/"):
                fname = os.path.basename(resolved_pdf_url)
                lpath = os.path.abspath(os.path.join("temp_uploads", fname))
                if os.path.exists(lpath):
                    resolved_pdf_url = lpath
                else:
                    # Try PdfCache DB
                    db = get_db_session()
                    try:
                        cached = db.query(PdfCache).filter_by(filename=fname).first()
                        if cached:
                            os.makedirs("temp_uploads", exist_ok=True)
                            with open(lpath, "wb") as f:
                                f.write(cached.pdf_data)
                            resolved_pdf_url = lpath
                    except Exception:
                        pass
                    finally:
                        db.close()
        resolved_arxiv_id = str(body.arxiv_id) if body.arxiv_id else None

        emit("summary", "Starting section summarisation...", False, 0.0)
        result = summarizer.summarize_sections(
            arxiv_id=resolved_arxiv_id,
            pdf_url=resolved_pdf_url,
            title=body.title,
            existing_sections=body.existing_sections,
            progress_callback=lambda step, message, completed, progress, extra: emit(step, message, completed, progress, extra),
        )
        emit("complete", "Section summarisation complete.", True, 100.0)
        return result
    except Exception as exc:
        print(f"⚠️ Summarise sections error: {exc}")
        emit("summary", "Something went wrong during summarisation. Please try again.", True, 0.0)
        emit("complete", "Section summarisation finished with errors.", True, 0.0)
        return {"success": False, "message": "Something went wrong during summarisation. Please try again."}


@router.post("/summarize-sections-stream")
async def summarize_sections_stream(body: SummarizeSectionsBody, request: Request):
    """SSE endpoint that streams each section summary as it completes."""
    state = request.app.state.app_state
    summarizer = state.summarizer

    if summarizer is None or not summarizer.is_configured:
        async def error_not_configured():
            yield f"data: {json.dumps({'type': 'error', 'message': 'Section summarisation is not configured.'})}\n\n"
        return StreamingResponse(error_not_configured(), media_type="text/event-stream")

    if not body.arxiv_id and not body.pdf_url:
        async def error_no_id():
            yield f"data: {json.dumps({'type': 'error', 'message': 'An ArXiv ID or PDF URL is required.'})}\n\n"
        return StreamingResponse(error_no_id(), media_type="text/event-stream")

    # Resolve pdf_url: convert relative /api/temp-pdf/... paths to absolute local paths
    resolved_pdf_url = body.pdf_url
    if resolved_pdf_url:
        resolved_pdf_url = str(resolved_pdf_url)  # ensure plain string
        if resolved_pdf_url.startswith("/api/temp-pdf/"):
            filename = os.path.basename(resolved_pdf_url)
            local_path = os.path.abspath(os.path.join("temp_uploads", filename))
            if os.path.exists(local_path):
                print(f"📂 Resolved temp PDF URL to local path: {local_path}")
                resolved_pdf_url = local_path
            else:
                # Try PdfCache DB
                db = get_db_session()
                try:
                    cached = db.query(PdfCache).filter_by(filename=filename).first()
                    if cached:
                        os.makedirs("temp_uploads", exist_ok=True)
                        with open(local_path, "wb") as f:
                            f.write(cached.pdf_data)
                        print(f"\U0001f4c2 Restored temp PDF from DB to: {local_path}")
                        resolved_pdf_url = local_path
                    else:
                        print(f"\u26a0\ufe0f Temp PDF file not found: {local_path}")
                except Exception:
                    print(f"\u26a0\ufe0f Temp PDF file not found: {local_path}")
                finally:
                    db.close()

    resolved_arxiv_id = str(body.arxiv_id) if body.arxiv_id else None

    # Use an asyncio.Queue so the generator can await without blocking the event loop
    loop = asyncio.get_event_loop()
    aq: asyncio.Queue = asyncio.Queue()

    def progress_callback(step, message, completed=False, progress=None, extra=None):
        event = {
            "type": "progress",
            "step": step,
            "message": message,
            "completed": completed,
            "progress": progress,
        }
        if extra and "section" in extra:
            event["type"] = "section"
            event["section"] = extra["section"]
        # Thread-safe put into the asyncio queue
        loop.call_soon_threadsafe(aq.put_nowait, event)

    def run_summarizer():
        try:
            print(f"\n🤖 Starting summarisation thread...")
            print(f"   arxiv_id={resolved_arxiv_id}, pdf_url={resolved_pdf_url}, title={body.title}")
            result = summarizer.summarize_sections(
                arxiv_id=resolved_arxiv_id,
                pdf_url=resolved_pdf_url,
                title=body.title,
                existing_sections=body.existing_sections,
                progress_callback=progress_callback,
            )
            loop.call_soon_threadsafe(
                aq.put_nowait,
                {"type": "complete", "result": convert_numpy_types(result)},
            )
            print("✅ Summarisation thread finished.")
        except Exception as exc:
            print(f"❌ Summarisation thread error: {exc}")
            import traceback
            traceback.print_exc()
            loop.call_soon_threadsafe(
                aq.put_nowait,
                {"type": "error", "message": "Something went wrong during summarisation. Please try again."},
            )

    thread = threading.Thread(target=run_summarizer, daemon=True)
    thread.start()

    async def event_generator():
        while True:
            try:
                event = await asyncio.wait_for(aq.get(), timeout=180)
            except asyncio.TimeoutError:
                yield f"data: {json.dumps({'type': 'error', 'message': 'Timeout waiting for summarisation.'})}\n\n"
                break
            payload = json.dumps(event, default=str)
            print(f"  📤 SSE: {event.get('type')} – {event.get('message', '')[:80]}")
            yield f"data: {payload}\n\n"
            if event.get("type") in ("complete", "error"):
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/temp-pdf/{filename:path}")
async def serve_temp_pdf(filename: str):
    safe_name = os.path.basename(filename)
    if not safe_name.lower().endswith(".pdf"):
        return {"error": "Not found"}

    # Try serving from PdfCache DB first
    db = get_db_session()
    try:
        cached = db.query(PdfCache).filter_by(filename=safe_name).first()
        if cached:
            return Response(
                content=cached.pdf_data,
                media_type="application/pdf",
                headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
            )
    except Exception:
        pass
    finally:
        db.close()

    # Fall back to filesystem
    temp_dir = os.path.abspath("temp_uploads")
    file_path = os.path.join(temp_dir, safe_name)
    if not os.path.exists(file_path):
        return {"error": "Not found"}

    return FileResponse(file_path, media_type="application/pdf")
