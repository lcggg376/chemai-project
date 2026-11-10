"""Shared numeric claim policy for safe parent and Agent report facts."""
import re


def validate_claims(text, facts):
    percentages, counts, scores = set(), set(), set()
    days, minutes = set(), set()
    def walk(value):
        if isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            for key, item in value.items():
                if item is not None and not isinstance(item, (dict, list, bool)):
                    try:
                        number = float(item)
                    except (TypeError, ValueError):
                        number = None
                    if number is not None:
                        if key in ('sample_count', 'correct_count', 'practice_count', 'error_count'):
                            counts.add(number)
                        elif key in ('accuracy', 'score_rate'):
                            percentages.update((round(number*100), round(number*100, 1)))
                        elif key in ('score', 'max_score'):
                            scores.add(number)
                        elif key in ('learning_days', 'streak'):
                            days.add(number)
                        elif key == 'active_minutes':
                            minutes.add(number)
                walk(item)
    walk(facts)
    allowed = {'%': percentages, '题': counts, '道题': counts, '天': days, '分': scores, '分钟': minutes}
    if any(word in text for word in ('差生', '全班排名', '落后于其他')):
        raise ValueError('invalid_interpretation')
    for value, unit in re.findall(r'(\d+(?:\.\d+)?)\s*(%|道?题|天|分钟|分)', text):
        if float(value) not in allowed[unit]:
            raise ValueError('invalid_interpretation')
