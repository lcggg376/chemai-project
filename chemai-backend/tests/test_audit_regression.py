import pytest
from app.audit import audit_question

@pytest.mark.parametrize('text', [
    'H2 + O2 -> H2O；另有 $Fe^{3+}$',
    '$Fe^{3+} + e^- -> Fe^{2+}$；H2 + O2 -> H2O',
    '$H_2 + O_2 \\rightarrow H_2O$；$Fe^{3+}$',
])
def test_independent_error_stays_blocked(text):
    r=audit_question(text)
    assert r['coefficient']['status']=='blocked'
    assert r['overall']=='blocked'

@pytest.mark.parametrize('text', [
    '2H2 + O2 -> 2H2O + X?',
    '2H2 + O2 -> 2H2O +',
    '2H2 + O2 -> 2H2O；$Fe^{3+} + e^- -> Fe^{2+}$',
    r'$H_2 + O_2 \\xrightarrow{点燃} H_2O$',
    'Ca(OH2 + HCl -> CaCl2 + H2O',
])
def test_no_partial_pass(text):
    assert audit_question(text)['coefficient']['status']=='warning'

def test_condition_scoped_to_reaction():
    r=audit_question('点燃：2H2 + O2 -> 2H2O；CH4 + 2O2 -> CO2 + 2H2O')
    assert '点燃' in r['condition']['detail']

@pytest.mark.parametrize('substance', ['H2CO3','H2SO3','NH4OH'])
def test_unstable_only_product(substance):
    assert '发现常见不稳定产物' in audit_question('A -> '+substance)['product']['detail']
    assert '发现常见不稳定产物' not in audit_question(substance+' -> A')['product']['detail']

def test_report_contract_and_coverage():
    from app.json_schemas import AuditReport
    for text,expected in [('没有方程式','warning'),('2H2 + O2 -> 2H2O','warning'),('H2 + O2 -> H2O','blocked')]:
        r=audit_question(text)
        AuditReport.model_validate(r)
        assert r['overall']==expected
        assert r['duration_ms']>=0
        assert r['condition']['status']=='warning' and r['product']['status']=='warning'
        assert all(r[k]['detail'] for k in ('coefficient','condition','product','structure'))

@pytest.mark.parametrize('equation',['2H2O2 -> 2H2O + O2','2KClO3 -> 2KCl + 3O2'])
def test_decomposition_condition(equation):
    assert '催化剂或加热' in audit_question(equation)['condition']['detail']
    assert '可能缺少' not in audit_question('加热：'+equation)['condition']['detail']

def test_structure_parser_boundaries():
    from app.audit import atoms
    for formula in ['Xx2','Ca(OH2','H0','h2O']:
        with pytest.raises(ValueError):atoms(formula)
