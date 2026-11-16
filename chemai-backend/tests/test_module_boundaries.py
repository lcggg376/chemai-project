"""Keep shared question/history behavior usable without registering HTTP routes."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest


BACKEND = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('module', [
    'app.question_contracts', 'app.services.question_authoring',
    'app.services.student_visibility', 'app.services.event_stream',
])
def test_shared_modules_import_without_loading_application_routes(module):
    # A fresh interpreter detects dependency cycles hidden by pytest's imports.
    result = subprocess.run([
        sys.executable, '-c',
        'import importlib,sys; importlib.import_module(sys.argv[1]); '
        'assert not ({"app.workbench", "app.student_learning_api"} & sys.modules.keys())',
        module,
    ], cwd=BACKEND, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_application_consumers_do_not_import_shared_behavior_from_http_routers():
    violations = []
    for path in (BACKEND / 'app').rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split('.')[-1] in {
                    'workbench', 'student_learning_api'}:
                violations.append(f'{path.relative_to(BACKEND)}:{node.lineno}')
    assert not violations, violations
