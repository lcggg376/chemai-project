"""Small valid object graphs; each requested model has ancestors but no children.

Keeping descendants out of these graphs lets CRUD tests verify actual deletion,
while separate tests verify RESTRICT when historical children do exist.
"""

from datetime import timedelta
from decimal import Decimal

from app import models as m
from app.database import utcnow


class ModelFactory:
    def __init__(self, session):
        self.session = session
        self.objects = {}

    def get(self, model):
        if model in self.objects:
            return self.objects[model]
        get = self.get
        builders = {
            m.School: lambda: m.School(name="模型测试学校"),
            m.Grade: lambda: m.Grade(school=get(m.School), name="高一", year=2026),
            m.Class: lambda: m.Class(grade=get(m.Grade), name="一班"),
            m.Teacher: lambda: m.Teacher(school=get(m.School), display_name="教师甲"),
            m.TeacherClassSubject: lambda: m.TeacherClassSubject(teacher=get(m.Teacher), classroom=get(m.Class)),
            m.Student: lambda: m.Student(classroom=get(m.Class), student_number="001", display_name="学生化名"),
            m.Parent: lambda: m.Parent(display_name="家长甲"),
            m.Account: lambda: m.Account(username="parent", password_hash="test-only-not-used-for-login",
                                         role="parent", parent=get(m.Parent)),
            m.StudentParentBinding: lambda: m.StudentParentBinding(student=get(m.Student), parent=get(m.Parent)),
            m.ExamBank: lambda: m.ExamBank(school_id=get(m.School).school_id, teacher=get(m.Teacher), name="化学题库"),
            m.Question: lambda: m.Question(bank=get(m.ExamBank), content="水的化学式？", question_type="fill_blank",
                                           answer="H2O", knowledge_points=["化学式"]),
            m.ExamPaper: lambda: m.ExamPaper(classroom=get(m.Class), teacher=get(m.Teacher), name="周测"),
            m.ExamPaperQuestion: lambda: m.ExamPaperQuestion(paper=get(m.ExamPaper), question=get(m.Question),
                sort_order=0, max_score=Decimal("5.00"), snapshot={"content": "水的化学式？", "question_type": "fill_blank",
                    "options": None, "answer": "H2O", "analysis": None, "knowledge_points": ["化学式"]}),
            m.ExamRecord: lambda: m.ExamRecord(student=get(m.Student), paper=get(m.ExamPaper)),
            m.StudentAnswer: lambda: m.StudentAnswer(record=get(m.ExamRecord), paper_question=get(m.ExamPaperQuestion),
                student_answer="HO", is_correct=False, score=Decimal("1.50")),
            m.Diagnosis: lambda: m.Diagnosis(student=get(m.Student), record=get(m.ExamRecord),
                weak_knowledge_points=[{"name": "化学式", "error_rate": 0.5}], suggestions=["复习化学式"]),
            m.WrongBook: lambda: m.WrongBook(student=get(m.Student), question=get(m.Question),
                first_answer=get(m.StudentAnswer)),
            m.ReviewPlan: lambda: m.ReviewPlan(wrong_entry=get(m.WrongBook), next_review_at=utcnow() + timedelta(days=1)),
        }
        obj = builders[model]()
        self.session.add(obj)
        self.session.flush()
        self.objects[model] = obj
        return obj
