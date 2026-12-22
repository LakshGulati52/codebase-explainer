from fastapi import FastAPI

from app.routes import health, repositories

app = FastAPI(title="Codebase Explainer")
app.include_router(health.router)
app.include_router(repositories.router)
