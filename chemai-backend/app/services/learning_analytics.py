"""Read-only, owner-scoped evidence for dashboards and deterministic warnings."""
from collections import Counter, defaultdict
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import joinedload, selectinload

from ..database import utcnow
from ..models import (Account, Teacher, TeacherClassSubject, Class, Student, ExamPaper,
                      ExamRecord, StudentAnswer, AnswerDiagnosis, DiagnosisEvent, Question, WrongBook, ReviewPlan)
from ..practice_models import PracticeSession, PracticeItem, PracticeAnswer
from ..review_models import ReviewEvent
from .diagnosis import digest

REASONS = ('concept', 'calculation', 'reading', 'forgetting')
SOURCES = ('exam', 'adaptive', 'review', 'reinforcement', 'legacy_practice')
LEVELS = {'critical': 3, 'warning': 2, 'info': 1}


def teacher_active(db, teacher_id):
    return db.scalar(select(Teacher).join(Account, Account.teacher_id == Teacher.teacher_id).where(
        Teacher.teacher_id == teacher_id, Teacher.status == 'approved', Account.status == 'active'))


def classes_for(db, teacher_id):
    teacher = teacher_active(db, teacher_id)
    if not teacher:
        return []
    return db.scalars(select(Class).join(TeacherClassSubject, TeacherClassSubject.class_id == Class.class_id).where(
        TeacherClassSubject.teacher_id == teacher_id, TeacherClassSubject.subject == '化学',
        Class.school_id == teacher.school_id).distinct().order_by(Class.class_id)).all()


def guard_class(db, user, class_id):
    if user.role != 'teacher':
        raise HTTPException(403, '仅教师可查看学情')
    obj = next((c for c in classes_for(db, user.profile_id) if c.class_id == class_id), None)
    if obj is None or obj.school_id != user.school_id:
        raise HTTPException(404, '班级不存在或任教关系已失效')
    return obj


def fraction(earned, possible):
    return float(Decimal(str(earned)) / Decimal(str(possible))) if possible else None


def metrics(rows):
    rows = list(rows)
    earned = sum((Decimal(r['earned']) for r in rows), Decimal(0))
    possible = sum((Decimal(r['possible']) for r in rows), Decimal(0))
    correct = sum(r['correct'] for r in rows)
    return {'sample_count': len(rows), 'correct_count': correct, 'error_count': len(rows)-correct,
            'accuracy': fraction(correct, len(rows)), 'error_rate': fraction(len(rows)-correct, len(rows)),
            'score_rate': fraction(earned, possible), 'earned': str(earned), 'possible': str(possible)}


