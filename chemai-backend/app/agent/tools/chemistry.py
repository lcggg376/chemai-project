"""29 §3.2: protect structures, normalize math arrows, wrap known formulas."""
import re

FORMULAS = '''H2O CO2 NaCl NaOH HCl Fe2O3 H2SO4 CuSO4 KMnO4 K2Cr2O7 Fe(OH)3
H2 O2 N2 Cl2 NH3 CH4 CO SO2 SO3 NO NO2 HNO3 H2CO3 H2SO3 H3PO4 H2S H2O2
Na2CO3 NaHCO3 CaCO3 CaO Ca(OH)2 MgO Mg(OH)2 Al2O3 Al(OH)3 FeO Fe3O4 FeCl2
FeCl3 CuO Cu2O Cu(OH)2 AgNO3 AgCl BaCl2 BaSO4 Na2SO4 KNO3 KCl KClO3 MnO2
NH4Cl NH4NO3 (NH4)2SO4 Na2O Na2O2 C2H5OH CH3COOH C6H6 C2H4 C2H2 C6H12O6'''.split()
BARE = re.compile(r'(?<![A-Za-z0-9_\\])(?:'+ '|'.join(re.escape(x) for x in sorted(FORMULAS, key=len, reverse=True))+r')(?![A-Za-z0-9_])')
PROTECTED = re.compile(r'```[\s\S]*?```|`[^`\n]*`|<smiles>[\s\S]*?</smiles>|SMILES\s*[:：]\s*[A-Za-z0-9@+*\-\[\]\(\)=#$\\/%.:]+', re.I)
MATH = re.compile(r'(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$|(?<!\\)\$[^$\n]*?(?<!\\)\$|\\\[[\s\S]*?\\\]|\\\([^\n]*?\\\)')
ARROWS = {'→': r'\rightarrow', '⇌': r'\rightleftharpoons', '↑': r'\uparrow', '↓': r'\downarrow'}


def normalize(text):
    def plain(part):
        chunks, pos = [], 0
        for m in MATH.finditer(part):
            chunks.append(BARE.sub(wrap, part[pos:m.start()]))
            math = m[0]
            for key, value in ARROWS.items():
                math = math.replace(key, value+' ')
            chunks.append(math)
            pos = m.end()
        chunks.append(BARE.sub(wrap, part[pos:]))
        return ''.join(chunks)

    chunks, pos = [], 0
    for m in PROTECTED.finditer(text):
        chunks.extend((plain(text[pos:m.start()]), m[0]))
        pos = m.end()
    chunks.append(plain(text[pos:]))
    return ''.join(chunks)


def wrap(match):
    return '$'+re.sub(r'\d+', lambda m: '_{'+m[0]+'}', match[0])+'$'


def normalize_question(data):
    data = dict(data)
    for key in ('content', 'analysis'):
        if isinstance(data.get(key), str):
            data[key] = normalize(data[key])
    # Choice answers must remain A/B/C/D.
    if data.get('question_type') != 'choice' and isinstance(data.get('answer'), str):
        data['answer'] = normalize(data['answer'])
    if isinstance(data.get('options'), list):
        data['options'] = [normalize(x) if isinstance(x, str) else x for x in data['options']]
    return data
