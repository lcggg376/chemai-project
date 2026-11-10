"""Bounded exact neutral-molecule balancing. This does not prove reaction feasibility."""
import re
from fractions import Fraction
from functools import reduce
from math import gcd, lcm
from ..audit import atoms, equation_parts, side, audit_question


def balance(equation):
    try:
        if len(equation) > 500 or re.search(r'[\u4e00-\u9fff]', equation):
            raise ValueError('请只提供完整方程式，条件另行核对')
        left, right = equation_parts(equation)
        parts = [left.split('+'), right.split('+')]
        species = []
        for group in parts:
            for value in group:
                value = value.strip()
                if not re.fullmatch(r'\d*[A-Z][A-Za-z0-9()]*', value) or len(value) > 100:
                    raise ValueError('离子/复杂结构或缺失物质需人工核对')
                species.append(re.sub(r'^\d+', '', value))
        if not 2 <= len(species) <= 20 or len(set(species)) != len(species):
            raise ValueError('物质重复或规模超限')
        counts = [atoms(s) for s in species]
        if any(not c or max(c.values()) > 10**8 for c in counts):
            raise ValueError('分子式规模超限')
        elements = sorted(set().union(*(c.keys() for c in counts)))
        if len(elements) > 20:
            raise ValueError('元素规模超限')
        nleft, n = len(parts[0]), len(species)
        matrix = [[Fraction(c.get(e, 0)*(1 if i < nleft else -1)) for i, c in enumerate(counts)] for e in elements]
        pivots, row = [], 0
        for col in range(n):
            found = next((i for i in range(row, len(matrix)) if matrix[i][col]), None)
            if found is None:
                continue
            matrix[row], matrix[found] = matrix[found], matrix[row]
            divisor = matrix[row][col]
            matrix[row] = [x/divisor for x in matrix[row]]
            for i in range(len(matrix)):
                if i != row:
                    factor = matrix[i][col]
                    matrix[i] = [x-factor*y for x, y in zip(matrix[i], matrix[row])]
            pivots.append(col); row += 1
            if row == len(matrix):
                break
        free = [j for j in range(n) if j not in pivots]
        if len(free) != 1:
            raise ValueError('无解或不止一个独立解，请补充约束')
        vector = [Fraction(0) for _ in species]; vector[free[0]] = 1
        for i, pivot in reversed(list(enumerate(pivots))):
            vector[pivot] = -sum(matrix[i][j]*vector[j] for j in range(pivot+1, n))
        scale = lcm(*(x.denominator for x in vector))
        coefficients = [int(x*scale) for x in vector]
        if all(x < 0 for x in coefficients):
            coefficients = [-x for x in coefficients]
        if any(x <= 0 for x in coefficients):
            raise ValueError('不能得到所有物质均参与的正整数配平')
        factor = reduce(gcd, coefficients)
        coefficients = [x//factor for x in coefficients]
        if max(coefficients) > 10000:
            raise ValueError('系数超出验证范围')
        text = [(str(k) if k != 1 else '')+s for k, s in zip(coefficients, species)]
        balanced = ' + '.join(text[:nleft])+' → '+' + '.join(text[nleft:])
        lhs, rhs = side('+'.join(text[:nleft])), side('+'.join(text[nleft:]))
        if lhs != rhs:
            raise ValueError('守恒校验失败')
        return {'coefficients': coefficients, 'balanced_equation': balanced,
                'atom_counts': {'left': dict(lhs), 'right': dict(rhs)}, 'audit': audit_question(balanced)}
    except (ValueError, OverflowError, RecursionError) as exc:
        return {'state': 'insufficient_evidence', 'warnings': [str(exc)]}
