"""Every registered business API must reject anonymous and invalid-token requests."""
import secrets

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.auth import AuthSettings
from app.database import make_engine
from main import create_app


PUBLIC_APIS = {('POST', '/api/auth/login'), ('POST', '/api/auth/parent/register')}


@pytest.mark.parametrize('headers', [{}, {'Authorization': 'Bearer invalid.audit.token'}],
                         ids=['anonymous', 'invalid-token'])
def test_all_registered_business_apis_require_authentication(headers):
    engine = make_engine('sqlite:///:memory:')
    application = create_app(
        AuthSettings(secrets.token_hex(32)), engine, diagnosis_worker=False,
        practice_worker=False, warning_worker=False, ocr_worker=False,
        student_worker=False, parent_worker=False,
    )
    protected, public, failures = set(), set(), []
    try:
        with TestClient(application) as client:
            for route in application.routes:
                if not isinstance(route, APIRoute) or not route.path.startswith('/api/'):
                    continue
                # Includes include_in_schema=False compatibility routes. Build
                # real paths rather than accidentally probing literal braces.
                path = route.path_format.format(**{name: 1 for name in route.param_convertors})
                for method in route.methods:
                    identity = (method, route.path)
                    if identity in PUBLIC_APIS:
                        public.add(identity)
                        continue
                    protected.add(identity)
                    response = client.request(method, path, headers=headers, follow_redirects=False)
                    if response.status_code != 401:
                        failures.append((method, route.path, response.status_code))
                    elif response.headers.get('www-authenticate') != 'Bearer':
                        failures.append((method, route.path, 'missing Bearer challenge'))
            for path in ['/api/unknown', '/api/auth/new', '/api/auth/login/',
                         '/api/auth/parent/register/', '/api/auth/me/',
                         '/api//auth/me', '/api/auth/%6de']:
                response = client.get(path, headers=headers, follow_redirects=False)
                if response.status_code != 401:
                    failures.append(('GET', path, response.status_code))
        assert public == PUBLIC_APIS
        assert protected, 'No protected APIs were checked'
        assert not failures, failures
    finally:
        engine.dispose()
