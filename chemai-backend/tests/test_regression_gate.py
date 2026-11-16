"""Gate failure modes use temporary reports, never the normal database."""
import importlib.util
import json
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    'regression_gate', Path(__file__).resolve().parents[2] / 'scripts/check_regression.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def baseline():
    return {'schema_version': 1, 'tests': {'suite::stable': 'passed', 'suite::real-provider': 'skipped'}}


def test_new_passes_and_resolved_optional_skips_are_allowed():
    result = gate.compare({'suite::stable': 'passed', 'suite::real-provider': 'passed',
                           'suite::new': 'passed'}, baseline())
    assert result['verdict'] == 'pass'
    assert result['new_tests'] == ['suite::new']
    assert result['resolved_skips'] == ['suite::real-provider']


@pytest.mark.parametrize('current,reason', [
    ({'suite::real-provider': 'skipped'}, 'missing'),
    ({'suite::stable': 'failed', 'suite::real-provider': 'skipped'}, 'failed'),
    ({'suite::stable': 'skipped', 'suite::real-provider': 'skipped'}, 'unexpected_skips'),
    ({'suite::stable': 'passed', 'suite::real-provider': 'skipped', 'suite::new': 'failed'}, 'failed'),
    ({'suite::stable': 'passed', 'suite::real-provider': 'skipped', 'suite::new': 'skipped'}, 'unexpected_skips'),
])
def test_regressions_block_the_gate(current, reason):
    result = gate.compare(current, baseline())
    assert result['verdict'] == 'fail'
    assert result[reason]


@pytest.mark.parametrize('xml', [
    '<testsuites/>', '<invalid',
    '<testsuite><testcase name="unnamed"/></testsuite>',
    '<testsuite><testcase classname="s" name="same"/><testcase classname="s" name="same"/></testsuite>',
])
def test_invalid_junit_is_rejected(tmp_path, xml):
    path = tmp_path / 'junit.xml'
    path.write_text(xml, encoding='utf-8')
    with pytest.raises((ValueError, gate.ET.ParseError)):
        gate.read_results(path)


def test_junit_error_and_xfail_are_not_successes(tmp_path):
    path = tmp_path / 'junit.xml'
    path.write_text('<testsuite><testcase classname="s" name="error"><error/></testcase>'
                    '<testcase classname="s" name="xfail"><skipped type="pytest.xfail"/></testcase>'
                    '<testcase classname="s" name="ok"/></testsuite>', encoding='utf-8')
    assert gate.read_results(path) == {'s::error': 'failed', 's::xfail': 'skipped', 's::ok': 'passed'}


@pytest.mark.parametrize('value', [{}, {'schema_version': 1, 'tests': {}},
                                    {'schema_version': 1, 'tests': {'s::bad': 'failed'}}])
def test_invalid_baseline_is_rejected(value):
    with pytest.raises(ValueError):
        gate.compare({'s::test': 'passed'}, value)


def test_cli_missing_report_fails_and_writes_failure_artifact(tmp_path):
    output = tmp_path / 'output/result.json'
    assert gate.main([str(tmp_path / 'missing.xml'), '--output', str(output)]) == 1
    assert json.loads(output.read_text(encoding='utf-8'))['verdict'] == 'fail'
