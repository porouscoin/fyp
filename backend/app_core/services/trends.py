"""Trends analysis service for papers_trends data."""
from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.linear_model import LinearRegression

from app_core.services.venue_extractor import VenueExtractor


@dataclass
class TrendsData:
    """Container for trends analysis data."""
    df: Optional[pd.DataFrame]
    embeddings: Optional[np.ndarray]
    kmeans: Optional[KMeans]
    cluster_labels: Dict[int, str]
    trend_data: Optional[pd.DataFrame]
    topic_momentum_forecast: Optional[pd.DataFrame] = None
    topic_momentum_insights: List[Dict[str, Any]] = field(default_factory=list)


class TrendsService:
    """Service for trends analysis from papers_trends data."""

    TRENDS_WORDCLOUD_DIR = os.path.join("static", "wordclouds", "trends")
    TRENDS_TOPICS_FILE = os.path.join("static", "wordclouds", "trends", "trends_cluster_topics.json")

    def __init__(self, topic_model, visualisation, preprocessing):
        self.topic_model = topic_model
        self.visualisation = visualisation
        self.preprocessing = preprocessing
        self._trends_data: Optional[TrendsData] = None
        self._venue_extractor = VenueExtractor()

    def _ensure_trends_dir(self) -> None:
        """Ensure the trends wordcloud directory exists."""
        os.makedirs(self.TRENDS_WORDCLOUD_DIR, exist_ok=True)

    def _trends_wordcloud_path(self, cluster_id: int) -> str:
        """Get path for a trends wordcloud image."""
        return os.path.join(self.TRENDS_WORDCLOUD_DIR, f"trends_cluster_{cluster_id}_wordcloud.png")

    def _load_saved_trends_topics(self) -> Dict[str, str]:
        """Load saved trends cluster topics from JSON."""
        if os.path.exists(self.TRENDS_TOPICS_FILE):
            try:
                with open(self.TRENDS_TOPICS_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"⚠️ Error loading trends topics: {e}")
        return {}

    def _save_trends_topics(self, topics: Dict[str, str]) -> None:
        """Save trends cluster topics to JSON."""
        self._ensure_trends_dir()
        try:
            with open(self.TRENDS_TOPICS_FILE, "w", encoding="utf-8") as f:
                json.dump(topics, ensure_ascii=False, indent=2, fp=f)
            print(f"✅ Saved trends topics to {self.TRENDS_TOPICS_FILE}")
        except Exception as e:
            print(f"⚠️ Error saving trends topics: {e}")

    def _check_trends_cache_exists(self, num_clusters: int) -> bool:
        """Check if wordclouds and topics are already cached for trends."""
        # Check if topics file exists
        if not os.path.exists(self.TRENDS_TOPICS_FILE):
            return False
        
        # Check if all wordcloud images exist
        for cluster_id in range(num_clusters):
            if not os.path.exists(self._trends_wordcloud_path(cluster_id)):
                return False
        
        return True

    def _generate_trends_wordcloud(self, lda_model, cluster_id: int) -> Optional[str]:
        """Generate and save wordcloud for a trends cluster."""
        import base64
        import io
        import matplotlib
        matplotlib.use('Agg')  # Use non-interactive backend
        import matplotlib.pyplot as plt
        from wordcloud import WordCloud

        filepath = self._trends_wordcloud_path(cluster_id)
        self._ensure_trends_dir()

        # Check if already exists
        if os.path.exists(filepath):
            try:
                print(f"📂 Loading existing trends wordcloud for cluster {cluster_id}")
                with open(filepath, "rb") as f:
                    return base64.b64encode(f.read()).decode("utf-8")
            except Exception as e:
                print(f"⚠️ Error loading existing trends wordcloud: {e}")

        if lda_model is None:
            return None

        print(f"🎨 Generating new trends wordcloud for cluster {cluster_id}")

        combined_words = Counter()
        for topic_id in range(lda_model.num_topics):
            topic_words = dict(lda_model.show_topic(topic_id, topn=5))
            for word, weight in topic_words.items():
                combined_words[word] += weight

        if not combined_words:
            return None

        total_weight = sum(combined_words.values())
        combined_words = {w: v / total_weight for w, v in combined_words.items()}

        wordcloud = WordCloud(
            width=800, height=500, background_color="white",
            colormap="plasma", max_words=100
        )
        wordcloud = wordcloud.generate_from_frequencies(combined_words)

        plt.figure(figsize=(10, 6))
        plt.imshow(wordcloud, interpolation="bilinear")
        plt.title(f"Trends Cluster {cluster_id} Topics", fontsize=16, fontweight="bold")
        plt.axis("off")
        plt.tight_layout()

        plt.savefig(filepath, format="png", bbox_inches="tight", dpi=100)

        buffer = io.BytesIO()
        plt.savefig(buffer, format="png", bbox_inches="tight", dpi=100)
        plt.close()

        buffer.seek(0)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")

    def load_trends_data(self, filepath: str = "papers_trends.pkl") -> Optional[TrendsData]:
        """Load and process trends data, using cached wordclouds/topics if available."""
        if not os.path.exists(filepath):
            print(f"❌ Trends data file not found: {filepath}")
            return None

        try:
            print(f"📊 Loading trends data from {filepath}...")
            df = pd.read_pickle(filepath)
            print(f"✅ Loaded {len(df)} papers for trends analysis")

            # Extract year from published column
            if "published" in df.columns:
                df["year"] = pd.to_datetime(df["published"]).dt.year
                print(f"✅ Extracted year column from published dates")
            else:
                print("❌ No 'published' column found in trends data")
                return None

            # Check for embeddings
            if "embedding" not in df.columns:
                print("❌ No embeddings found in trends data")
                return None

            embeddings = np.vstack(df["embedding"].values)
            print(f"📊 Loaded embeddings shape: {embeddings.shape}")

            # Perform clustering
            num_clusters = min(8, len(embeddings) // 3)
            num_clusters = max(num_clusters, 2)

            kmeans = KMeans(n_clusters=num_clusters, random_state=42, n_init=10)
            df["cluster"] = kmeans.fit_predict(embeddings)
            print(f"✅ Created {num_clusters} clusters for trends")

            # Check if cache exists
            cache_exists = self._check_trends_cache_exists(num_clusters)
            
            if cache_exists:
                print("📂 Loading cached trends wordclouds and topics...")
                cluster_labels = self._load_saved_trends_topics()
                # Convert string keys to int for internal use
                cluster_labels = {int(k): v for k, v in cluster_labels.items()}
            else:
                print("🔧 Generating trends wordclouds and topics (first run)...")
                cluster_labels = self._generate_cluster_labels_and_wordclouds(df, num_clusters)

            # Build trend data (publications per year per cluster)
            trend_data = self._build_trend_data(df)

            # Build topic momentum forecast
            print("📈 Computing topic momentum forecast...")
            momentum_forecast, momentum_insights = self._build_topic_momentum(trend_data, cluster_labels)

            self._trends_data = TrendsData(
                df=df,
                embeddings=embeddings,
                kmeans=kmeans,
                cluster_labels=cluster_labels,
                trend_data=trend_data,
                topic_momentum_forecast=momentum_forecast,
                topic_momentum_insights=momentum_insights
            )

            print("✅ Trends data loaded successfully")
            return self._trends_data

        except Exception as e:
            print(f"❌ Error loading trends data: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _generate_cluster_labels_and_wordclouds(self, df: pd.DataFrame, num_clusters: int) -> Dict[int, str]:
        """Generate cluster labels using LDA and create wordclouds."""
        cluster_labels = {}
        topics_to_save = {}

        for cluster_id in range(num_clusters):
            cluster_papers = df[df["cluster"] == cluster_id]
            
            if len(cluster_papers) == 0:
                cluster_labels[cluster_id] = f"Cluster {cluster_id}"
                topics_to_save[str(cluster_id)] = f"Cluster {cluster_id}"
                continue

            # Run LDA for this cluster
            lda_model, dictionary = self.topic_model.apply_topic_modeling_to_cluster(
                cluster_papers, num_topics=5
            )

            if lda_model is None:
                cluster_labels[cluster_id] = f"Cluster {cluster_id}"
                topics_to_save[str(cluster_id)] = f"Cluster {cluster_id}"
                continue

            # Generate wordcloud
            self._generate_trends_wordcloud(lda_model, cluster_id)

            # Collect words across topics for label
            topic_words = []
            for topic_idx in range(lda_model.num_topics):
                words_for_topic = lda_model.show_topic(topic_idx, topn=5)
                topic_words.extend([w for w, _ in words_for_topic])

            if topic_words:
                word_counts = Counter(topic_words)
                top_words = [w for w, _ in word_counts.most_common(2)]
                label = f"{', '.join(w.title() for w in top_words)}"
            else:
                label = f"Cluster {cluster_id}"

            cluster_labels[cluster_id] = label
            topics_to_save[str(cluster_id)] = label

        # Save topics
        self._save_trends_topics(topics_to_save)

        return cluster_labels

    def _build_trend_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """Build publications per year per cluster data."""
        df_trend = df.dropna(subset=["year", "cluster"]).copy()
        df_trend["year"] = df_trend["year"].astype(int)

        pubs_per_year_cluster = (
            df_trend
            .groupby(["cluster", "year"])
            .size()
            .reset_index(name="count")
        )

        return pubs_per_year_cluster

    def _build_topic_momentum(
        self, 
        pubs_per_year_cluster: pd.DataFrame, 
        cluster_labels: Dict[int, str]
    ) -> Tuple[Optional[pd.DataFrame], List[Dict[str, Any]]]:
        """
        Build 5-year topic momentum forecast using LinearRegression.
        
        Returns:
            Tuple of (forecast DataFrame, list of momentum insights)
        """
        if pubs_per_year_cluster is None or len(pubs_per_year_cluster) == 0:
            print("⚠️ No trend data available for momentum calculation")
            return None, []

        clusters = pubs_per_year_cluster["cluster"].unique()
        forecast_horizon = 5
        
        # Get max year from historical data
        max_historical_year = int(pubs_per_year_cluster["year"].max())
        future_years = list(range(max_historical_year + 1, max_historical_year + 1 + forecast_horizon))
        
        forecast_rows = []
        insights = []
        
        for cluster_id in clusters:
            cluster_data = pubs_per_year_cluster[pubs_per_year_cluster["cluster"] == cluster_id]
            
            # Need at least 2 data points for linear regression
            if len(cluster_data) < 2:
                print(f"⚠️ Cluster {cluster_id}: Not enough data points for regression")
                continue
            
            X = cluster_data["year"].values.reshape(-1, 1)
            y = cluster_data["count"].values
            
            model = LinearRegression()
            model.fit(X, y)
            
            # Predict future years
            X_future = np.array(future_years).reshape(-1, 1)
            y_pred = model.predict(X_future)
            
            # Ensure predictions are non-negative
            y_pred = np.maximum(y_pred, 0).astype(int)
            
            for year, pred_count in zip(future_years, y_pred):
                forecast_rows.append({
                    "cluster": int(cluster_id),
                    "year": int(year),
                    "predicted_count": int(pred_count),
                    "type": "forecast"
                })
            
            # Calculate momentum metrics
            slope = float(model.coef_[0])
            intercept = float(model.intercept_)
            r_squared = float(model.score(X, y))
            
            # Recent trend (last 3 years average vs first 3 years average if available)
            recent_years = float(cluster_data.nlargest(3, "year")["count"].mean())
            early_years = float(cluster_data.nsmallest(3, "year")["count"].mean())
            growth_pct = ((recent_years - early_years) / early_years * 100) if early_years > 0 else 0.0
            
            # Total historical and predicted
            total_historical = int(cluster_data["count"].sum())
            total_predicted = int(y_pred.sum())
            
            # Determine trend direction
            if slope > 0.5:
                trend_direction = "rising"
                trend_icon = "📈"
            elif slope < -0.5:
                trend_direction = "declining"
                trend_icon = "📉"
            else:
                trend_direction = "stable"
                trend_icon = "➡️"
            
            label = cluster_labels.get(cluster_id, f"Cluster {cluster_id}")
            
            insights.append({
                "cluster_id": int(cluster_id),
                "label": label,
                "slope": round(slope, 2),
                "r_squared": round(r_squared, 3),
                "trend_direction": trend_direction,
                "trend_icon": trend_icon,
                "growth_percentage": round(growth_pct, 1),
                "total_historical": int(total_historical),
                "total_predicted_5yr": total_predicted,
                "forecast_years": future_years,
                "forecast_values": [int(v) for v in y_pred]
            })
        
        if not forecast_rows:
            return None, []
        
        # Sort insights by slope (descending) to show fastest growing first
        insights.sort(key=lambda x: x["slope"], reverse=True)
        
        forecast_df = pd.DataFrame(forecast_rows)
        print(f"✅ Topic momentum computed for {len(insights)} clusters, forecasting {forecast_horizon} years")
        
        return forecast_df, insights

    def get_trends_data(self) -> Optional[TrendsData]:
        """Get loaded trends data."""
        return self._trends_data

    def get_trend_chart_data(self) -> Optional[Dict[str, Any]]:
        """Get data formatted for frontend chart rendering."""
        if self._trends_data is None:
            return None

        trend_data = self._trends_data.trend_data
        cluster_labels = self._trends_data.cluster_labels

        if trend_data is None:
            return None

        # Format data for Chart.js
        years = sorted(trend_data["year"].unique().tolist())
        datasets = []

        # Color palette for clusters
        colors = [
            "#3498db", "#e74c3c", "#2ecc71", "#9b59b6",
            "#f39c12", "#1abc9c", "#34495e", "#e91e63"
        ]

        for cluster_id in sorted(trend_data["cluster"].unique()):
            cluster_data = trend_data[trend_data["cluster"] == cluster_id]
            
            # Create data points for each year (0 if no data)
            counts = []
            for year in years:
                year_data = cluster_data[cluster_data["year"] == year]
                if len(year_data) > 0:
                    counts.append(int(year_data["count"].values[0]))
                else:
                    counts.append(0)

            label = cluster_labels.get(cluster_id, f"Cluster {cluster_id}")
            color = colors[cluster_id % len(colors)]

            datasets.append({
                "label": label,
                "data": counts,
                "borderColor": color,
                "backgroundColor": color + "33",  # Add transparency
                "fill": False,
                "tension": 0.1
            })

        return {
            "labels": [str(y) for y in years],
            "datasets": datasets
        }

    def get_trends_wordclouds(self) -> Dict[str, str]:
        """Get all trends wordclouds as base64 strings."""
        import base64

        wordclouds = {}
        
        if self._trends_data is None:
            return wordclouds

        num_clusters = self._trends_data.kmeans.n_clusters

        for cluster_id in range(num_clusters):
            filepath = self._trends_wordcloud_path(cluster_id)
            if os.path.exists(filepath):
                try:
                    with open(filepath, "rb") as f:
                        wordclouds[str(cluster_id)] = base64.b64encode(f.read()).decode("utf-8")
                except Exception as e:
                    print(f"⚠️ Error loading trends wordcloud {cluster_id}: {e}")

        return wordclouds

    def get_trends_summary(self) -> Optional[Dict[str, Any]]:
        """Get summary statistics for trends."""
        if self._trends_data is None:
            return None

        df = self._trends_data.df
        cluster_labels = self._trends_data.cluster_labels

        cluster_stats = []
        for cluster_id in sorted(df["cluster"].unique()):
            cluster_papers = df[df["cluster"] == cluster_id]
            years = cluster_papers["year"].dropna()
            
            cluster_stats.append({
                "cluster_id": int(cluster_id),
                "label": cluster_labels.get(cluster_id, f"Cluster {cluster_id}"),
                "paper_count": len(cluster_papers),
                "year_range": f"{int(years.min())}-{int(years.max())}" if len(years) > 0 else "N/A"
            })

        return {
            "total_papers": len(df),
            "num_clusters": self._trends_data.kmeans.n_clusters,
            "year_range": f"{int(df['year'].min())}-{int(df['year'].max())}",
            "cluster_stats": cluster_stats
        }

    def get_topic_momentum_data(self) -> Optional[Dict[str, Any]]:
        """Get topic momentum data formatted for frontend chart rendering."""
        if self._trends_data is None:
            return None

        insights = self._trends_data.topic_momentum_insights
        trend_data = self._trends_data.trend_data
        forecast_df = self._trends_data.topic_momentum_forecast
        cluster_labels = self._trends_data.cluster_labels

        if not insights or trend_data is None:
            return None

        # Build combined chart data (historical + forecast)
        # Get all years (historical + forecast) - convert to native Python int
        historical_years = sorted([int(y) for y in trend_data["year"].unique().tolist()])
        
        if forecast_df is not None and len(forecast_df) > 0:
            forecast_years = sorted([int(y) for y in forecast_df["year"].unique().tolist()])
            all_years = historical_years + forecast_years
        else:
            all_years = historical_years
            forecast_years = []

        # Color palette for clusters
        colors = [
            "#3498db", "#e74c3c", "#2ecc71", "#9b59b6",
            "#f39c12", "#1abc9c", "#34495e", "#e91e63"
        ]

        datasets = []
        
        for cluster_id in sorted(trend_data["cluster"].unique()):
            cluster_historical = trend_data[trend_data["cluster"] == cluster_id]
            label = cluster_labels.get(int(cluster_id), f"Cluster {cluster_id}")
            color = colors[int(cluster_id) % len(colors)]
            
            # Historical data (solid line)
            historical_counts = []
            for year in historical_years:
                year_data = cluster_historical[cluster_historical["year"] == year]
                if len(year_data) > 0:
                    historical_counts.append(int(year_data["count"].values[0]))
                else:
                    historical_counts.append(0)
            
            # Forecast data (dashed line extension)
            forecast_counts = [None] * len(historical_years)  # Null for historical period
            
            if forecast_df is not None and len(forecast_df) > 0:
                cluster_forecast = forecast_df[forecast_df["cluster"] == int(cluster_id)]
                # Connect forecast to last historical point
                if historical_counts:
                    forecast_counts[-1] = historical_counts[-1]  # Bridge point
                
                for year in forecast_years:
                    year_data = cluster_forecast[cluster_forecast["year"] == year]
                    if len(year_data) > 0:
                        forecast_counts.append(int(year_data["predicted_count"].values[0]))
                    else:
                        forecast_counts.append(0)
            
            # Add historical dataset
            datasets.append({
                "label": label,
                "data": historical_counts + [None] * len(forecast_years),
                "borderColor": color,
                "backgroundColor": color + "33",
                "fill": False,
                "tension": 0.1,
                "borderWidth": 2
            })
            
            # Add forecast dataset (dashed)
            if forecast_years:
                datasets.append({
                    "label": f"{label} (Forecast)",
                    "data": forecast_counts,
                    "borderColor": color,
                    "backgroundColor": color + "22",
                    "fill": False,
                    "tension": 0.1,
                    "borderWidth": 2,
                    "borderDash": [5, 5]
                })

        return {
            "chart_data": {
                "labels": [str(y) for y in all_years],
                "datasets": datasets
            },
            "insights": insights,
            "forecast_years": [int(y) for y in forecast_years],
            "historical_years": [int(y) for y in historical_years]
        }

    # ==========================================
    # Venue-related methods
    # ==========================================

    def venues_available(self) -> bool:
        """Check if venue data is available (cached or loaded)."""
        return self._venue_extractor.venues_exist() or self._venue_extractor.get_venues_data() is not None

    def load_venues(self) -> bool:
        """Load venues from cache if available."""
        if self._venue_extractor.get_venues_data() is not None:
            return True
        
        if self._venue_extractor.venues_exist():
            result = self._venue_extractor.load_venues()
            return result is not None
        
        return False

    def extract_venues(self, progress_callback=None) -> bool:
        """Extract venues from papers_trends data."""
        if self._trends_data is None or self._trends_data.df is None:
            print("❌ No trends data available for venue extraction")
            return False

        result = self._venue_extractor.extract_venues(
            self._trends_data.df,
            progress_callback=progress_callback
        )
        return result is not None

    def get_venue_extraction_progress(self) -> Dict[str, Any]:
        """Get venue extraction progress."""
        return self._venue_extractor.get_extraction_progress()

    def get_venue_trend_data(self) -> Optional[Dict[str, Any]]:
        """Get venue trend data for charts."""
        # First ensure venues are loaded
        if self._venue_extractor.get_venues_data() is None:
            if not self.load_venues():
                return None
        
        return self._venue_extractor.get_venue_trend_data()

    def get_venue_stats(self) -> Optional[Dict[str, Any]]:
        """Get venue statistics."""
        if self._venue_extractor.get_venues_data() is None:
            if not self.load_venues():
                return None
        
        return self._venue_extractor.get_venue_stats()

    def get_venue_topic_analysis(self) -> Optional[Dict[str, Any]]:
        """Get venue-topic analysis data."""
        # Ensure venues are loaded
        if self._venue_extractor.get_venues_data() is None:
            if not self.load_venues():
                return None
        
        # Ensure trends data is loaded
        if self._trends_data is None or self._trends_data.df is None:
            return None
        
        return self._venue_extractor.get_venue_topic_analysis(
            self._trends_data.df,
            self._trends_data.cluster_labels
        )
