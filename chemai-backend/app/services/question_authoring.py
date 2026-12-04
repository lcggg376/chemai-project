"""Shared fail-closed auditing and question assignment; no HTTP router dependencies."""
from fastapi import HTTPException
from ..audit import audit_question
from ..question_contracts import rebase_visual_positions


def run_audit(content, analysis):
    try:
        return audit_question(content, analysis)
    except Exception:
        # Never persist or return an approved draft when auditing itself failed.
        raise HTTPException(503, "审核服务暂时不可用，请稍后重新审核") from None



def assign(question, data, db=None):
    original_content = question.content
    if data.visual_content.blocks:
        from .question_visuals import validate_assets
        if db is None:
            raise HTTPException(404, '插图资源无法验证')
        with db.no_autoflush:
            validate_assets(db, question.teacher_id, data.visual_content.model_dump(mode='json'))
    for key, value in data.model_dump(exclude={"bank_id", "confirm_review", "draft_token"}).items():
        if key == 'visual_content' and key not in data.model_fields_set and question.question_id is not None:
            question.visual_content = rebase_visual_positions(question.visual_content, original_content, data.content)
            continue
        if key == "options" and value:
            value = [{"label": label, "text": text} for label, text in zip("ABCD", value)]
        setattr(question, key, value)
    report = run_audit(data.content, data.analysis)
    if report["overall"] == "blocked" or (report["overall"] == "warning" and not data.confirm_review):
        raise HTTPException(409, {"message": "请修改被拦截内容" if report["overall"] == "blocked" else "请完成人工复核并确认", "audit_report": report})
    question.audit_report, question.audit_status = report, report["overall"]

