"""Isolated OCR acceptance server. Synthetic providers by default, never business data."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
from collections import Counter
from threading import Lock

backend = Path(__file__).resolve().parents[1]
root = backend.parent
sys.path.insert(0, str(backend))
from alembic import command
from alembic.config import Config
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session
from app.database import make_engine
from app.auth import AuthSettings, hash_password, load_principal
from app.models import School, Grade, Class, Teacher, Student, TeacherClassSubject, Account, ExamBank
from app.ocr_schemas import PaperBody
from app.services import ocr_providers as providers, ocr_grading as grading
from main import create_app
import uvicorn

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database', type=Path, required=True)
parser.add_argument('--port', type=int, default=8013)
parser.add_argument('--manual-only', action='store_true', help='Disable all model/OCR configuration; verify the real manual path')
parser.add_argument('--resume', action='store_true', help='Resume only this script-created isolated demo')
parser.add_argument('--real-providers', action='store_true', help='Use configured real providers with synthetic materials only')
args = parser.parse_args()
if args.manual_only and args.real_providers:parser.error('--manual-only不能与--real-providers同时使用')
selected_mode = 'manual' if args.manual_only else 'real' if args.real_providers else 'fixture'
path = args.database.resolve()
allowed_roots = ((root / '.tools/verification').resolve(), (root / 'qa-artifacts/ocr').resolve())
if not any(path.is_relative_to(folder) for folder in allowed_roots) or path.suffix != '.db':
    parser.error('只允许指定隔离验收目录中的.db文件')
if args.resume:
    marker = path.with_suffix('.ids.json')
    if not path.is_file() or not marker.is_file():
        parser.error('只可恢复具有本脚本.ids.json标记的隔离演示')
    ids = json.loads(marker.read_text(encoding='utf-8'))
    if ids.get('mode') != selected_mode or not ids.get('class_id'):
        parser.error('演示标记或供应商模式不匹配')
elif path.exists():
    parser.error('新演示库必须不存在；本脚本已创建的演示可使用--resume')
path.parent.mkdir(parents=True, exist_ok=True)
if not args.resume:path.touch(exist_ok=False)
asset_dir = path.with_suffix('.assets')
asset_dir.mkdir(exist_ok=args.resume)
os.environ['OCR_STORAGE_DIR'] = str(asset_dir / 'private')
cfg = Config(str(backend / 'alembic.ini'))
cfg.set_main_option('script_location', str(backend / 'alembic'))
url = 'sqlite:///' + path.as_posix()
cfg.set_main_option('sqlalchemy.url', url)
command.upgrade(cfg, 'head')
engine = make_engine(url)
if not args.resume:
    with Session(engine) as db:
        school = School(name='OCR验收学校')
        db.add(school); db.flush()
        grade = Grade(school=school, name='高一', year=2026)
        teacher = Teacher(school=school, display_name='OCR验收教师', status='approved')
        db.add_all([grade, teacher]); db.flush()
        classroom = Class(grade=grade, name='OCR演示一班')
        db.add(classroom); db.flush()
        db.add(TeacherClassSubject(teacher=teacher, classroom=classroom))
        students = [Student(classroom=classroom, student_number=f'ocr-00{i}', display_name=f'验收学生{i}') for i in (1,2)]
        db.add_all(students); db.flush()
        password = hash_password('OCR-QA-2026!')
        account = Account(username='ocr-teacher', password_hash=password, role='teacher', teacher=teacher)
        db.add(account)
        db.add(Account(username='ocr-student', password_hash=password, role='student', student=students[0]))
        db.add(ExamBank(school_id=school.school_id, teacher=teacher, name='OCR验收题库'))
        db.commit()
        definitions = [
            ('choice', 'Which formula is water?', 'B', ['H2','H2O','O2','CO2']),
            ('fill_blank', 'Write the formula of water.', 'H2O', None),
            ('calculation', 'Water has molar mass 18 g/mol. Calculate mass of 2 mol.', '36g', None),
            ('experiment', 'Describe how to test for water using anhydrous copper sulfate.', 'White copper sulfate turns blue.', None),
        ]
        data = {'class_id': classroom.class_id, 'name': 'OCR四题型验收考试', 'type': 'monthly', 'items': [
            {'label': str(n+1), 'max_score': '6', 'confirm_review': True, 'question': {
                'content': stem, 'question_type': kind, 'answer': answer, 'options': options,
                'analysis': '对照题干条件和标准答案，核对必要过程。', 'difficulty': 'medium', 'knowledge_points': ['化学式']}}
            for n, (kind, stem, answer, options) in enumerate(definitions)]}
        paper_id = grading.configure_paper(db, load_principal(db, account.account_id), PaperBody.model_validate(data))
        ids = {'paper_id': paper_id, 'class_id': classroom.class_id, 'student_ids': [s.student_id for s in students],
               'assets': str(asset_dir), 'mode': selected_mode}
        path.with_suffix('.ids.json').write_text(json.dumps(ids), encoding='utf-8')

image = Image.new('RGB', (1000, 1400), 'white')
draw = ImageDraw.Draw(image)
lines = ['SYNTHETIC OCR ACCEPTANCE CARD', 'Student: ocr-001', '1. B', '2. H2O', '3. m = n*M = 2*18 = 36g',
         '4. Anhydrous copper sulfate changes from white to blue.', 'Knowledge: 化学式', 'Reference answer: B']
for number, line in enumerate(lines):
    draw.text((50, 60+number*100), line, fill='black', font_size=24)
image.save(asset_dir/'answer-card.png')
image.save(asset_dir/'two-pages.pdf', 'PDF', save_all=True, append_images=[image])

paper_parts = (
    '1. 水的化学式是什么？\nA. H2\nB. H2O\nC. O2\nD. CO2\n【答案】B\n【知识点】化学式\n2. 二氧化碳的化学式是',
    'A. CO\nB. O2\nC. CO2\nD. N2\n【答案】C\n【知识点】化学式',
)
for index, color in enumerate(('red', 'blue'), start=1):
    part = Image.new('RGB', (1000, 1400), 'white')
    drawing = ImageDraw.Draw(part)
    drawing.rectangle((0, 0, 60, 60), fill=color)
    drawing.text((90, 90), f'Synthetic OCR question paper, part {index}', fill='black', font_size=30)
    part.save(asset_dir / f'paper-part{index}.png')

if args.manual_only:
    for name in ('LLM_API_KEY','LLM_BASE_URL','LLM_MODEL','BAIDU_OCR_API_KEY','BAIDU_OCR_SECRET_KEY'):
        os.environ.pop(name, None)
    os.environ['MINERU_EXECUTABLE'] = 'disabled-for-manual-acceptance'

if not args.real_providers and not args.manual_only:
    # These replacements exist only in this explicit test launcher, never in production services.
    for name in ('LLM_API_KEY','LLM_BASE_URL','LLM_MODEL','BAIDU_OCR_API_KEY','BAIDU_OCR_SECRET_KEY'):
        os.environ.pop(name, None)
    actual_capabilities = providers.capabilities
    def fixture_capabilities():
        result = actual_capabilities()
        result['baidu']['configured'] = result['mineru']['configured'] = result['llm']['configured'] = True
        result['demo_mode'] = True
        return result
    providers.capabilities = fixture_capabilities
    text = '\n'.join(lines)
    attempts, attempt_lock = Counter(), Lock()

    def recognized(image_path=None, **kwargs):
        source = text
        if image_path is not None:
            with Image.open(image_path) as image:
                r, g, b = image.convert('RGB').getpixel((12, 12))
            if r > 200 and g < 80 and b < 80:
                source = paper_parts[0]
            elif b > 200 and r < 80 and g < 80:
                with attempt_lock:
                    attempts[image_path] += 1
                    if attempts[image_path] == 1:
                        raise providers.ProviderError('baidu_timeout_or_network')
                source = paper_parts[1]
        return {'text': source, 'lines': [], 'provider': 'fixture:baidu', 'needs_review': True,
                'raw': {'fixture': True, 'text': source}}

    providers.BAIDU.recognize = recognized
    providers.mineru_pdf = lambda *a, **kw: {0: {**recognized(), 'provider': 'fixture:mineru'}}
    def fixture_model(prompt, payload):
        if 'message' in payload:
            message = payload['message']
            return {'tool': 'propose_ocr_save' if '保存' in message else 'propose_ocr_grading' if '批改' in message else 'query_ocr_progress'}
        if 'max_score' in payload:
            return {'score': 3, 'reason': '模拟供应商：过程部分正确，待教师复核', 'basis': ['合成评分依据']}
        if payload['purpose'] == 'question_paper':
            examples = {
                '1': ('水的化学式是什么？', ['H2', 'H2O', 'O2', 'CO2']),
                '2': ('二氧化碳的化学式是？', ['CO', 'O2', 'CO2', 'N2']),
            }
            return {'questions': [{'label': label, 'data': {'content': examples[label][0],
                'question_type': 'choice', 'options': examples[label][1], 'knowledge_points': ['化学式']}}
                for label in (payload.get('owned_labels') or ['1']) if label in examples]}
        return {'student_number': 'ocr-001', 'student_name': '验收学生1', 'answers': [
            {'label': '1', 'answer': 'B'}, {'label': '2', 'answer': 'H2O'},
            {'label': '3', 'answer': 'm=nM=2*18=36g'}, {'label': '4', 'answer': 'White copper sulfate turns blue.'}],
            'questions': [{'label': '1', 'data': {'content': '水的化学式是什么？', 'question_type': 'choice',
                'options': ['H2','H2O','O2','CO2'], 'answer': 'B', 'analysis': '水的化学式为H2O。',
                'knowledge_points': ['化学式'], 'difficulty': 'medium'}}]}
    providers.model_json = fixture_model

print(f'http://127.0.0.1:{args.port}/ocr-grading | ocr-teacher / OCR-QA-2026! | mode={ids["mode"]}', flush=True)
uvicorn.run(create_app(AuthSettings(secrets.token_hex(32)), engine, diagnosis_worker=False, practice_worker=False,
                       warning_worker=False, ocr_worker=True), host='127.0.0.1', port=args.port)