class ClassEvidence:
    def __init__(self, db, teacher_id, classroom, now=None, student_id=None):
        self.now = now or utcnow()
        self.classroom = classroom
        self.teacher_id = teacher_id
        query = select(Student).where(Student.class_id == classroom.class_id, Student.school_id == classroom.school_id)
        if student_id is not None:
            query = query.where(Student.student_id == student_id)
        self.students = db.scalars(query.order_by(Student.student_id)).all()
        self.by_student = {s.student_id: s for s in self.students}
        self.rows, self.records, self.activities = [], [], []
        self._exam_cache = None
        self._student_exam_cache = None
        self.pending = Counter()
        self.quality = Counter()
        self.profiles, self.legacy = {}, {}
        records = db.scalars(select(ExamRecord).join(ExamPaper).where(
            ExamRecord.class_id == classroom.class_id, ExamRecord.student_id.in_(self.by_student), ExamPaper.teacher_id == teacher_id,
            ExamPaper.school_id == classroom.school_id).options(
                joinedload(ExamRecord.paper).selectinload(ExamPaper.items),
                selectinload(ExamRecord.answers))).all()
        diagnosis_ids, diagnosis_fingerprints = {}, {}
        from .exam_evidence import times
        event_times = times(db, records)
        for record in records:
            if record.student_id not in self.by_student:
                continue
            paper, answers = record.paper, {a.item_id: a for a in record.answers}
            event_time = event_times[record.record_id]
            source = 'legacy_practice' if paper.type == 'practice' else 'exam'
            valid = bool(paper.items) and len(answers) == len(paper.items) and record.completed_at is not None
            candidates = []
            for item in paper.items:
                answer = answers.get(item.item_id)
                if not answer or not 0 <= answer.score <= item.max_score:
                    valid = False
                    continue
                fingerprint = digest([answer.student_answer, answer.is_correct, str(answer.score), item.snapshot])
                row = self.row(f'exam:{answer.answer_id}', record.student_id, source, item.snapshot,
                               answer.score, item.max_score, event_time, fingerprint)
                candidates.append(row)
                diagnosis_ids[answer.answer_id] = record.student_id
                diagnosis_fingerprints[answer.answer_id] = fingerprint
            if event_time and event_time <= self.now and valid:
                self.rows.extend(candidates)
                self.records.append(self.record(f'exam:{record.record_id}', record.student_id, source,
                    paper.name, event_time, candidates, paper_id=paper.paper_id,
                    attempt_number=record.attempt_number))
            elif record.completed_at:
                self.quality['invalid_or_future_exam'] += 1
            self.activities.append({'key': f'exam:{record.record_id}', 'student_id': record.student_id,
                'source': source, 'title': paper.name, 'time': event_time or record.taken_at,
                'state': 'confirmed' if valid else 'incomplete', 'sample_count': len(candidates) if valid else 0})
        practices = db.execute(select(PracticeSession, PracticeItem, PracticeAnswer).outerjoin(
            PracticeItem, PracticeItem.session_id == PracticeSession.session_id).outerjoin(
            PracticeAnswer, PracticeAnswer.item_id == PracticeItem.item_id).where(
                PracticeSession.teacher_id == teacher_id, PracticeSession.school_id == classroom.school_id,
                PracticeSession.student_id.in_(self.by_student))).all()
        groups = {}
        for obj, item, answer in practices:
            group = groups.setdefault(obj.session_id, {'obj': obj, 'rows': [], 'times': [], 'items': 0, 'confirmed': 0})
            if item is None:
                continue
            group['items'] += 1
            if answer and answer.submitted_at and answer.submitted_at <= self.now:
                group['times'].append(answer.submitted_at)
                if answer.state != 'confirmed':
                    self.pending[obj.student_id] += 1
            if not answer or answer.state != 'confirmed' or not answer.submitted_at or answer.submitted_at > self.now:
                continue
            if answer.score is None or not 0 <= answer.score <= 10:
                self.quality['invalid_practice_score'] += 1
                continue
            row = self.row(f'practice:{answer.answer_id}', obj.student_id, obj.mode, item.snapshot,
                answer.score, 10, answer.submitted_at, digest([answer.revision, str(answer.score), item.snapshot]))
            self.rows.append(row)
            group['rows'].append(row)
            group['confirmed'] += 1
        for group in groups.values():
            obj = group['obj']
            when = max(group['times']) if group['times'] else obj.created_at
            complete = (obj.state == 'completed' and group['items'] == group['confirmed'] == obj.target_count)
            if complete:
                self.records.append(self.record(f'practice:{obj.session_id}', obj.student_id, obj.mode,
                    {'adaptive':'自适应练习','review':'间隔复习','reinforcement':'错题强化'}[obj.mode], when,
                    group['rows'], revision=obj.revision))
            self.activities.append({'key': f'practice:{obj.session_id}', 'student_id': obj.student_id,
                'source': obj.mode, 'title': {'adaptive':'自适应练习','review':'间隔复习','reinforcement':'错题强化'}[obj.mode],
                'time': when, 'state': obj.state, 'sample_count': group['confirmed']})
        formal_keys = {r['key'] for r in self.rows}
        diagnosis_ids = {aid: sid for aid, sid in diagnosis_ids.items() if f'exam:{aid}' in formal_keys}
        diagnoses = db.scalars(select(AnswerDiagnosis).where(AnswerDiagnosis.answer_id.in_(diagnosis_ids))).all()
        counts = defaultdict(Counter)
        for diagnosis in diagnoses:
            result = diagnosis.result
            if diagnosis.fingerprint != diagnosis_fingerprints[diagnosis.answer_id]:
                self.quality['stale_diagnosis'] += 1
                continue
            if result.get('reason_type') in REASONS and result.get('state') not in ('failed', 'insufficient'):
                counts[diagnosis_ids[diagnosis.answer_id]][result['reason_type']] += 1
        overrides = db.scalars(select(DiagnosisEvent).where(DiagnosisEvent.teacher_id == teacher_id,
            DiagnosisEvent.student_id.in_(self.by_student), DiagnosisEvent.kind == 'profile_override').order_by(
                DiagnosisEvent.event_id.desc())).all()
        for student in self.students:
            count = counts[student.student_id]
            if sum(count.values()):
                self.profiles[student.student_id] = {'values': {r: count[r]/sum(count.values()) for r in REASONS},
                    'origin': 'visible_answers', 'sample_count': sum(count.values())}
            override = next((e for e in overrides if e.student_id == student.student_id and
                e.detail.get('revision') == student.diagnosis_revision and
                e.detail.get('new') == student.diagnosis_profile), None)
            if student.diagnosis_origin == 'teacher' and override:
                self.profiles[student.student_id] = {'values': override.detail['new'], 'origin': 'teacher', 'sample_count': None}
            if student.barrier_profile:
                self.legacy[student.student_id] = student.barrier_profile
        manual = db.execute(select(ReviewEvent, WrongBook).join(ReviewPlan, ReviewPlan.plan_id == ReviewEvent.plan_id).join(
            WrongBook, WrongBook.wrong_id == ReviewPlan.wrong_id).join(Question, Question.question_id == WrongBook.question_id).where(
                WrongBook.student_id.in_(self.by_student), Question.teacher_id == teacher_id,
                ReviewEvent.kind == 'manual')).all()
        for event, wrong in manual:
            self.activities.append({'key': f'manual:{event.event_id}', 'student_id': wrong.student_id,
                'source': 'manual', 'title': '手动标记掌握（不计作答）', 'time': event.created_at,
                'state': 'mastered', 'sample_count': 0})

    def row(self, key, student_id, source, snapshot, score, possible, when, fingerprint):
        tags = sorted(set(t.strip() for t in snapshot.get('knowledge_points', []) if isinstance(t, str) and t.strip()))
        if not tags:
            self.quality['untagged'] += 1
        return {'key': key, 'student_id': student_id, 'source': source, 'tags': tags,
                'difficulty': snapshot.get('difficulty', 'unknown'), 'earned': str(score), 'possible': str(possible),
                'correct': score == possible, 'time': when, 'fingerprint': fingerprint}

    @staticmethod
    def record(key, student_id, source, title, when, rows, **extra):
        return {'key': key, 'student_id': student_id, 'source': source, 'title': title, 'time': when,
            **metrics(rows), 'fingerprint': digest([(r['key'], r['fingerprint']) for r in rows]), **extra}

    def source_rows(self, source, student_id=None):
        return [r for r in self.rows if r['source'] == source and (student_id is None or r['student_id'] == student_id)]

    def knowledge(self, source, student_id=None):
        groups = defaultdict(list)
        for row in self.source_rows(source, student_id):
            for tag in row['tags']:
                groups[tag].append(row)
        return [{'knowledge_point': tag, **metrics(rows), 'last_answer_at': max(r['time'] for r in rows)}
                for tag, rows in sorted(groups.items())]

    def latest_exams(self, student_id=None):
        if self._exam_cache is None:
            latest = {}
            for record in sorted(self.records, key=lambda r: (r['time'], r.get('attempt_number', 0), r['key'])):
                if record['source'] == 'exam':
                    latest[(record['paper_id'], record['student_id'])] = record
            self._exam_cache = list(latest.values())
        return [r for r in self._exam_cache if student_id is None or r['student_id'] == student_id]

    def student_exams(self, student_id):
        if self._student_exam_cache is None:
            groups = defaultdict(list)
            for record in self.latest_exams():
                groups[record['student_id']].append(record)
            self._student_exam_cache = {sid: sorted(rows, key=lambda r: (r['time'], r['key']), reverse=True)
                for sid, rows in groups.items()}
        return self._student_exam_cache.get(student_id, [])

    def low_scores(self, student_id):
        exams = self.student_exams(student_id)[:2]
        return exams if len(exams) == 2 and all(Decimal(e['earned'])/Decimal(e['possible']) < Decimal('.6') for e in exams) else []

    def trend(self, student_id=None):
        groups = defaultdict(list)
        for record in self.latest_exams(student_id):
            groups[record['paper_id']].append(record)
        result = []
        for paper_id, records in groups.items():
            avg = sum(Decimal(r['earned'])/Decimal(r['possible']) for r in records)/len(records)
            result.append({'paper_id': paper_id, 'name': records[0]['title'], 'time': max(r['time'] for r in records),
                'score_rate': float(avg), 'percent_score': float(avg*100), 'participants': len(records),
                'possible': records[0]['possible']})
        return sorted(result, key=lambda r: (r['time'], r['paper_id']))[-5:]

    def student_info(self, student_id, source='exam'):
        student = self.by_student.get(student_id)
        if student is None:
            raise HTTPException(404, '学生不属于当前班级')
        rows = [r for r in self.rows if r['student_id'] == student_id]
        return {'student_id': student_id, 'name': student.display_name, 'student_number': student.student_number,
            'class_id': student.class_id, 'sources': {s: metrics(r for r in rows if r['source'] == s) for s in SOURCES},
            'pending_count': self.pending[student_id], 'last_answer_at': max((r['time'] for r in rows), default=None),
            'diagnosis': self.profiles.get(student_id), 'legacy_profile': self.legacy.get(student_id),
            'knowledge_points': self.knowledge(source, student_id), 'trend': self.trend(student_id),
            'low_score': bool(self.low_scores(student_id)), 'low_score_exams': self.low_scores(student_id),
            'meta': self.meta(source)}

    def meta(self, source):
        return {'as_of': self.now, 'source': source, 'scope': '当前班级名单、当前教师可见数据',
            'correctness': '满分计为完全答对；部分得分计入得分率', 'quality': dict(self.quality),
            'trend_note': '百分制平均分（按满分归一化），不同试卷难度未校准'}

    def overview(self, db, source='exam'):
        from ..analytics_models import WarningLog
        warnings = db.scalars(select(WarningLog).where(WarningLog.teacher_id == self.teacher_id,
            WarningLog.class_id == self.classroom.class_id, WarningLog.student_id.in_(self.by_student),
            WarningLog.status == 'pending')).all()
        by_student = defaultdict(list)
        for warning in warnings:
            by_student[warning.student_id].append(warning)
        focus = []
        for student in self.students:
            profile = self.profiles.get(student.student_id, {}).get('values', {})
            maximum = max(profile.values(), default=0)
            low = self.low_scores(student.student_id)
            active = by_student[student.student_id]
            if maximum or low or active:
                focus.append({'student_id': student.student_id, 'name': student.display_name,
                    'low_score': bool(low), 'low_score_exams': low, 'barrier_max': maximum,
                    'warning_count': len(active), 'warning_level': max((w.level for w in active), key=lambda x: LEVELS[x], default=None),
                    'reasons': ([f'连续两场低于60%：'+ '、'.join(f"{r['score_rate']*100:.1f}%" for r in low)] if low else []) +
                        ([f'{len(active)}条待处理预警'] if active else []) + (['有效障碍诊断'] if maximum else [])})
        focus.sort(key=lambda s: (-LEVELS.get(s['warning_level'], 0), -int(s['low_score']), -s['barrier_max'], s['student_id']))
        trend = self.trend()
        profiles = list(self.profiles.values())
        knowledge = self.knowledge(source)
        return {'class_id': self.classroom.class_id, 'class_name': self.classroom.name,
            'overview': {'total_students': len(self.students), 'exam_count': len({r['paper_id'] for r in self.latest_exams()}),
                'attention_count': len(focus), 'recent_exam_avg': trend[-1]['percent_score'] if trend else None,
                'source_mastery': metrics(self.source_rows(source))},
            'sources': {s: metrics(self.source_rows(s)) for s in SOURCES},
            'knowledge_points': knowledge,
            'top_errors': sorted(knowledge, key=lambda r: (-r['error_rate'], r['knowledge_point']))[:8],
            'barriers': {'values': {r: sum(p['values'].get(r, 0) for p in profiles)/len(profiles) if profiles else None for r in REASONS},
                'coverage': len(profiles), 'legacy_coverage': len(self.legacy),
                'no_data': sum(s.student_id not in self.profiles and s.student_id not in self.legacy for s in self.students)},
            'trend': trend, 'focus_students': focus[:5], 'low_score_students': [s for s in focus if s['low_score']],
            'heatmap': self.heatmap(source),
            'meta': self.meta(source)}

    def heatmap(self, source, offset=0, limit=20):
        tags = [r['knowledge_point'] for r in self.knowledge(source)]
        cells = defaultdict(list)
        for row in self.source_rows(source):
            for tag in row['tags']:
                cells[(row['student_id'], tag)].append(row)
        return {'knowledge_points': tags, 'total': len(self.students), 'offset': offset, 'limit': limit,
            'items': [{'student_id': s.student_id, 'name': s.display_name, 'low_score': bool(self.low_scores(s.student_id)),
                'cells': {tag: metrics(cells[(s.student_id, tag)]) for tag in tags}}
                for s in self.students[offset:offset+limit]], 'meta': self.meta(source)}


def last_activity(db, student, now):
    # Only a timestamp crosses teacher contexts, never another teacher's scores/content.
    values = [student.last_practice_at]
    values.append(db.scalar(select(func.max(PracticeAnswer.submitted_at)).join(PracticeItem).join(
        PracticeSession).where(PracticeSession.student_id == student.student_id, PracticeAnswer.submitted_at <= now)))
    from .exam_evidence import time_expression
    exam_time = time_expression()
    values.append(db.scalar(select(func.max(exam_time)).where(
        ExamRecord.student_id == student.student_id, ExamRecord.completed_at.is_not(None), exam_time <= now)))
    return max((v for v in values if v is not None and v <= now), default=None)
