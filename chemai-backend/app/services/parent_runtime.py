"""Small shared provider budget and errors safe to return to a family."""
import os
import json
import httpx
from pydantic import ValidationError


def capacity():
    raw = os.getenv('PARENT_MODEL_CONCURRENCY', '2')
    if raw not in ('1', '2'):
        raise ValueError('PARENT_MODEL_CONCURRENCY 必须为 1 或 2')
    return int(raw)


def provider_error(exc):
    if isinstance(exc, httpx.TimeoutException):
        return 'model_timeout', 'AI连接超时，结果未确认，请显式重试', 'interrupted'
    if isinstance(exc, (json.JSONDecodeError, ValidationError)) or str(exc) in ('invalid_interpretation', 'empty_response'):
        return 'response_invalid', 'AI返回的内容不符合要求，请显式重试', 'failed'
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in (401, 403):
            return 'provider_authentication', 'AI服务认证不可用，请联系学校检查配置', 'failed'
        if status == 429:
            return 'provider_rate_limit', 'AI服务繁忙，请稍后显式重试', 'failed'
    if isinstance(exc, ValueError) and str(exc).startswith('AI服务尚未配置'):
        return 'model_unconfigured', 'AI服务尚未配置，正式学习统计仍可查看', 'failed'
    return 'provider_unavailable', 'AI暂不可用，请检查配置或显式重试', 'failed'
