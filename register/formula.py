"""Calculated-number formulas written by the clinic owner, such as BMI:

    round({weight} / ({height} / 100) ^ 2, 1)

A small parser, never eval(). Allowed: numbers, earlier number questions in braces,
+ - * / ^, brackets, and round(x, digits), min(...), max(...), ln(x), exp(x), sqrt(x), abs(x).
× ÷ and − are accepted as * / and -.

register/static/visit-form.js has the same rules in JavaScript for the live screen;
tests/test_formula.py checks that both give the same answers. The server's answer is
the one saved.
"""
import math
import re

MAX_LENGTH = 300
MAX_DEPTH = 20
FUNCTIONS = {"round": (1, 2), "min": (1, 12), "max": (1, 12), "ln": (1, 1), "exp": (1, 1), "sqrt": (1, 1), "abs": (1, 1)}
_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?|\.\d+)|\{([^{}]{1,80})\}|([A-Za-z]+)|(.))", re.DOTALL)


class FormulaError(ValueError):
    pass


def round_half_away(value, digits=0):
    """Round 2.5 to 3 and -2.5 to -3, the way people round, identically in Python and JavaScript."""
    scale = 10 ** digits
    return math.copysign(math.floor(abs(value) * scale + 0.5) / scale, value)


def _tokens(text):
    text = text.replace("×", "*").replace("÷", "/").replace("−", "-")
    out, pos = [], 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            break
        pos = m.end()
        number, field, word, other = m.groups()
        if number is not None:
            out.append(("num", float(number)))
        elif field is not None:
            out.append(("field", field.strip()))
        elif word is not None:
            out.append(("word", word.lower()))
        elif other is not None and other.strip():
            if other not in "+-*/^(),":
                raise FormulaError(f"“{other}” cannot be used in a formula.")
            out.append(("op", other))
    return out


def parse(text):
    """Return (tree, field names in order of first use). Raise FormulaError with a plain message."""
    if not isinstance(text, str) or not text.strip():
        raise FormulaError("Write a formula.")
    if len(text) > MAX_LENGTH:
        raise FormulaError(f"A formula can be at most {MAX_LENGTH} characters.")
    tokens, at, fields = _tokens(text), [0], []

    def peek():
        return tokens[at[0]] if at[0] < len(tokens) else (None, None)

    def take(kind=None, value=None):
        tok = peek()
        if tok[0] is None or (kind and tok[0] != kind) or (value and tok[1] != value):
            return None
        at[0] += 1
        return tok

    def expression(depth):
        if depth > MAX_DEPTH:
            raise FormulaError("The formula has too many brackets inside brackets.")
        node = term(depth)
        while (tok := take("op", "+") or take("op", "-")):
            node = (tok[1], node, term(depth))
        return node

    def term(depth):
        node = power(depth)
        while (tok := take("op", "*") or take("op", "/")):
            node = (tok[1], node, power(depth))
        return node

    def power(depth):
        node = unary(depth)
        if take("op", "^"):
            node = ("^", node, power(depth + 1))  # 2 ^ 3 ^ 2 = 2 ^ 9
        return node

    def unary(depth):
        if take("op", "-"):
            return ("neg", unary(depth + 1))
        if take("op", "+"):
            return unary(depth + 1)
        return atom(depth)

    def atom(depth):
        tok = peek()
        if tok[0] == "num":
            at[0] += 1
            return ("num", tok[1])
        if tok[0] == "field":
            at[0] += 1
            if tok[1] not in fields:
                fields.append(tok[1])
            return ("field", tok[1])
        if tok[0] == "word":
            at[0] += 1
            name = tok[1]
            if name not in FUNCTIONS:
                raise FormulaError(f"“{name}” is not a formula word. Use round, min, max, ln, exp, sqrt or abs, "
                                   "and put question names in braces, like {Weight}.")
            if not take("op", "("):
                raise FormulaError(f"Put brackets after {name}, like {name}(…).")
            args = [expression(depth + 1)]
            while take("op", ","):
                args.append(expression(depth + 1))
            if not take("op", ")"):
                raise FormulaError(f"Close the bracket after {name}(….")
            low, high = FUNCTIONS[name]
            if not low <= len(args) <= high:
                raise FormulaError("round takes a number and, if you like, 0 to 4 decimals: round(x, 1)."
                                   if name == "round" else f"{name} takes {'one number' if high == 1 else 'one to twelve numbers'}.")
            if name == "round" and len(args) == 2 and not (args[1][0] == "num" and args[1][1] in (0, 1, 2, 3, 4)):
                raise FormulaError("Decimals in round must be a plain 0, 1, 2, 3 or 4.")
            return ("call", name, args)
        if take("op", "("):
            node = expression(depth + 1)
            if not take("op", ")"):
                raise FormulaError("A bracket is opened but not closed.")
            return node
        if tok[0] is None:
            raise FormulaError("The formula ends too early.")
        raise FormulaError(f"“{tok[1]}” is in the wrong place.")

    tree = expression(0)
    if peek()[0] is not None:
        tok = peek()
        raise FormulaError("A bracket is closed but never opened." if tok[1] == ")" else f"“{tok[1]}” is in the wrong place.")
    if not fields:
        raise FormulaError("Use at least one earlier number question, in braces, like {Weight}.")
    return tree, fields


def evaluate(tree, values):
    """values maps field name to a number or None. Blank input, division by zero, ln of 0 or a result too large
    to hold (exp of a big number) give None."""
    def run(node):
        kind = node[0]
        if kind == "num":
            return node[1]
        if kind == "field":
            value = values.get(node[1])
            if value is None:
                raise _Blank
            return value
        if kind == "neg":
            return -run(node[1])
        if kind == "call":
            args = [run(a) for a in node[2]]
            name = node[1]
            if name == "round":
                return round_half_away(args[0], int(args[1]) if len(args) == 2 else 0)
            if name in ("min", "max"):
                return (min if name == "min" else max)(args)
            if name == "abs":
                return abs(args[0])
            if name == "exp":
                return math.exp(args[0])  # too large: OverflowError, left blank below
            if name == "sqrt":
                if args[0] < 0:
                    raise _Blank
                return math.sqrt(args[0])
            if args[0] <= 0:
                raise _Blank
            return math.log(args[0])
        a, b = run(node[1]), run(node[2])
        if kind == "+":
            return a + b
        if kind == "-":
            return a - b
        if kind == "*":
            return a * b
        if kind == "/":
            if b == 0:
                raise _Blank
            return a / b
        if a == 0 and b < 0 or a < 0 and b != int(b):
            raise _Blank
        return a ** b
    try:
        result = run(tree)
    except (_Blank, OverflowError):
        return None
    return result if math.isfinite(result) else None


class _Blank(Exception):
    pass
