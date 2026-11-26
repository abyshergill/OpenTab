"""Column calculator: a small vectorised expression language.

Examples:  Weight / Hours^2     ln('My Col') + 3     if(Diameter > 10, 1, 0)     (X - mean(X)) / sd(X)
"""
from __future__ import annotations

import math

import numpy as np

from . import stats as S


class CalcError(Exception):
    pass


FUNCTIONS = ["sqrt(", "ln(", "log(", "exp(", "abs(", "round(", "mean(", "sd(", "sum(", "min(", "max(", "median(", "if(",
             "cumsum(", "lag(", "rank(", "zscore(", "row()"]


def _lex(src: str):
    out = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c.isspace():
            i += 1
            continue
        if c.isdigit() or (c == "." and i + 1 < n and src[i + 1].isdigit()):
            st = i
            while i < n and (src[i].isdigit() or src[i] == "."):
                i += 1
            if i < n and src[i] in "eE" and i + 1 < n and (src[i + 1].isdigit() or src[i + 1] in "+-"):
                i += 2
                while i < n and src[i].isdigit():
                    i += 1
            t = src[st:i]
            try:
                out.append(("num", float(t)))
            except ValueError:
                raise CalcError(f"Bad number “{t}”")
            continue
        if c.isalpha() or c == "_":
            st = i
            while i < n and (src[i].isalnum() or src[i] in "_."):
                i += 1
            out.append(("id", src[st:i]))
            continue
        if c in "'\"":
            q = c
            i += 1
            st = i
            while i < n and src[i] != q:
                i += 1
            if i >= n:
                raise CalcError("Unterminated quoted column name")
            out.append(("id", src[st:i]))
            i += 1
            continue
        two = src[i:i + 2]
        if two in ("<=", ">=", "==", "!=", "<>"):
            out.append(("op", "!=" if two == "<>" else two))
            i += 2
            continue
        if c in "+-*/^<>":
            out.append(("op", c))
        elif c == "=":
            out.append(("op", "=="))
        elif c == "(":
            out.append(("lp", None))
        elif c == ")":
            out.append(("rp", None))
        elif c == ",":
            out.append(("comma", None))
        else:
            raise CalcError(f"Unexpected character “{c}”")
        i += 1
    return out


def _clean(a):
    if np.isscalar(a):
        return [float(a)]
    return [float(v) for v in a if not math.isnan(v)]


def _tok_str(t):
    if t is None:
        return "end of expression"
    k, v = t
    return {"num": f"number {v}", "id": f"“{v}”", "op": f"“{v}”", "lp": "“(”", "rp": "“)”", "comma": "“,”"}[k]


