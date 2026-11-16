from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth import AuthSettings, router as auth_router
from app.database import make_engine, make_session_factory
from app.middleware.auth import AuthMiddleware

def create_app(settings=None, engine=None, diagnosis_worker=True, practice_worker=True, warning_worker=None, ocr_worker=None, student_worker=None, parent_worker=None, teacher_chat_worker=None):
    if settings is None and engine is None:
        import os
        from dotenv import dotenv_values
        for name, value in dotenv_values(Path(__file__).resolve().parent / '.env').items():
            if value is not None and not os.getenv(name):
                os.environ[name] = value
    @asynccontextmanager
    async def lifespan(application):
        application.state.auth_settings = settings or AuthSettings.from_env()
        application.state.engine = engine if engine is not None else make_engine()
        application.state.session_factory = make_session_factory(application.state.engine)
        from app.agent.tools.teacher import validate_registry
        validate_registry()
        from app.services.diagnosis import DiagnosisWorker, load_rules
        load_rules()
        application.state.diagnosis_worker = DiagnosisWorker(application.state.session_factory) if diagnosis_worker else None
        if application.state.diagnosis_worker:
            application.state.diagnosis_worker.start()
        from app.services.adaptive_practice import PracticeWorker
        application.state.practice_worker = PracticeWorker(application.state.session_factory) if practice_worker else None
        if application.state.practice_worker:
            application.state.practice_worker.start()
        from app.agent.tools.practice_tools import PreviewWorker
        application.state.agent_preview_worker = PreviewWorker(application.state.session_factory) if practice_worker else None
        if application.state.agent_preview_worker:
            application.state.agent_preview_worker.start()
        from app.services.early_warning import WarningWorker
        enabled = (diagnosis_worker or practice_worker) if warning_worker is None else warning_worker
        application.state.warning_worker = WarningWorker(application.state.session_factory) if enabled else None
        if application.state.warning_worker:
            application.state.warning_worker.start()
        from app.services.ocr_pipeline import OCRWorker
        ocr_enabled = (diagnosis_worker or practice_worker) if ocr_worker is None else ocr_worker
        application.state.ocr_worker = OCRWorker(application.state.session_factory) if ocr_enabled else None
        if application.state.ocr_worker:
            application.state.ocr_worker.start()
        from app.services.student_tasks import StudentWorker
        student_enabled = (diagnosis_worker or practice_worker) if student_worker is None else student_worker
        application.state.student_worker = StudentWorker(application.state.session_factory) if student_enabled else None
        if application.state.student_worker:
            application.state.student_worker.start()
        from app.services.parent_worker import ParentWorker
        import os
        parent_enabled = (engine is None and os.getenv('PARENT_WORKER_ENABLED', '1') != '0') if parent_worker is None else parent_worker
        application.state.parent_worker = ParentWorker(application.state.session_factory) if parent_enabled else None
        if application.state.parent_worker:
            application.state.parent_worker.start()
        from app.services.teacher_chat import Worker as TeacherChatWorker
        chat_enabled = (engine is None) if teacher_chat_worker is None else teacher_chat_worker
        application.state.teacher_chat_worker = TeacherChatWorker(application.state.session_factory) if chat_enabled else None
        if application.state.teacher_chat_worker: application.state.teacher_chat_worker.start()
        try:
            yield
        finally:
            if application.state.teacher_chat_worker: application.state.teacher_chat_worker.stop()
            if application.state.agent_preview_worker:
                application.state.agent_preview_worker.stop()
            if application.state.parent_worker:
                application.state.parent_worker.stop()
            if application.state.student_worker:
                application.state.student_worker.stop()
            if application.state.ocr_worker:
                application.state.ocr_worker.stop()
            if application.state.warning_worker:
                application.state.warning_worker.stop()
            if application.state.practice_worker:
                application.state.practice_worker.stop()
            if application.state.diagnosis_worker:
                application.state.diagnosis_worker.stop()
            if engine is None:
                application.state.engine.dispose()

    application = FastAPI(title="ChemAI API", lifespan=lifespan)
    application.add_middleware(AuthMiddleware)
    application.include_router(auth_router)
    from app.question_assets_api import router as question_assets_router
    application.include_router(question_assets_router)
    from app.teacher_chat_api import router as teacher_chat_router
    application.include_router(teacher_chat_router)
    from app.parent_registration import router as parent_registration_router
    application.include_router(parent_registration_router)
    from app.parent_api import router as parent_router, inbox_router
    application.include_router(parent_router)
    application.include_router(inbox_router, prefix="/api")
    from app.api import router as api_router
    application.include_router(api_router)
    from app.workbench import router as workbench_router
    application.include_router(workbench_router)
    from app.diagnosis_api import router as diagnosis_router
    application.include_router(diagnosis_router)
    from app.practice_api import router as practice_router
    application.include_router(practice_router)
    from app.review_api import router as review_router
    application.include_router(review_router)
    from app.dashboard_api import router as dashboard_router, warning_router
    application.include_router(dashboard_router)
    application.include_router(warning_router)
    from app.ocr_api import router as ocr_router
    application.include_router(ocr_router)
    from app.student_api import router as student_router, family_router
    from app.student_learning_api import router as student_learning_router
    application.include_router(student_router)
    application.include_router(family_router)
    application.include_router(student_learning_router)
    from app.agent.api import router as agent_router
    application.include_router(agent_router)
    from app.banks import router as banks_router
    application.include_router(banks_router, prefix="/api/banks")
    application.include_router(banks_router, prefix="/api/exam-banks", include_in_schema=False)
    frontend = Path(__file__).resolve().parent.parent / "chemai-frontend" / "dist"
    @application.get("/exam-banks", include_in_schema=False)
    @application.get("/student", include_in_schema=False)
    @application.get("/student/{student_path:path}", include_in_schema=False)
    @application.get("/parent", include_in_schema=False)
    @application.get("/parent/{parent_path:path}", include_in_schema=False)
    @application.get("/notifications", include_in_schema=False)
    @application.get("/family/connect", include_in_schema=False)
    @application.get("/ocr-grading", include_in_schema=False)
    @application.get("/ocr", include_in_schema=False)
    @application.get("/ocr/grading", include_in_schema=False)
    @application.get("/dashboard", include_in_schema=False)
    @application.get("/warnings", include_in_schema=False)
    @application.get("/practice", include_in_schema=False)
    @application.get("/practice/manage", include_in_schema=False)
    @application.get("/review", include_in_schema=False)
    @application.get("/wrong", include_in_schema=False)
    @application.get("/wrong/training/{session_id:int}", include_in_schema=False)
    @application.get("/diagnosis", include_in_schema=False)
    @application.get("/teacher/chat", include_in_schema=False)
    @application.get("/workbench", include_in_schema=False)
    def workbench_page():
        if not (frontend / "index.html").is_file():
            return JSONResponse({"detail": "请先在 chemai-frontend 执行 npm install 和 npm run build"}, status_code=503)
        return FileResponse(frontend / "index.html")
    if (frontend / "assets").is_dir():
        application.mount("/assets", StaticFiles(directory=frontend / "assets"), name="frontend-assets")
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
