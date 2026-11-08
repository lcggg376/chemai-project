"""Isolated browser acceptance demo. Deterministic model double, not a live AI provider.

Uses practice_demo's NEW-database-only guard and synthetic accounts. Never use
this entry point as an application deployment command.
"""
import itertools
from pathlib import Path
import runpy
import sys

backend=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(backend))
from app.services import adaptive_practice as practice

numbers=itertools.count(1)


def model_double(kind,payload):
    if kind=='grade':
        return {'score':10,'feedback':'演示批改建议，必须由教师复核。','basis':['演示标准答案']},'demo-double'
    n=next(numbers)
    question_type=payload['question_type']
    return {'content':f'有{n+1}个水分子，每个水分子有几个氢原子？',
        'question_type':question_type,'options':['2','1','3','4'] if question_type=='choice' else None,
        'answer':'A' if question_type=='choice' else '2','analysis':'水的化学式为 $H_2O$，每个分子含2个氢原子。',
        'difficulty':payload['difficulty'],'knowledge_points':payload['knowledge_points']},'demo-double'


if __name__=='__main__':
    practice.call_model=model_double
    runpy.run_path(str(backend/'scripts'/'practice_demo.py'),run_name='__main__')
