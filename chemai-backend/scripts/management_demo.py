"""Fixture-only management acceptance, reusing the marked synthetic student launcher."""
import json
import os
from pathlib import Path
import runpy
import sys

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))
if '--real-providers' in sys.argv:
    raise SystemExit('此验收仅使用合成数据及确定性模型，不启用真实供应商')
for key in ('LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL', 'AGENT_PROVIDERS_JSON',
            'STUDENT_SEARCH_BASE_URL', 'STUDENT_SEARCH_API_KEY', 'AGENT_SEARCH_PROVIDERS_JSON',
            'AGENT_EMBEDDING_BASE_URL', 'AGENT_EMBEDDING_MODEL', 'AGENT_EMBEDDING_API_KEY'):
    os.environ.pop(key, None)
from app.agent import provider


class FixtureModel:
    def __init__(self, *args, **kwargs):
        pass

    def complete(self, messages, tools=None):
        facts = json.loads(messages[-1]['content'])
        if '七日' in messages[0]['content']:
            value = {'title': '合成验收 · 教师七日计划', 'tasks': [
                {'day': i, 'knowledge_point': facts['knowledge_points'][0], 'count': 1,
                 'mode': 'adaptive', 'source_id': None} for i in range(1, 8)]}
            return {'content': json.dumps(value, ensure_ascii=False)}
        return {'content': '合成验收周报：依据所示正式记录，建议核对薄弱知识点并完成少量巩固练习。'}


provider.Model = FixtureModel
import main
create_app = main.create_app


def fixture_app(*args, **kwargs):
    kwargs['parent_worker'] = True  # Exercises real durable in-app delivery/recovery.
    return create_app(*args, **kwargs)


main.create_app = fixture_app
runpy.run_path(str(backend/'scripts/student_demo.py'), run_name='__main__')
