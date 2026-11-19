"""Independent assets. Public readers receive only a confirmed crop."""
import hashlib
import uuid
from contextlib import nullcontext

from fastapi import HTTPException
from sqlalchemy import select, event, func
from sqlalchemy.orm import Session

from ..models import Question, Account, ExamBankQuestion
from ..visual_models import QuestionAsset
from ..ocr_document import VisualContent
from . import ocr_media
from .ocr_common import transaction
from .ocr_documents import page_guard
from .ocr_regions import crop


@event.listens_for(Session, 'after_commit')
def _assets_committed(session):
    if not session.in_nested_transaction():
        session.info.pop('pending_question_asset_files', None)


@event.listens_for(Session, 'after_soft_rollback')
def _assets_rolled_back(session, previous):
    retained = []
    for path, created_in in session.info.pop('pending_question_asset_files', []):
        cursor = created_in
        while cursor is not None and cursor is not previous:
            cursor = cursor.parent
        if previous.parent is None or cursor is previous:
            path.unlink(missing_ok=True)
        else:
            retained.append((path, created_in))
    if retained:
        session.info['pending_question_asset_files'] = retained


def validate_assets(db, teacher_id, content):
    data = VisualContent.model_validate(content)
    pixels = 0
    for block in data.blocks:
        asset = db.get(QuestionAsset, block.asset_id) if db else None
        if not asset or asset.teacher_id != teacher_id:
            raise HTTPException(404, '插图不属于本人可写资源')
        rect = asset.source_geometry['rect']
        pixels += rect['width'] * rect['height']
        if pixels > ocr_media.MAX_PIXELS:
            raise HTTPException(422, '每题插图总像素不能超过2500万，请缩小区域或分题保存')
        blocks = func.json_each(Question.visual_content, '$.blocks').table_valued('value')
        bound = db.scalar(select(Question.question_id).where(Question.teacher_id == teacher_id,
            select(1).select_from(blocks).where(func.json_extract(blocks.c.value, '$.asset_id') == asset.asset_id).exists()).limit(1))
        if bound is None:
            from ..auth import load_principal
            account_id = db.scalar(select(Account.account_id).where(Account.teacher_id == teacher_id))
            if account_id is None:
                raise HTTPException(404, '插图权限已失效')
            page_guard(db, load_principal(db, account_id), asset.page_id)


def create(db, user, page_id, region_id, expected, atomic=True, *, allow_automatic=False):
    page = page_guard(db, user, page_id, expected)
    region = next((r for r in (page.content_document or {}).get('regions', []) if r['id'] == region_id), None)
    from .ocr_layout import automatic_region
    if not region or not region['confirmed'] and not (allow_automatic and automatic_region(region)):
        raise HTTPException(409, '请先核对并确认图片区域')
    payload = crop(db, user, page_id, region_id)
    checksum = hashlib.sha256(payload).hexdigest()
    document = page.content_document
    source_geometry = {'size': document['size'], 'rect': region['rect']}
    evidence_id = document.get('evidence_id')
    with transaction(db) if atomic else nullcontext():
        page_guard(db, user, page_id, expected)
        old = db.scalar(select(QuestionAsset).where(QuestionAsset.teacher_id == user.profile_id,
                        QuestionAsset.page_id == page_id, QuestionAsset.digest == checksum,
                        QuestionAsset.source_geometry == source_geometry, QuestionAsset.evidence_id == evidence_id))
        if old:
            return old.asset_id
        ident = uuid.uuid4().hex
        path = ocr_media.private_path(ident + '.png')
        try:
            # UUID keys are never used as public URLs or supplied by the client.
            with path.open('xb') as output:
                output.write(payload)
            created_in = db.get_nested_transaction() or db.get_transaction()
            db.info.setdefault('pending_question_asset_files', []).append((path, created_in))
            db.add(QuestionAsset(asset_id=ident, teacher_id=user.profile_id, page_id=page_id,
                                 storage_key=ident + '.png', digest=checksum,
                                 evidence_id=evidence_id, source_geometry=source_geometry))
            db.flush()
        except Exception:
            path.unlink(missing_ok=True)
            raise
    return ident


def contains(content, asset_id):
    return any(b.get('asset_id') == asset_id for b in (content or {}).get('blocks', []))


def authorize(db, user, asset_id, diagnosis_record_id=None):
    asset = db.get(QuestionAsset, asset_id)
    if not asset:
        raise HTTPException(404, '插图不存在')
    if diagnosis_record_id is not None:
        from .diagnosis import check_record, report_for
        record = check_record(db, user, diagnosis_record_id, report=True)
        report = report_for(db, record, user.role == 'teacher')
        questions = [a['question'] for a in report['answers']] + report['recommendations']
        if any(contains(q.get('visual_content'), asset_id) for q in questions):
            return asset
        raise HTTPException(404, '此报告不包含所请求插图')
    if user.role == 'teacher':
        from ..banks import shared_bank_ids
        # Sharing is checked fresh on every request, including current eligibility.
        shared = shared_bank_ids(db, user)
        query = select(Question).where(Question.school_id == user.school_id,
            (Question.teacher_id == user.profile_id) | Question.question_id.in_(
                select(ExamBankQuestion.question_id).where(ExamBankQuestion.bank_id.in_(shared))))
        if any(contains(q.visual_content, asset_id) for q in db.scalars(query)):
            return asset
        if asset.teacher_id == user.profile_id:
            page_guard(db, user, asset.page_id)
            return asset
    if user.role in ('teacher', 'student'):
        from ..practice_models import PracticeItem, PracticeSession
        from .adaptive_practice import guard
        query = select(PracticeItem).join(PracticeSession).where(
            PracticeSession.teacher_id == user.profile_id if user.role == 'teacher'
            else PracticeSession.student_id == user.profile_id)
        for item in db.scalars(query):
            if contains(item.snapshot.get('visual_content'), asset_id):
                try:
                    guard(db, user, item.session_id)
                    return asset
                except HTTPException:
                    pass
    if user.role == 'student':
        from ..models import WrongBook
        from .spaced_review import authorized_wrong, plan_info
        for wrong in db.scalars(select(WrongBook).where(WrongBook.student_id == user.profile_id)):
            try:
                authorized_wrong(db, user, wrong.wrong_id)
                visible = plan_info(db, wrong)
                if visible['available'] and contains(visible['question'].get('visual_content'), asset_id):
                    return asset
            except HTTPException:
                pass
        from .student_evidence import exam_data
        if any(contains(item['question'].get('visual_content'), asset_id)
               for record in exam_data(db, user.profile_id) for item in record['items']):
            return asset
    raise HTTPException(404, '插图不存在或已失去访问权限')
