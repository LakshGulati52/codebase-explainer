from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.gate import Gate
from app.routes import answers, auth, chats, health, repositories

app = FastAPI(title="Codebase Explainer")
app.add_middleware(Gate)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(repositories.router)
app.include_router(answers.router)
app.include_router(chats.router)


@app.exception_handler(RequestValidationError)
def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's own version repeats the rejected input, which could be a password."""
    problems = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    return JSONResponse({"detail": problems}, 422)
