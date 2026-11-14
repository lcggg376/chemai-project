"""Fail-closed ASGI authentication; route dependencies enforce permissions."""

from fastapi import HTTPException
import re
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from ..auth import authenticate_token, unauthorized

# Exact method/path pairs only. Do not exempt the entire /api/auth prefix.
PUBLIC_ENDPOINTS = frozenset({
    ("GET", "/"), ("HEAD", "/"), ("POST", "/api/auth/login"), ("POST", "/api/auth/parent/register"),
    ("GET", "/docs"), ("GET", "/docs/oauth2-redirect"),
    ("GET", "/openapi.json"), ("GET", "/redoc"),
    ("GET", "/workbench"),
    ("GET", "/teacher/chat"),
    ("GET", "/exam-banks"),
    ("GET", "/diagnosis"),
    ("GET", "/dashboard"), ("GET", "/warnings"),
    ("GET", "/ocr-grading"), ("GET", "/ocr"), ("GET", "/ocr/grading"),
    ("GET", "/practice"),
    ("GET", "/practice/manage"),
    ("GET", "/wrong"), ("GET", "/review"),
    ("GET", "/parent"), ("GET", "/parent/"), ("GET", "/notifications"), ("GET", "/student"), ("GET", "/student/"), ("GET", "/family/connect"),
})


class AuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if (scope["type"] != "http" or (scope["method"], scope["path"]) in PUBLIC_ENDPOINTS
                or (scope['method']=='GET' and re.fullmatch(r'/student/(login|home|exams(?:/[1-9][0-9]*)?|messages|practice(?:/sessions/[1-9][0-9]*)?|wrong(?:/training/[1-9][0-9]*)?|review|report|settings|chat|me)',scope['path']))
                or (scope['method']=='GET' and re.fullmatch(r'/parent/(login|register|overview|report|messages|bindings)',scope['path']))
                or (scope['method']=='GET' and re.fullmatch(r'/wrong/training/[1-9][0-9]*',scope['path']))
                or (scope["method"] in {"GET", "HEAD"} and scope["path"].startswith("/assets/"))):
            await self.app(scope, receive, send)
            return
        try:
            headers = [value for key, value in scope["headers"] if key.lower() == b"authorization"]
            parts = headers[0].decode("latin-1").split() if len(headers) == 1 else []
            if len(parts) != 2 or parts[0].lower() != "bearer" or len(parts[1]) > 8192:
                raise unauthorized()
            state = scope["app"].state
            principal = await run_in_threadpool(authenticate_token, parts[1], state.auth_settings, state.session_factory)
            scope.setdefault("state", {})["principal"] = principal
        except HTTPException as exc:
            response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
            await response(scope, receive, send)
            return
        if scope['method'] == 'POST' and scope['path'] in ('/api/ocr/batches', '/api/student/attachments'):
            # Bound multipart transport before Starlette spools all uploaded files.
            maximum = (6 if scope['path'] == '/api/student/attachments' else 102) * 1024 * 1024
            lengths = [value for key, value in scope['headers'] if key.lower() == b'content-length']
            try:
                if len(lengths) > 1 or lengths and int(lengths[0]) > maximum:
                    await JSONResponse({'detail': '上传请求体超限，请减少材料大小'}, status_code=413)(scope, receive, send)
                    return
            except ValueError:
                await JSONResponse({'detail': '无效请求长度'}, status_code=400)(scope, receive, send)
                return
            count = 0
            async def bounded_receive():
                nonlocal count
                message = await receive()
                count += len(message.get('body', b''))
                if count > maximum:
                    raise HTTPException(413, '上传请求体超限，请减少材料大小')
                return message
            await self.app(scope, bounded_receive, send)
            return
        await self.app(scope, receive, send)
