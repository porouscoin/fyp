# resembl – Research Paper Similarity Analysis

Full-stack application with a **Next.js** frontend and a **FastAPI (Python)** backend.

## Project Structure

```
resembl-app/
├── backend/          # Python FastAPI server
│   ├── main.py       # Entry point
│   ├── app_core/     # Core logic (routes, services, utils)
│   ├── papers_enhanced.pkl   # Pre-computed paper data
│   ├── papers_trends.pkl     # Trends data
│   ├── prepare_data.py       # Data preparation script (run separately)
│   └── requirements.txt
├── frontend/         # Next.js React app
│   ├── src/
│   │   ├── app/      # Next.js app router
│   │   ├── components/
│   │   └── lib/      # API helpers & types
│   ├── package.json
│   └── next.config.js
└── README.md
```

## Prerequisites

- **Python 3.10+** with pip
- **Node.js 18+** with npm
- Pre-computed pickle files (`papers_enhanced.pkl`) — run `prepare_data.py` once beforehand

## Quick Start

### 1. Backend

```bash
cd backend
pip install -r requirements.txt
python -m spacy download en_core_web_sm

# Start the API server
python main.py
# or: uvicorn main:app --host 0.0.0.0 --port 8000
```

The API will be available at **http://localhost:8000**.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

The app will be available at **http://localhost:3000**.  
All `/api/*` requests are automatically proxied to the backend at port 8000.

## Features

- **Keyword Search** — search arXiv papers by keywords
- **ArXiv Analysis** — analyze a paper by URL/ID, find similar papers in the dataset
- **PDF Upload** — upload a PDF and find similar papers
- **Cluster Visualization** — word clouds, cluster assignments, D3.js network graph
- **Section Summarization** — AI-powered section summaries (requires Groq API key in `.env`)
- **Research Trends** — publication trends, topic momentum forecasting, venue analysis

## Environment Variables

Create a `.env` file in the `backend/` directory:

```env
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=llama-3.1-8b-instant
```
