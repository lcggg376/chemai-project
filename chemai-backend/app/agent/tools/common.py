import hashlib
import json
from dataclasses import dataclass, field
from time import monotonic
from fastapi import HTTPException
from sqlalchemy import select
from ...auth import load_principal
from ...database import utcnow
from ...models import Account, Question
from ...banks import owned_questions
from ...question_contracts import QuestionData
from ..tool_models import ToolRun, ToolDraft


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()


def identity(db, user):
    db.expire_all()
    current = load_principal(db, user.account_id)
    account = db.get(Account, user.account_id)
    if account.token_version != user.token_version:
        raise HTTPException(401, '登录凭据已失效')
    if current.role != 'teacher' or user.role != 'teacher':
        raise HTTPException(403, '仅教师可使用此工具组')
    if (current.profile_id, current.school_id) != (user.profile_id, user.school_id):
        raise HTTPException(401, '身份已变化，请重新登录')


@dataclass
class Context:
    db: object
    user: object
    run_id: str
    model: object = None
    deadline: float = field(default_factory=lambda: monotonic()+120)

    def guard(self):
        identity(self.db, self.user)
        run = self.db.get(ToolRun, self.run_id)
        if run is None or run.account_id != self.user.account_id:
            raise HTTPException(404, '工具运行不存在')
        if run.auth_version != self.user.token_version or run.expires_at <= utcnow():
            raise HTTPException(409, '工具运行已过期，请重新开始')
        return run

    def checkpoint(self):
        self.guard()
        if monotonic() >= self.deadline:
            raise ValueError('工具执行时间预算已用完')
        # No read transaction or SQLite lock across external waits.
        self.db.rollback()

    def complete(self, messages):
        if self.model is None:
            from ..provider import Model, Budget
            self.model = Model(Budget(check=self.checkpoint), run_id=self.run_id)
        self.checkpoint()
        result = self.model.complete(messages)
        self.checkpoint()
        return result


def owned_question(ctx, ident):
    obj = ctx.db.scalar(owned_questions(ctx.user).where(Question.question_id == ident))
    if obj is None:
        raise HTTPException(404, '题目不存在')
    return obj


def question_data(obj):
    data = {key: getattr(obj, key) for key in QuestionData.model_fields}
    data['analysis'] = data['analysis'] or ''
    if data['options']:
        data['options'] = [r['text'] for r in data['options']]
    return QuestionData.model_validate(data).model_dump(mode='json')


def own_draft(ctx, ident):
    obj = ctx.db.get(ToolDraft, ident)
    if obj is None or obj.account_id != ctx.user.account_id:
        raise HTTPException(404, '草稿不存在')
    return obj


def draft_view(obj):
    return {'draft_id': obj.draft_id, 'revision': obj.revision, 'question': obj.data,
            'audit_report': obj.audit, 'content_hash': obj.content_hash, 'saved_question_id': obj.question_id}
