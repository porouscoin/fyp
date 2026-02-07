"""Routes for trends analysis (FastAPI)."""
from __future__ import annotations

import threading

from fastapi import APIRouter, Request

router = APIRouter(tags=["trends"])


@router.get("/trends/data")
async def get_trends_data(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"success": False, "error": "Trends service not initialized"}

    trends_data = trends_service.get_trends_data()
    if trends_data is None:
        return {"success": False, "error": "No trends data available"}

    chart_data = trends_service.get_trend_chart_data()
    if chart_data is None:
        return {"success": False, "error": "Could not generate chart data"}

    return {"success": True, "chart_data": chart_data}


@router.get("/trends/summary")
async def get_trends_summary(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"success": False, "error": "Trends service not initialized"}

    summary = trends_service.get_trends_summary()
    if summary is None:
        return {"success": False, "error": "No trends summary available"}

    return {"success": True, "summary": summary}


@router.get("/trends/wordclouds")
async def get_trends_wordclouds(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"success": False, "error": "Trends service not initialized"}

    wordclouds = trends_service.get_trends_wordclouds()
    cluster_labels = {}

    trends_data = trends_service.get_trends_data()
    if trends_data:
        cluster_labels = {str(k): v for k, v in trends_data.cluster_labels.items()}

    return {"success": True, "wordclouds": wordclouds, "cluster_labels": cluster_labels}


@router.get("/trends/status")
async def get_trends_status(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"available": False, "reason": "Trends service not initialized"}

    trends_data = trends_service.get_trends_data()
    if trends_data is None:
        return {"available": False, "reason": "No trends data loaded"}

    return {
        "available": True,
        "total_papers": len(trends_data.df),
        "num_clusters": trends_data.kmeans.n_clusters,
    }


@router.get("/trends/topic-momentum")
async def get_topic_momentum(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"success": False, "error": "Trends service not initialized"}

    momentum_data = trends_service.get_topic_momentum_data()
    if momentum_data is None:
        return {"success": False, "error": "No topic momentum data available"}

    return {"success": True, "data": momentum_data}


@router.get("/trends/venues/status")
async def get_venues_status(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"available": False, "reason": "Trends service not initialized"}

    venues_available = trends_service.venues_available()
    extraction_progress = trends_service.get_venue_extraction_progress()

    return {
        "available": venues_available,
        "is_extracting": extraction_progress["is_extracting"],
        "progress": extraction_progress["progress"],
        "total": extraction_progress["total"],
    }


@router.get("/trends/venues/data")
async def get_venues_data(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"success": False, "error": "Trends service not initialized"}

    if not trends_service.load_venues():
        return {"success": False, "error": "Venues not available. Please extract venues first."}

    venue_data = trends_service.get_venue_trend_data()
    if venue_data is None:
        return {"success": False, "error": "Could not generate venue trend data"}

    return {"success": True, "data": venue_data}


@router.get("/trends/venues/topic-analysis")
async def get_venue_topic_analysis(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"success": False, "error": "Trends service not initialized"}

    if not trends_service.load_venues():
        return {"success": False, "error": "Venues not available. Please extract venues first."}

    analysis_data = trends_service.get_venue_topic_analysis()
    if analysis_data is None:
        return {"success": False, "error": "Could not generate venue-topic analysis"}

    return {"success": True, "data": analysis_data}


@router.post("/trends/venues/extract")
async def extract_venues(request: Request):
    state = request.app.state.app_state
    trends_service = state.trends_service

    if trends_service is None:
        return {"success": False, "error": "Trends service not initialized"}

    progress = trends_service.get_venue_extraction_progress()
    if progress["is_extracting"]:
        return {"success": False, "error": "Venue extraction already in progress"}

    if trends_service.venues_available():
        return {"success": True, "message": "Venues already extracted", "already_exists": True}

    def run_extraction():
        trends_service.extract_venues()

    thread = threading.Thread(target=run_extraction)
    thread.daemon = True
    thread.start()

    return {"success": True, "message": "Venue extraction started", "already_exists": False}
