"""Shared SSE resume cursor validation, independent of individual API routers."""
from fastapi import HTTPException


def event_cursor(request, after):
    raw = request.headers.get('last-event-id')
    if after < 0 or after > 2**31-1:
        raise HTTPException(422, '事件序号无效')
    if raw is not None:
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 10 or int(raw) > 2**31-1:
            raise HTTPException(422, '事件序号无效')
        after = max(after, int(raw))
    return after


