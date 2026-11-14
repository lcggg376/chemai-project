"""Isolated teacher chat acceptance; real mode uses synthetic accounts only."""
import sys,json,time,runpy
from pathlib import Path
backend=Path(__file__).resolve().parents[1];sys.path.insert(0,str(backend))
import main
from app.services import teacher_chat
class Fixture:
    def __init__(self,*a):self.ident=a[-1]
    def complete(self,messages,tools=None):
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):return {'content':'{"verdict":"allow","reason":"safe"}'}
        question=messages[-1]['content']
        if question=='模拟失败':
            from app.teacher_chat_models import Run
            from sqlalchemy import select,func
            with self.factory() as db:
                run=db.get(Run,self.ident)
                attempts=db.scalar(select(func.count()).select_from(Run).where(Run.question_id==run.question_id))
            if attempts==1:raise ValueError('synthetic unavailable')
        if question=='请慢一点':time.sleep(3)
        if '备课' in question:value='可以将备课分成目标、活动与练习三个部分，每次先确定一个目标。'
        elif question=='为什么？':
            assert len(messages)>2
            value='因为锌失去电子，化合价由0升到+2；氢得到电子，由+1降到0。'
        else:value='锌与稀盐酸发生氧化还原反应：\n\n$$\\ce{Zn + 2HCl -> ZnCl2 + H2}$$\n\n|元素|化合价变化|\n|---|---|\n|Zn|0到+2|\n|H|+1到0|'
        return {'content':value}
original=main.create_app
def create(*a,**kw):
    kw['teacher_chat_worker']=True
    if '--real-providers' not in sys.argv:
        from app.database import make_session_factory
        Fixture.factory=staticmethod(make_session_factory(kw.get('engine') if 'engine' in kw else a[1]))
        teacher_chat.Model=Fixture
    return original(*a,**kw)
main.create_app=create
runpy.run_path(str(backend/'scripts/student_demo.py'),run_name='__main__')
