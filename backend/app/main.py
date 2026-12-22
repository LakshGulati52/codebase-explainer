from fastapi import FastAPI

from app.routes import answers, health, repositories

app = FastAPI(title="Codebase Explainer")
app.include_router(health.router)
app.include_router(repositories.router)
app.include_router(answers.router)
