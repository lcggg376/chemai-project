"""Explicit synthetic content acceptance. No normal DB or real providers."""
import json
import os
from pathlib import Path
import runpy
import sys

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))
if '--real-providers' in sys.argv:
    raise SystemExit('本验收仅允许合成数据和确定性供应商替身')
for key in ('LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL', 'AGENT_PROVIDERS_JSON', 'BAIDU_OCR_API_KEY', 'BAIDU_OCR_SECRET_KEY',
            'STUDENT_SEARCH_BASE_URL', 'STUDENT_SEARCH_API_KEY', 'AGENT_SEARCH_PROVIDERS_JSON',
            'AGENT_EMBEDDING_BASE_URL', 'AGENT_EMBEDDING_MODEL', 'AGENT_EMBEDDING_API_KEY'):
    os.environ.pop(key, None)
import main
from app.agent import runtime, provider
from app.services import ocr_providers


class FixtureModel:
    def __init__(self, *args, **kwargs): pass
    def complete(self, messages, tools=None):
        if messages[0]['content'].startswith('你是化学教学请求安全分类器'):
            text = json.loads(messages[1]['content'])['text']
            return {'content': json.dumps({'support': '我很焦虑' in text, 'dangerous': False,
                'exam_answer': False, 'privacy': False, 'unclear': False})}
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
            return {'content': '{"verdict":"allow","reason":"safe"}'}
        if tools:
            if any(('验收概念' in m.get('content', '') or '验收取消' in m.get('content', '')) for m in messages if m['role'] == 'user'):
                return {'content': ''}
            if any(m['role'] == 'tool' for m in messages):
                return {'content': ''}
            prefix = '本人对话辅导状态（仅ID/版本元数据）：'
            states = json.loads(next(m['content'][len(prefix):] for m in messages if m['content'].startswith(prefix)))
            text = messages[-2]['content']
            name, args = 'step_by_step_solve', {'problem': '水的摩尔质量已知，如何选择物质的量公式？', 'subject': 'stoichiometry'}
            if '记忆' in text:
                name, args = 'memory_student_get', {}
            elif states:
                args.update(tutoring_id=states[0]['tutoring_id'], expected_revision=states[0]['revision'], student_input=text)
            return {'tool_calls': [{'function': {'name': name, 'arguments': json.dumps(args, ensure_ascii=False)}}]}
        prompt = messages[0]['content']
        if '"topics"' in prompt:
            value = {'summary': '讨论了已知量、公式选择和单位检查，下一次可继续解释关系式。', 'topics': ['物质的量'], 'unresolved': ['单位检查']}
        elif '"advance"' in prompt:
            value = {'feedback': '你说出了当前步骤的依据。', 'next_question': '下一步你会怎样检查条件和单位？', 'advance': True}
        elif '"explanation"' in prompt:
            value = {'explanation': '物质的量帮助我们描述粒子的集体数量。', 'examples': ['一打表示十二个，摩尔也对应确定数量。'], 'check_question': '你认为这里在数哪类粒子？'}
        elif '"purpose"' in prompt:
            value = {'purpose': '观察教学模拟中的反应现象', 'apparatus': ['试管'], 'steps': ['阅读给定条件'],
                'observations': ['根据条件讨论现象'], 'equations': [], 'principle': '先确认反应条件和物质。', 'safety': '仅课堂文字模拟，不在家复现危险操作。', 'key_points': ['条件与现象的关系']}
        elif '"ambiguities"' in prompt:
            value = {'name': '乙醇', 'formula': 'C2H6O', 'description': '两个碳依次相连，末端连接羟基；其余价键由氢补足。', 'ambiguities': []}
        elif '"suggestions"' in prompt:
            value = {'summary': '依据所示正式记录，可先核对薄弱知识点并完成少量巩固。', 'detail': '这是一份有范围限制的合成验收预览。', 'suggestions': ['用自己的话解释化学式。']}
        else:
            value = {'text': '可以从粒子观念设计教学活动，并检查学生对符号的理解。', 'next_question': ''}
        return {'content': json.dumps(value, ensure_ascii=False)}
    def stream(self, messages):
        if any('验收取消' in m.get('content', '') for m in messages if m['role'] == 'user'):
            import time
            time.sleep(3)
            yield '这个被取消的正文不应显示。'
            return
        if any('验收概念' in m.get('content', '') for m in messages if m['role'] == 'user'):
            system = messages[0]['content']
            if '严谨说明' in system:
                yield '摩尔是物质的量单位，推导时要核对粒子种类和单位。你会怎样列关系式？'
            else:
                yield '摩尔帮助描述粒子数量。你能先说说已知条件吗？'
            return
        yield '已读取本人正式学习记忆；可以据此选择下一个讨论的知识点。'


original = main.create_app


def fixture_app(*args, **kwargs):
    # student_demo installs its own defaults before calling us; replace them here.
    runtime.Model = provider.Model = FixtureModel
    from PIL import Image, ImageDraw
    picture = Image.new('RGB', (400, 300), 'white')
    ImageDraw.Draw(picture).text((25, 30), '1. B\nH2O', fill='black')
    picture.save(backend.parent/'qa-artifacts/student/content-tools-image.png')
    ocr_providers.BAIDU.recognize = lambda path: {'text': '1. B\nH2O', 'provider': 'fixture:ocr', 'needs_review': False,
        'lines': [{'text': '1. B\nH2O', 'location': None, 'confidence': 1.0}]}
    def extract(prompt, payload):
        if '从OCR原文提取' in prompt:
            return {'student_number': 'demo-001', 'student_name': '小禾', 'multiple_students': False,
                    'answers': [{'label': '1', 'answer': 'B'}], 'questions': []}
        return {'score': '6', 'reason': '合成手写作答依据', 'basis': ['冻结参考材料']}
    ocr_providers.model_json = extract
    kwargs['ocr_worker'] = True
    kwargs['parent_worker'] = False
    return original(*args, **kwargs)


main.create_app = fixture_app
runpy.run_path(str(backend/'scripts/student_demo.py'), run_name='__main__')