class _Parser:
    def __init__(self, toks, ws, n):
        self.t, self.i, self.ws, self.n = toks, 0, ws, n

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def next(self):
        t = self.peek()
        self.i += 1
        return t

    def expr(self):
        l = self.add()
        t = self.peek()
        if t and t[0] == "op" and t[1] in ("<", ">", "<=", ">=", "==", "!="):
            self.next()
            r = self.add()
            o = t[1]
            with np.errstate(invalid="ignore"):
                if o == "<": v = np.less(l, r)
                elif o == ">": v = np.greater(l, r)
                elif o == "<=": v = np.less_equal(l, r)
                elif o == ">=": v = np.greater_equal(l, r)
                elif o == "==": v = np.abs(np.subtract(l, r)) < 1e-12
                else: v = np.abs(np.subtract(l, r)) >= 1e-12
            return np.asarray(v, dtype=float) if not np.isscalar(v) else float(v)
        return l

    def add(self):
        l = self.mul()
        while (t := self.peek()) and t[0] == "op" and t[1] in "+-":
            self.next()
            r = self.mul()
            l = np.add(l, r) if t[1] == "+" else np.subtract(l, r)
        return l

    def mul(self):
        l = self.unary()
        while (t := self.peek()) and t[0] == "op" and t[1] in "*/":
            self.next()
            r = self.unary()
            with np.errstate(divide="ignore", invalid="ignore"):
                l = np.multiply(l, r) if t[1] == "*" else np.divide(l, r)
        return l

    def unary(self):
        t = self.peek()
        if t == ("op", "-"):
            self.next()
            return np.negative(self.unary())
        if t == ("op", "+"):
            self.next()
            return self.unary()
        return self.pow()

    def pow(self):
        b = self.atom()
        if self.peek() == ("op", "^"):
            self.next()
            e = self.unary()  # right-associative
            with np.errstate(all="ignore"):
                r = np.power(np.asarray(b, dtype=float), np.asarray(e, dtype=float))
            return float(r) if r.ndim == 0 else r
        return b

    def args(self):
        a = []
        if self.peek() and self.peek()[0] == "rp":
            self.next()
            return a
        while True:
            a.append(self.expr())
            t = self.next()
            if t and t[0] == "comma":
                continue
            if t and t[0] == "rp":
                break
            raise CalcError("Expected “,” or “)” in function call")
        return a

    def atom(self):
        t = self.next()
        if t is None:
            raise CalcError("Unexpected end of expression")
        if t[0] == "num":
            return t[1]
        if t[0] == "lp":
            v = self.expr()
            if not (self.next() or ("", ""))[0] == "rp":
                raise CalcError("Missing closing parenthesis")
            return v
        if t[0] == "id":
            name = t[1]
            if self.peek() and self.peek()[0] == "lp":
                self.next()
                return self.call(name.lower(), self.args())
            low = name.lower()
            if low == "pi":
                return math.pi
            if low == "e" and self.ws.find("e") is None:
                return math.e
            c = self.ws.find(name)
            if c is None and low.startswith("c") and low[1:].isdigit():
                k = int(low[1:])
                if 1 <= k <= len(self.ws.cols):
                    c = k - 1
            if c is None:
                raise CalcError(f"Unknown column or function “{name}”")
            v = [math.nan if x is None else x for x in self.ws.num_opt(c)]
            v += [math.nan] * (self.n - len(v))
            arr = np.asarray(v[:self.n], dtype=float)
            if not self.ws.cols[c].numeric and np.all(np.isnan(arr)):
                raise CalcError(f"Column “{name}” is not numeric")
            return arr
        raise CalcError(f"Unexpected {_tok_str(t)}")

    def call(self, f, a):
        def one():
            if len(a) != 1:
                raise CalcError(f"{f}() takes 1 argument")
            return a[0]

        def agg(g):
            c = _clean(one())
            return g(c) if c else math.nan

        with np.errstate(all="ignore"):
            if f == "sqrt": return np.sqrt(one())
            if f == "abs": return np.abs(one())
            if f == "ln": return np.log(one())
            if f in ("log", "log10"): return np.log10(one())
            if f == "exp": return np.exp(one())
            if f == "sin": return np.sin(one())
            if f == "cos": return np.cos(one())
            if f == "tan": return np.tan(one())
            if f == "floor": return np.floor(one())
            if f == "ceil": return np.ceil(one())
            if f == "sign": return np.sign(one())
            if f in ("square", "sq"): return np.square(one())
            if f == "round":
                if len(a) == 2:
                    m = np.power(10.0, a[1])
                    return np.round(np.multiply(a[0], m)) / m
                return np.round(one())
            if f == "sum": return agg(lambda v: float(sum(v)))
            if f in ("mean", "avg"): return agg(S.mean)
            if f in ("sd", "stdev"): return agg(S.sd)
            if f == "median": return agg(S.median)
            if f == "min": return np.fmin(a[0], a[1]) if len(a) == 2 else agg(min)
            if f == "max": return np.fmax(a[0], a[1]) if len(a) == 2 else agg(max)
            if f in ("count", "n"): return agg(lambda v: float(len(v)))
            if f == "if":
                if len(a) != 3:
                    raise CalcError("if(condition, then, else) takes 3 arguments")
                cond = np.asarray(a[0], dtype=float)
                r = np.where(cond != 0, a[1], a[2])
                return float(r) if r.ndim == 0 else r.astype(float)
            if f in ("row", "index"):
                return np.arange(1, self.n + 1, dtype=float)
            if f in ("cum", "cumsum"):
                v = one()
                return v if np.isscalar(v) else np.cumsum(v)
            if f == "lag":
                if not a:
                    raise CalcError("lag(column, k) needs a column")
                v = a[0]
                if np.isscalar(v):
                    return v
                k = int(a[1]) if len(a) > 1 and np.isscalar(a[1]) else 1
                out = np.full(len(v), math.nan)
                if k < len(v):
                    out[k:] = v[:len(v) - k]
                return out
            if f == "rank":
                v = one()
                return v if np.isscalar(v) else np.asarray(S.ranks(list(v))[0])
            if f in ("zscore", "standardize"):
                v = one()
                if np.isscalar(v):
                    return v
                c = _clean(v)
                return (v - S.mean(c)) / S.sd(c)
            if f == "pnorm": return np.vectorize(S.norm_cdf)(one()) if not np.isscalar(one()) else S.norm_cdf(one())
            if f == "qnorm": return np.vectorize(S.norm_ppf)(one()) if not np.isscalar(one()) else S.norm_ppf(one())
        raise CalcError(f"Unknown function “{f}”")


def evaluate(expr: str, ws):
    toks = _lex(expr)
    if not toks:
        raise CalcError("Enter an expression.")
    n = max(ws.used_rows(), 1)
    p = _Parser(toks, ws, n)
    v = p.expr()
    if p.i < len(p.t):
        raise CalcError(f"Unexpected {_tok_str(p.t[p.i])} after expression")
    return v


def eval_column(expr: str, ws) -> list:
    """Evaluate and return a column (scalars are broadcast); NaN / ±inf become missing."""
    n = max(ws.used_rows(), 1)
    v = evaluate(expr, ws)
    if np.isscalar(v) or np.ndim(v) == 0:
        x = float(v)
        return [None if not math.isfinite(x) else x] * n
    return [None if not math.isfinite(x) else float(x) for x in v]
