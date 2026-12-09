from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import ai_analyses, assignments, audit, auth, chat, chat_conversations, criteria, engagements, findings, reports, users
from app.config import settings

app = FastAPI(title="OSAA – OnSite Assessment Assistant")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Refreshed-Token"],
)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(engagements.router)
app.include_router(assignments.router)
app.include_router(ai_analyses.router)
app.include_router(chat.router)
app.include_router(chat_conversations.router)
app.include_router(findings.router)
app.include_router(reports.router)
app.include_router(audit.router)
app.include_router(criteria.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
