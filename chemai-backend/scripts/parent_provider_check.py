"""Explicit two-call real-provider check using fixed synthetic facts only."""
import json
import os
from pathlib import Path
import sys
import time
from dotenv import dotenv_values

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))
from app.services.parent_reports import interpret
from app.services.parent_assistant import PROMPT
from app.services.student_tasks import stream_model
from app.services.parent_runtime import provider_error

for k, v in dotenv_values(backend/'.env').items():
    if v and not os.getenv(k):
        os.environ[k] = v

facts = {'week_start':'2026-11-02', 'window_start':'2026-11-02T00:00:00+08:00', 'window_end':'2026-11-09T00:00:00+08:00',
    'by_source':{'adaptive':{'sample_count':8, 'correct_count':6, 'accuracy':.75, 'score_rate':.75}}, 'comparisons':{},
    'mastery':[{'knowledge_point':'化学式', 'sample_count':8, 'score_rate':.75}], 'traits':[],
    'learning_days':2, 'streak':1, 'practice_count':8, 'active_minutes':12, 'no_data':False,
    'comparison_notice':'合成验收数据，无上周可比样本。'}
try:
    report = interpret(facts, stream_model)
    start, chunks, first = time.monotonic(), [], None
    for chunk in stream_model([{'role':'system','content':PROMPT},
        {'role':'system','content':'合成只读工具数据：'+json.dumps(facts, ensure_ascii=False)},
        {'role':'user','content':'请用两三句话给出一个家庭支持建议，不要声称已经执行操作。'}]):
        if first is None:
            first = time.monotonic()-start
        chunks.append(chunk)
    assert chunks and ''.join(chunks).strip()
    result = {'synthetic_only':True, 'report':{'schema_valid':True,
        'characters':len(report['summary']+report['detail']+report['advice']), 'no_data':report['no_data']},
        'assistant':{'chunks':len(chunks), 'characters':len(''.join(chunks)),
            'first_delta_ms':round(first*1000), 'duration_ms':round((time.monotonic()-start)*1000)}}
    output = backend.parent/'qa-artifacts/parent/real-provider.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result), encoding='utf-8')
    print(json.dumps(result))
except Exception as exc:
    code, _, state = provider_error(exc)
    print(json.dumps({'verified':False, 'error_code':code, 'category':type(exc).__name__, 'state':state,
        'status':getattr(getattr(exc, 'response', None), 'status_code', None)}))
    raise SystemExit(1) from None
