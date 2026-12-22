from fastapi import FastAPI

from app.routes import health

app = FastAPI(title="Codebase Explainer")
app.include_router(health.router)
