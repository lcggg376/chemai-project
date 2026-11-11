"""Shared fail-closed auditing and question assignment; no HTTP router dependencies."""
from fastapi import HTTPException
from ..audit import audit_question


def run_audit(content, analysis):
    try:
        return audit_question(content, analysis)
    except Exception:
        # Never persist or return an approved draft when auditing itself failed.
        raise HTTPException(503, "审核服务暂时不可用，请稍后重新审核") from None



def assign(question, data):
    for key, value in data.model_dump(exclude={"bank_id", "confirm_review", "draft_token"}).items():
        if key == "options" and value:
            value = [{"label": label, "text": text} for label, text in zip("ABCD", value)]
        setattr(question, key, value)
    report = run_audit(data.content, data.analysis)
    if report["overall"] == "blocked" or (report["overall"] == "warning" and not data.confirm_review):
        raise HTTPException(409, {"message": "请修改被拦截内容" if report["overall"] == "blocked" else "请完成人工复核并确认", "audit_report": report})
    question.audit_report, question.audit_status = report, report["overall"]

