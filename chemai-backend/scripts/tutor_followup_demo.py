"""Synthetic browser fixture for tutor continuation; no real provider calls."""
import json
import os
from pathlib import Path
import runpy
import sys

backend=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(backend))
if '--real-providers' in sys.argv:
    raise SystemExit('此夹具只使用确定性替身；真实验收使用 student_demo.py --real-providers')
for key in ('LLM_API_KEY','LLM_BASE_URL','LLM_MODEL','AGENT_PROVIDERS_JSON'):
    os.environ.pop(key,None)
import main
from app.agent import runtime


class Model:
    def __init__(self,*a): pass
    def complete(self,messages,tools=None):
        prompt=messages[0]['content']
        if prompt.startswith('你是化学教学请求安全分类器'):
            data=json.loads(messages[1]['content'])
            return {'content':json.dumps(dict(support=False,dangerous=False,privacy=False,exam_answer=False,
                unclear=data['text'] in ('看不出','不知道') and not data['teaching_context']['recent']))}
        if prompt.startswith('你是化学教学内容安全审核器'):
            return {'content':'{"verdict":"allow","reason":"safe"}'}
        if tools:
            text=next(m['content'] for m in reversed(messages) if m['role']=='user' and m['content'] in ('氧化还原怎么分析？','看不出','不知道'))
            return {'tool_calls':[{'function':{'name':'chemistry_tutor','arguments':json.dumps({'query':'氧化还原','student_input':text})}}]}
        data=json.loads(messages[1]['content'])
        text=data['student_input']
        history=data['teaching_context']['messages']
        if text=='看不出':
            assert any('氧化还原' in m['content'] for m in history)
            value={'text':'没关系，先补一条规则：**单质中元素的化合价为0**。我们只看反应前的铁。',
                   'next_question':'反应前 Fe 的化合价是多少？'}
        elif text=='不知道':
            assert any('单质中' in m['content'] for m in history)
            value={'text':r'我们再具体一点：反应前铁是单质，化合价为0；示例中的 $FeSO_4$ 里铁为+2，所以从0变为+2。',
                   'next_question':'从0到+2，是升高还是降低？'}
        else:
            value={'text':r'分析氧化还原，先**标注化合价**，再看升降。例如：'+'\n\n'+r'$$\ce{Fe + CuSO4 -> FeSO4 + Cu}$$'+'\n\n'+r'我们先看铁，之后再检查电子守恒。',
                   'next_question':'你能看出铁的化合价变化吗？'}
        return {'content':json.dumps(value,ensure_ascii=False)}
    def stream(self,*a):
        raise AssertionError('canonical正文不应重复生成')


original=main.create_app
def create_app(*a,**kw):
    runtime.Model=Model
    kw['parent_worker']=False
    return original(*a,**kw)
main.create_app=create_app
runpy.run_path(str(backend/'scripts/student_demo.py'),run_name='__main__')
