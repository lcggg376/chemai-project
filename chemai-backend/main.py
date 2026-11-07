from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.auth import AuthSettings, router as auth_router
from app.database import make_engine, make_session_factory
from app.middleware.auth import AuthMiddleware

def create_app(settings=None, engine=None):
    @asynccontextmanager
    async def lifespan(application):
        application.state.auth_settings = settings or AuthSettings.from_env()
        application.state.engine = engine if engine is not None else make_engine()
        application.state.session_factory = make_session_factory(application.state.engine)
        try:
            yield
        finally:
            if engine is None:
                application.state.engine.dispose()

    application = FastAPI(title="ChemAI API", lifespan=lifespan)
    application.add_middleware(AuthMiddleware)
    application.include_router(auth_router)
    from app.api import router as api_router
    application.include_router(api_router)
    application.add_api_route("/", root, methods=["GET"])

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # FastAPI/Pydantic errors may include submitted passwords as `input`.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": list(error["loc"]), "type": error["type"], "msg": "请求参数无效"}
            for error in exc.errors()
        ]})
    return application


def root():
    return {"message": "ChemAI API is running"}


app = create_app()
