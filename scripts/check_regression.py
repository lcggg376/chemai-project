"""Compare pytest JUnit results with an explicitly reviewed deterministic baseline."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET


def read_results(path):
    results = {}
    root = ET.parse(path).getroot()
    for case in root.iter('testcase'):
        identity = case.get('classname', '') + '::' + case.get('name', '')
        if not case.get('classname') or not case.get('name') or identity in results:
            raise ValueError('JUnit contains unnamed or duplicate tests')
        status = ('failed' if case.find('failure') is not None or case.find('error') is not None
                  else 'skipped' if case.find('skipped') is not None else 'passed')
        results[identity] = status
    if not results:
        raise ValueError('JUnit contains no tests')
    return results


def compare(current, baseline):
    if baseline.get('schema_version') != 1 or not isinstance(baseline.get('tests'), dict) or not baseline['tests']:
        raise ValueError('Invalid or empty regression baseline')
    expected = baseline['tests']
    if any(status not in {'passed', 'skipped'} for status in expected.values()):
        raise ValueError('Baseline may contain only reviewed passes and skips')
    if any(status not in {'passed', 'skipped', 'failed'} for status in current.values()):
        raise ValueError('Invalid current test status')
    missing = sorted(expected.keys() - current.keys())
    failed = sorted(key for key, status in current.items() if status == 'failed')
    unexpected_skips = sorted(key for key, status in current.items()
                              if status == 'skipped' and expected.get(key) != 'skipped')
    return {
        'verdict': 'fail' if missing or failed or unexpected_skips else 'pass',
        'passed': sum(status == 'passed' for status in current.values()),
        'skipped': sum(status == 'skipped' for status in current.values()),
        'missing': missing, 'failed': failed, 'unexpected_skips': unexpected_skips,
        'new_tests': sorted(current.keys() - expected.keys()),
        'resolved_skips': sorted(key for key, status in expected.items()
                                 if status == 'skipped' and current.get(key) == 'passed'),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('junit', type=Path)
    parser.add_argument('--baseline', type=Path, default=Path(__file__).resolve().parent / 'baselines/pytest.json')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare(read_results(args.junit), json.loads(args.baseline.read_text(encoding='utf-8')))
    except (OSError, ValueError, ET.ParseError) as exc:
        result = {'verdict': 'fail', 'error': str(exc)}
    content = json.dumps(result, ensure_ascii=False, indent=2)
    print(content)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content + '\n', encoding='utf-8')
    return 0 if result['verdict'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
