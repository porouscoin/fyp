"""Venue extraction service for research papers."""
from __future__ import annotations

import os
import re
import tempfile
from typing import Dict, List, Optional, Any

import pandas as pd
import requests

from app_core.database import get_db_session
from app_core.models import PaperVenue

try:
    import PyPDF2
except ImportError:
    PyPDF2 = None


VENUE_KEYWORDS = [
    "IEEE", "ACM", "Springer", "Elsevier", "MDPI",
    "Taylor & Francis", "Nature", "Science",
    "NeurIPS", "ICLR", "ICML", "CVPR", "ECCV", "ICCV",
    "AAAI", "IJCAI", "ACL", "EMNLP", "NAACL", "COLING",
    "USENIX", "S&P", "CCS", "NDSS"
]

DOI_PUBLISHERS = {
    "10.1109": "IEEE",
    "10.1145": "ACM",
    "10.1007": "Springer",
    "10.1016": "Elsevier",
    "10.3390": "MDPI",
    "10.1038": "Nature",
    "10.1126": "Science"
}


class VenueExtractor:
    """Service for extracting publication venues from papers."""

    def __init__(self):
        self._venues_df: Optional[pd.DataFrame] = None
        self._is_extracting = False
        self._extraction_progress = 0
        self._extraction_total = 0

    def _publisher_from_doi_prefix(self, doi: Optional[str]) -> Optional[str]:
        """Get publisher from DOI prefix."""
        if not doi:
            return None
        try:
            prefix = doi.split("/")[0]
            return DOI_PUBLISHERS.get(prefix)
        except Exception:
            return None

    def _crossref_lookup(self, doi: Optional[str]) -> Optional[str]:
        """Look up venue from CrossRef API."""
        if not doi:
            return None
        try:
            r = requests.get(
                f"https://api.crossref.org/works/{doi}",
                timeout=5,
                headers={"User-Agent": "ResearchTrendsApp/1.0"}
            )
            if r.status_code == 200:
                msg = r.json().get("message", {})
                venue = msg.get("container-title")
                if venue and len(venue) > 0:
                    return venue[0]
        except Exception:
            pass
        return None

    def _extract_pdf_text_safe(self, pdf_url: str) -> str:
        """Safely extract text from PDF URL."""
        if PyPDF2 is None:
            return ""
        try:
            r = requests.get(pdf_url, timeout=15)
            if r.status_code != 200:
                return ""
            
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(r.content)
                tmp_path = tmp.name
            
            try:
                reader = PyPDF2.PdfReader(tmp_path)
                text = ""
                # Only read first 3 pages for efficiency
                for i, page in enumerate(reader.pages[:3]):
                    t = page.extract_text()
                    if t:
                        text += t + " "
                return text
            finally:
                os.unlink(tmp_path)
        except Exception:
            return ""

    def _pdf_keyword_match(self, text: str) -> Optional[str]:
        """Match venue keywords in PDF text."""
        if not text:
            return None
        text_lower = text.lower()
        for v in VENUE_KEYWORDS:
            if v.lower() in text_lower:
                return v
        return None

    def _extract_venue_for_paper(self, row: pd.Series) -> str:
        """Extract venue for a single paper using multiple strategies."""
        journal_ref = row.get("journal_ref")
        doi = row.get("doi")
        pdf_url = row.get("pdf_url")

        final_venue = None

        # Rule 1: If journal_ref exists
        if isinstance(journal_ref, str) and len(journal_ref) > 3:
            final_venue = journal_ref.split(",")[0].strip()

        # Rule 2: DOI prefix
        if not final_venue:
            pref = self._publisher_from_doi_prefix(doi)
            if pref:
                final_venue = pref

        # Rule 3: CrossRef lookup
        if not final_venue and doi:
            cr = self._crossref_lookup(doi)
            if cr:
                final_venue = cr

        # Rule 4: PDF scan (only if other methods fail)
        if not final_venue and isinstance(pdf_url, str) and pdf_url.startswith("http"):
            text = self._extract_pdf_text_safe(pdf_url)
            m = self._pdf_keyword_match(text)
            if m:
                final_venue = m

        # Default
        if not final_venue:
            final_venue = "Unknown"

        return final_venue

    def venues_exist(self) -> bool:
        """Check if venues data exists in the database."""
        db = get_db_session()
        try:
            return db.query(PaperVenue).first() is not None
        except Exception:
            return False
        finally:
            db.close()

    def load_venues(self) -> Optional[pd.DataFrame]:
        """Load venues from database cache."""
        db = get_db_session()
        try:
            rows = db.query(PaperVenue).all()
            if not rows:
                return None
            data = [{"id": r.paper_id, "year": r.year, "venue": r.venue} for r in rows]
            self._venues_df = pd.DataFrame(data)
            print(f"✅ Loaded {len(self._venues_df)} venue records from database")
            return self._venues_df
        except Exception as e:
            print(f"❌ Error loading venues from database: {e}")
            return None
        finally:
            db.close()

    def extract_venues(self, df: pd.DataFrame, progress_callback=None) -> pd.DataFrame:
        """Extract venues for all papers in dataframe."""
        if self._is_extracting:
            print("⚠️ Venue extraction already in progress")
            return None

        self._is_extracting = True
        self._extraction_total = len(df)
        self._extraction_progress = 0

        venues = []
        print(f"\n🔍 Extracting venues for {len(df)} papers...")

        for idx, row in df.iterrows():
            venue = self._extract_venue_for_paper(row)
            venues.append(venue)
            
            self._extraction_progress = len(venues)
            
            if progress_callback and len(venues) % 10 == 0:
                progress_callback(len(venues), len(df))
            
            if len(venues) % 50 == 0:
                print(f"📊 Progress: {len(venues)}/{len(df)} papers processed")

        # Create venues dataframe
        venues_df = df[["id", "year"]].copy() if "id" in df.columns else df[["year"]].copy()
        venues_df["venue"] = venues
        
        # Save to database
        db = get_db_session()
        try:
            for _, row in venues_df.iterrows():
                pv = PaperVenue(
                    paper_id=int(row["id"]) if "id" in row and pd.notna(row.get("id")) else None,
                    year=int(row["year"]) if pd.notna(row.get("year")) else None,
                    venue=str(row.get("venue", "Unknown")),
                )
                db.add(pv)
            db.commit()
            print(f"✅ Venue extraction complete! Saved {len(venues_df)} records to database")
        except Exception as e:
            db.rollback()
            print(f"⚠️ Error saving venues to database: {e}")
        finally:
            db.close()

        print(venues_df["venue"].value_counts().head(10))

        self._venues_df = venues_df
        self._is_extracting = False

        return venues_df

    def get_venues_data(self) -> Optional[pd.DataFrame]:
        """Get loaded venues data."""
        return self._venues_df

    def get_extraction_progress(self) -> Dict[str, Any]:
        """Get current extraction progress."""
        return {
            "is_extracting": self._is_extracting,
            "progress": self._extraction_progress,
            "total": self._extraction_total
        }

    def get_venue_stats(self) -> Optional[Dict[str, Any]]:
        """Get venue statistics."""
        if self._venues_df is None:
            return None

        df = self._venues_df
        venue_counts = df["venue"].value_counts()
        
        # Get top venues (excluding Unknown)
        top_venues = venue_counts[venue_counts.index != "Unknown"].head(10)
        
        return {
            "total_papers": len(df),
            "unique_venues": len(venue_counts),
            "known_venues": len(df[df["venue"] != "Unknown"]),
            "unknown_venues": len(df[df["venue"] == "Unknown"]),
            "top_venues": [
                {"venue": str(v), "count": int(c)}
                for v, c in top_venues.items()
            ]
        }

    def get_venue_trend_data(self) -> Optional[Dict[str, Any]]:
        """Get venue publication trends over years."""
        if self._venues_df is None:
            return None

        df = self._venues_df.copy()
        
        # Filter out unknown venues and get top venues
        known_df = df[df["venue"] != "Unknown"]
        
        if len(known_df) == 0:
            return None

        # Get top 8 venues by total count
        top_venues = known_df["venue"].value_counts().head(8).index.tolist()
        
        # Filter to top venues only
        filtered_df = known_df[known_df["venue"].isin(top_venues)]
        
        # Group by year and venue
        pubs_per_year_venue = (
            filtered_df
            .groupby(["venue", "year"])
            .size()
            .reset_index(name="count")
        )

        # Prepare chart data
        years = sorted([int(y) for y in pubs_per_year_venue["year"].unique()])
        
        colors = [
            "#3498db", "#e74c3c", "#2ecc71", "#9b59b6",
            "#f39c12", "#1abc9c", "#34495e", "#e91e63"
        ]

        datasets = []
        for i, venue in enumerate(top_venues):
            venue_data = pubs_per_year_venue[pubs_per_year_venue["venue"] == venue]
            
            counts = []
            for year in years:
                year_data = venue_data[venue_data["year"] == year]
                if len(year_data) > 0:
                    counts.append(int(year_data["count"].values[0]))
                else:
                    counts.append(0)
            
            # Truncate long venue names
            display_name = venue[:30] + "..." if len(venue) > 30 else venue
            
            datasets.append({
                "label": display_name,
                "data": counts,
                "borderColor": colors[i % len(colors)],
                "backgroundColor": colors[i % len(colors)] + "33",
                "fill": False,
                "tension": 0.1,
                "borderWidth": 2
            })

        return {
            "chart_data": {
                "labels": [str(y) for y in years],
                "datasets": datasets
            },
            "venue_stats": self.get_venue_stats()
        }

    def get_venue_topic_analysis(
        self, 
        trends_df: pd.DataFrame, 
        cluster_labels: Dict[int, str]
    ) -> Optional[Dict[str, Any]]:
        """
        Analyze which venues focus on specific topics/clusters.
        
        Args:
            trends_df: DataFrame with 'id' and 'cluster' columns
            cluster_labels: Dict mapping cluster_id to topic name
            
        Returns:
            Dict with venue-topic analysis data for visualization
        """
        if self._venues_df is None:
            return None
        
        if trends_df is None or "cluster" not in trends_df.columns:
            return None

        # Merge venue data with cluster assignments
        # First check if we have an 'id' column to merge on, or use index
        venues_df = self._venues_df.copy()
        
        if "id" in venues_df.columns and "id" in trends_df.columns:
            merged = venues_df.merge(
                trends_df[["id", "cluster"]], 
                on="id", 
                how="inner"
            )
        else:
            # Fall back to index-based merge
            venues_df["_idx"] = venues_df.index
            trends_copy = trends_df.copy()
            trends_copy["_idx"] = trends_copy.index
            merged = venues_df.merge(
                trends_copy[["_idx", "cluster"]], 
                on="_idx", 
                how="inner"
            )
            merged.drop("_idx", axis=1, inplace=True)

        if len(merged) == 0:
            return None

        # Filter out unknown venues
        merged = merged[merged["venue"] != "Unknown"]
        
        # Get top venues by total count
        venue_counts = merged["venue"].value_counts()
        top_venues = venue_counts.head(10).index.tolist()
        
        # Calculate topic distribution for each top venue
        venue_topic_data = []
        
        for venue in top_venues:
            venue_papers = merged[merged["venue"] == venue]
            total_papers = len(venue_papers)
            
            # Get cluster distribution
            cluster_dist = venue_papers["cluster"].value_counts()
            
            topic_breakdown = []
            for cluster_id, count in cluster_dist.items():
                topic_name = cluster_labels.get(int(cluster_id), f"Cluster {cluster_id}")
                percentage = round(count / total_papers * 100, 1)
                topic_breakdown.append({
                    "cluster_id": int(cluster_id),
                    "topic": topic_name,
                    "count": int(count),
                    "percentage": float(percentage)
                })
            
            # Sort by percentage descending
            topic_breakdown.sort(key=lambda x: x["percentage"], reverse=True)
            
            # Identify primary focus (top topic)
            primary_topic = topic_breakdown[0] if topic_breakdown else None
            
            # Truncate long venue names for display
            display_name = venue[:35] + "..." if len(venue) > 35 else venue
            
            venue_topic_data.append({
                "venue": venue,
                "display_name": display_name,
                "total_papers": int(total_papers),
                "primary_topic": primary_topic,
                "topic_breakdown": topic_breakdown,
                "specialization_score": float(primary_topic["percentage"]) if primary_topic else 0
            })
        
        # Sort by specialization score (how focused they are)
        venue_topic_data.sort(key=lambda x: x["specialization_score"], reverse=True)
        
        # Build heatmap data for Chart.js
        heatmap_data = self._build_venue_topic_heatmap(
            merged, top_venues[:8], cluster_labels
        )
        
        # Generate insights
        insights = self._generate_venue_topic_insights(venue_topic_data, cluster_labels)
        
        return {
            "venue_topic_data": venue_topic_data,
            "heatmap": heatmap_data,
            "insights": insights,
            "total_analyzed": len(merged)
        }

    def _build_venue_topic_heatmap(
        self, 
        merged_df: pd.DataFrame, 
        venues: List[str], 
        cluster_labels: Dict[int, str]
    ) -> Dict[str, Any]:
        """Build heatmap data showing venue-topic relationships."""
        # Get unique clusters
        clusters = sorted(merged_df["cluster"].unique())
        
        # Build matrix: rows = venues, cols = clusters
        matrix_data = []
        
        for venue in venues:
            venue_papers = merged_df[merged_df["venue"] == venue]
            total = len(venue_papers)
            
            row = []
            for cluster_id in clusters:
                count = len(venue_papers[venue_papers["cluster"] == cluster_id])
                percentage = round(count / total * 100, 1) if total > 0 else 0
                row.append(float(percentage))
            matrix_data.append(row)
        
        # Truncate venue names for heatmap labels
        venue_labels = [
            v[:25] + "..." if len(v) > 25 else v 
            for v in venues
        ]
        
        # Get topic labels
        topic_labels = [
            cluster_labels.get(int(c), f"Cluster {c}")[:20] 
            for c in clusters
        ]
        
        return {
            "venues": venue_labels,
            "topics": topic_labels,
            "matrix": matrix_data,
            "cluster_ids": [int(c) for c in clusters]
        }

    def _generate_venue_topic_insights(
        self, 
        venue_topic_data: List[Dict], 
        cluster_labels: Dict[int, str]
    ) -> List[Dict[str, Any]]:
        """Generate insights about venue-topic relationships."""
        insights = []
        
        if not venue_topic_data:
            return insights
        
        # Insight 1: Most specialized venue
        most_specialized = venue_topic_data[0]
        if most_specialized["specialization_score"] > 40:
            insights.append({
                "type": "specialization",
                "icon": "🎯",
                "title": "Most Specialized Venue",
                "text": f"**{most_specialized['display_name']}** focuses heavily on "
                       f"**{most_specialized['primary_topic']['topic']}** "
                       f"({most_specialized['specialization_score']:.0f}% of papers)"
            })
        
        # Insight 2: Most diverse venue
        least_specialized = min(venue_topic_data, key=lambda x: x["specialization_score"])
        if len(least_specialized["topic_breakdown"]) >= 3:
            top_3_topics = ", ".join([
                t["topic"] for t in least_specialized["topic_breakdown"][:3]
            ])
            insights.append({
                "type": "diversity",
                "icon": "🌐",
                "title": "Most Diverse Venue",
                "text": f"**{least_specialized['display_name']}** publishes across multiple topics: {top_3_topics}"
            })
        
        # Insight 3: Topic coverage - which topics have most venue coverage
        topic_coverage = {}
        for venue_data in venue_topic_data:
            for topic in venue_data["topic_breakdown"]:
                topic_name = topic["topic"]
                if topic_name not in topic_coverage:
                    topic_coverage[topic_name] = 0
                if topic["percentage"] >= 10:  # At least 10% presence
                    topic_coverage[topic_name] += 1
        
        if topic_coverage:
            most_covered = max(topic_coverage.items(), key=lambda x: x[1])
            if most_covered[1] >= 3:
                insights.append({
                    "type": "coverage",
                    "icon": "📊",
                    "title": "Widely Covered Topic",
                    "text": f"**{most_covered[0]}** is covered by {most_covered[1]} different venues"
                })
        
        # Insight 4: Niche topics - topics dominated by single venue
        for venue_data in venue_topic_data[:5]:
            primary = venue_data.get("primary_topic")
            if primary and primary["percentage"] >= 50:
                # Check if other venues have low coverage of this topic
                topic_id = primary["cluster_id"]
                other_venue_coverage = []
                for other in venue_topic_data:
                    if other["venue"] != venue_data["venue"]:
                        for t in other["topic_breakdown"]:
                            if t["cluster_id"] == topic_id:
                                other_venue_coverage.append(t["percentage"])
                                break
                
                if other_venue_coverage and max(other_venue_coverage) < 20:
                    insights.append({
                        "type": "niche",
                        "icon": "💎",
                        "title": "Niche Venue",
                        "text": f"**{venue_data['display_name']}** is the primary venue for **{primary['topic']}** research"
                    })
                    break  # Only one niche insight
        
        return insights[:4]  # Return max 4 insights
