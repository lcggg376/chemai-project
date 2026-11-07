"""Conservative four-dimension rule audit, with explicit coverage limits."""
import re
from collections import Counter
from time import perf_counter

ELEMENTS = set("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og".split())


def atoms(formula):
    tokens = re.findall(r"[A-Z][a-z]?|\d+|[()]", formula)
    if "".join(tokens) != formula or not tokens:
        raise ValueError("不支持的化学式")
    stack = [Counter()]
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == "(":
            stack.append(Counter())
            i += 1
            continue
        if token == ")":
            if len(stack) == 1:
                raise ValueError("括号不匹配")
            group = stack.pop()
        elif token in ELEMENTS:
            group = Counter({token: 1})
        else:
            raise ValueError("元素或下标不规范")
        i += 1
        multiplier = int(tokens[i]) if i < len(tokens) and tokens[i].isdigit() else 1
        if not 1 <= multiplier <= 10000:
            raise ValueError("下标超出范围")
        if i < len(tokens) and tokens[i].isdigit():
            i += 1
        stack[-1].update({key: value * multiplier for key, value in group.items()})
    if len(stack) != 1:
        raise ValueError("括号不匹配")
    return stack[0]


def side(text):
    total = Counter()
    for species in text.split("+"):
        match = re.fullmatch(r"(\d*)([A-Z][A-Za-z0-9()]*)", species.strip())
        if not match:
            raise ValueError("离子或复杂结构待人工复核")
        coefficient = int(match[1] or 1)
        if not 1 <= coefficient <= 10000:
            raise ValueError("系数超出范围")
        total.update({key: value * coefficient for key, value in atoms(match[2]).items()})
    return total


# Keep each equation's context independent. Never select a balanced-looking substring.
ARROW = re.compile(r'\\xrightarrow\{[^{}]*\}|\\(?:rightarrow|rightleftharpoons|longrightarrow)|<=>|->|→|⇌|=')

def equation_parts(segment):
    normalized = segment.strip().replace('$', '')
    normalized = normalized.translate(str.maketrans('₀₁₂₃₄₅₆₇₈₉', '0123456789'))
    normalized = re.sub(r'\\(?:ce|mathrm)\{(.*)\}', r'\1', normalized)
    normalized = re.sub(r'_\{(\d+)\}|_(\d+)', lambda m: m[1] or m[2], normalized)
    normalized = re.sub(r'\\(?:uparrow|downarrow)', '', normalized).replace('↑','').replace('↓','')
    arrows = list(ARROW.finditer(normalized))
    if len(arrows) != 1:
        raise ValueError('多步或复杂表达式需人工复核')
    arrow = arrows[0]
    left, right = normalized[:arrow.start()], normalized[arrow.end():]
    # Strip surrounding Chinese prose only; preserve all chemical tokens and operators.
    left = re.sub(r'^[^A-Za-z0-9\\]*', '', left).strip()
    right = re.split(r'[\u4e00-\u9fff]', right, maxsplit=1)[0].strip()
    right = right.rstrip('：:')
    if 'xrightarrow' in arrow[0] or re.search(r'\^|[⁺⁻]|\\|\[|\]', left + right):
        raise ValueError('离子电荷或条件表达式需人工复核')
    return left, right


def audit_question(content, analysis=''):
    start = perf_counter()
    # Incorrect distractors must not block a question about identifying incorrect reactions.
    report = {key: {'status':'warning', 'detail':detail} for key, detail in {
        'coefficient':'未识别到可完整解析的分子方程式；请人工核对',
        'condition':'规则覆盖有限，请人工核对温度、催化剂及浓度条件',
        'product':'产物检查仅覆盖常见不稳定物质，需人工核对反应路径和物态',
        'structure':'请人工核对分子结构、离子电荷和化学式格式',
    }.items()}
    segments = re.split(r'[\n；;。！？!?，,]', content + '\n' + analysis)
    checked, unknown, errors, conditions, products = 0, 0, [], [], []
    for segment in segments:
        if not ARROW.search(segment):
            continue
        try:
            left, right = equation_parts(segment)
            a, b = side(left), side(right)
            checked += 1
            if a != b:
                errors.append(f'{left} → {right}：' + '；'.join(
                    f'{e} 左{a[e]}/右{b[e]}' for e in sorted(a.keys() | b.keys()) if a[e] != b[e]))
        except ValueError:
            unknown += 1
            # Product/condition hints do not certify parsing or balancing.
            try:
                left, right = equation_parts(segment)
            except ValueError:
                continue
        reactants = set(re.findall(r'[A-Z][A-Za-z0-9()]*', left))
        if 'O2' in reactants and reactants.intersection({'CH4','C2H5OH','Fe','H2','S','P'}) and '点燃' not in segment:
            conditions.append(f'{left}：可能缺少点燃条件')
        if reactants.intersection({'H2O2','KClO3'}) and not any(s in segment for s in ('催化','MnO','加热')):
            conditions.append(f'{left}：请核对催化剂或加热条件')
        product_species = {re.sub(r'^\d+', '', s.strip()) for s in right.split('+')}
        unstable = product_species.intersection({'H2CO3','H2SO3','NH4OH'})
        if unstable:
            products.append('发现常见不稳定产物 ' + '、'.join(sorted(unstable)) + '，请核对是否应分解')
    if errors:
        report['coefficient'] = {'status':'blocked', 'detail':'\n'.join(errors)}
    elif checked and not unknown:
        report['coefficient'] = {'status':'passed', 'detail':f'已完整解析并校验 {checked} 个分子方程式，元素原子数守恒'}
    elif unknown:
        report['coefficient']['detail'] = f'已解析 {checked} 条，另有 {unknown} 条无法完整解析；离子电荷、条件或复杂结构需人工复核'
    if checked and not unknown:
        report['structure'] = {'status':'passed', 'detail':'已解析式的元素符号、括号及下标格式有效；未验证空间结构或离子电荷'}
    if conditions:
        report['condition']['detail'] = '\n'.join(conditions) + '\n其他反应条件仍需人工复核'
    if products:
        report['product']['detail'] = '\n'.join(products) + '\n其他产物语义仍需人工复核'
    report['overall'] = 'blocked' if errors else 'warning'
    report['duration_ms'] = round((perf_counter()-start)*1000,2)
    return report
