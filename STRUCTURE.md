school-gtm-agent/
├── app/
│   ├── agents/
│   │   ├── discovery.py      # Lead Discovery Agent
│   │   ├── enrichment.py     # Lead Enrichment Agent
│   │   ├── qualification.py  # Lead Qualification Agent
│   │   └── orchestrator.py   # LangGraph graph + GTMState
│   ├── models/
│   │   └── db.py             # All SQLAlchemy ORM models
│   ├── api/
│   │   ├── main.py           # FastAPI app factory
│   │   └── routes/
│   │       ├── runs.py       # POST /runs, GET /runs/{id}
│   │       ├── leads.py      # GET /leads, GET /leads/{id}
│   │       └── approvals.py  # PATCH /approvals/{id}
│   ├── schemas/
│   │   └── gtm.py            # Pydantic request/response models
│   └── core/
│       ├── config.py         # Settings from .env
│       └── database.py       # Async SQLAlchemy engine + session
├── alembic/                  # Database migrations
├── tests/
├── docker-compose.yml
├── requirements.txt
└── .env.example
