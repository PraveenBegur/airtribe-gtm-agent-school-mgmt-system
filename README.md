# School GTM Agent — Quick Start

## 1. Prerequisites
- Python 3.12+
- Docker (for PostgreSQL)

## 2. Start the database
```bash
docker compose up -d
```

## 3. Set up Python environment
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 4. Configure environment
```bash
cp .env.example .env
# Edit .env — add your OPENAI_API_KEY
```

## 5. Run database migrations
```bash
alembic upgrade head
```

## 6. Start the API
```bash
uvicorn run:app --reload
```

## 7. Trigger your first discovery run
```bash
curl -X POST http://localhost:8000/runs \
  -H "Content-Type: application/json" \
  -d '{
    "city": "Bengaluru",
    "state": "Karnataka",
    "board": "CBSE",
    "school_type": "PRIVATE",
    "target_count": 50
  }'
```

## 8. View qualified leads
```bash
curl "http://localhost:8000/leads?priority=HIGH"
```

## 9. Run tests
```bash
pytest tests/
```

## Deploy on Railway

1. Add a PostgreSQL service to the same Railway environment as the application.
2. In the application's **Variables** tab, set `DATABASE_URL` to the PostgreSQL service reference, for example `${{Postgres.DATABASE_URL}}`. Use your database service's actual name.
3. Set `OPENAI_API_KEY` in the application service to a valid key for the discovery, enrichment, and qualification workflow.
4. Deploy from `main`. Startup applies the database migrations before starting Uvicorn on Railway's `PORT`. Railway checks `/health`.

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | /runs | Trigger discovery → enrichment → qualification |
| GET | /leads | List leads (filter by priority, status, city) |
| GET | /leads/{id} | Full lead detail with score and contacts |
| PATCH | /approvals/{id} | Approve or reject an outreach message |
| GET | /stats | Dashboard counts |

## Project structure
See `STRUCTURE.md` for the full file layout.

## Next steps (from the plan)
- **Step 7** — Product Knowledge Agent with pgvector RAG
- **Step 8** — Outreach Agent (email drafting + suppression check)
- **Step 9** — Gmail / WhatsApp integration
- **Step 10** — Follow-up and demo scheduling
- **Step 12** — React dashboard
