"""Column calculator: a vectorised Minitab-style expression language.

Examples:
  Weight / Hours^2
  ln('My Col') + 3
  if(Diameter > 10, 1, 0)
  if(Machine = "Machine A", 1, 0)
  Diameter > 9.9 and Diameter < 10.1
"""
from __future__ import annotations

import math

import numpy as np

from . import stats as S


class CalcError(Exception):
    pass


FUNCTIONS = [
    "sqrt(", "ln(", "log(", "exp(", "abs(", "round(", "sin(", "cos(", "tan(",
    "floor(", "ceil(", "mean(", "sd(", "median(", "iqr(", "sum(", "min(", "max(",
    "count(", "if(", "cumsum(", "lag(", "diff(", "rank(", "zscore(", "pnorm(", "qnorm(", "row()",
]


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
            w = src[st:i]
            wl = w.lower()
            if wl in ("and", "or"):
                out.append(("logic", wl))
            else:
                out.append(("id", w))
            continue
        if c in "'\"":
            q = c
            i += 1
            st = i
            while i < n and src[i] != q:
                i += 1
            if i >= n:
                raise CalcError("Unterminated quoted string or column name")
            out.append(("str" if q == '"' else "id", src[st:i]))
            i += 1
            continue
        two = src[i:i + 2]
        if two in ("<=", ">=", "==", "!=", "<>"):
            out.append(("op", "!=" if two == "<>" else two))
            i += 2
            continue
        if two in ("&&", "||"):
            out.append(("logic", "and" if two == "&&" else "or"))
            i += 2
            continue
        if c in "&|":
            out.append(("logic", "and" if c == "&" else "or"))
        elif c in "+-*/^<>":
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
    if isinstance(a, np.ndarray) and a.dtype == object:
        raise CalcError("Numeric column expected")
    if np.isscalar(a):
        return [] if isinstance(a, str) or math.isnan(float(a)) else [float(a)]
    return [float(v) for v in a if not math.isnan(v)]


def _ensure_num(a):
    if isinstance(a, str) or (isinstance(a, np.ndarray) and a.dtype == object):
        raise CalcError("Cannot perform arithmetic on a text column or string")
    return a


def _tok_str(t):
    if t is None:
        return "end of expression"
    k, v = t
    return {
        "num": f"number {v}", "id": f"“{v}”", "str": f'"{v}"',
        "op": f"“{v}”", "logic": f"“{v}”", "lp": "“(”", "rp": "“)”", "comma": "“,”",
    }[k]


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
        l = self.cmp_expr()
        while (t := self.peek()) and t[0] == "logic":
            self.next()
            r = self.cmp_expr()
            la = np.asarray(_ensure_num(l), dtype=float)
            ra = np.asarray(_ensure_num(r), dtype=float)
            lb = np.isfinite(la) & (la != 0)
            rb = np.isfinite(ra) & (ra != 0)
            res = (lb & rb) if t[1] == "and" else (lb | rb)
            l = float(res) if res.ndim == 0 else res.astype(float)
        return l

    def cmp_expr(self):
        l = self.add()
        t = self.peek()
        if t and t[0] == "op" and t[1] in ("<", ">", "<=", ">=", "==", "!="):
            self.next()
            r = self.add()
            o = t[1]
            is_str = (
                isinstance(l, str) or isinstance(r, str)
                or (isinstance(l, np.ndarray) and l.dtype == object)
                or (isinstance(r, np.ndarray) and r.dtype == object)
            )
            if is_str:
                if o not in ("==", "!="):
                    raise CalcError("Text comparisons only support '=' and '!='")
                la = np.broadcast_to(np.asarray(l, dtype=object), (self.n,))
                ra = np.broadcast_to(np.asarray(r, dtype=object), (self.n,))
                eq = np.array([str(a).strip() == str(b).strip() for a, b in zip(la, ra)], dtype=float)
                return eq if o == "==" else 1.0 - eq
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
            l, r = _ensure_num(l), _ensure_num(r)
            l = np.add(l, r) if t[1] == "+" else np.subtract(l, r)
        return l

    def mul(self):
        l = self.unary()
        while (t := self.peek()) and t[0] == "op" and t[1] in "*/":
            self.next()
            r = self.unary()
            l, r = _ensure_num(l), _ensure_num(r)
            with np.errstate(divide="ignore", invalid="ignore"):
                l = np.multiply(l, r) if t[1] == "*" else np.divide(l, r)
        return l

    def unary(self):
        t = self.peek()
        if t == ("op", "-"):
            self.next()
            return np.negative(_ensure_num(self.unary()))
        if t == ("op", "+"):
            self.next()
            return _ensure_num(self.unary())
        return self.pow()

    def pow(self):
        b = self.atom()
        if self.peek() == ("op", "^"):
            self.next()
            e = self.unary()
            b, e = _ensure_num(b), _ensure_num(e)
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

    def _col_value(self, c: int):
        col = self.ws.cols[c]
        if not col.numeric:
            vals = [col.display(r) for r in range(self.n)]
            return np.asarray(vals, dtype=object)
        v = [math.nan if x is None else x for x in self.ws.num_opt(c)]
        if len(v) < self.n:
            v += [math.nan] * (self.n - len(v))
        return np.asarray(v[:self.n], dtype=float)

    def atom(self):
        t = self.next()
        if t is None:
            raise CalcError("Unexpected end of expression")
        if t[0] == "num":
            return t[1]
        if t[0] == "str":
            # Support double-quoted column names when not used as a literal comparison
            nxt = self.peek()
            is_cmp = nxt and nxt[0] == "op" and nxt[1] in ("==", "!=")
            c = self.ws.find(t[1])
            if c is not None and not is_cmp:
                return self._col_value(c)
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
            return self._col_value(c)
        raise CalcError(f"Unexpected {_tok_str(t)}")

    def call(self, f: str, a: list):
        def one():
            if len(a) != 1:
                raise CalcError(f"{f}() takes 1 argument")
            return _ensure_num(a[0])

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
                    m = np.power(10.0, _ensure_num(a[1]))
                    return np.round(np.multiply(_ensure_num(a[0]), m)) / m
                return np.round(one())
            if f == "sum": return agg(lambda v: float(sum(v)))
            if f in ("mean", "avg"): return agg(S.mean)
            if f in ("sd", "stdev"): return agg(S.sd)
            if f == "var": return agg(S.var)
            if f == "median": return agg(S.median)
            if f == "iqr": return agg(lambda v: S.describe(v).iqr)
            if f == "range": return agg(lambda v: max(v) - min(v))
            if f == "min": return np.fmin(_ensure_num(a[0]), _ensure_num(a[1])) if len(a) == 2 else agg(min)
            if f == "max": return np.fmax(_ensure_num(a[0]), _ensure_num(a[1])) if len(a) == 2 else agg(max)
            if f in ("count", "n"): return agg(lambda v: float(len(v)))
            if f == "if":
                if len(a) != 3:
                    raise CalcError("if(condition, then, else) takes 3 arguments")
                cond = np.asarray(_ensure_num(a[0]), dtype=float)
                hit = np.isfinite(cond) & (cond != 0)
                r = np.where(hit, _ensure_num(a[1]), _ensure_num(a[2]))
                return float(r) if r.ndim == 0 else r.astype(float)
            if f in ("row", "index"):
                return np.arange(1, self.n + 1, dtype=float)
            if f in ("cum", "cumsum"):
                v = one()
                if np.isscalar(v):
                    return v
                arr = np.asarray(v, dtype=float)
                cs = np.nancumsum(arr)
                cs[np.isnan(arr)] = math.nan
                return cs
            if f == "lag":
                if not a:
                    raise CalcError("lag(column, k) needs a column")
                v = _ensure_num(a[0])
                if np.isscalar(v):
                    return v
                k = int(a[1]) if len(a) > 1 and np.isscalar(a[1]) else 1
                out = np.full(len(v), math.nan)
                if 0 <= k < len(v):
                    out[k:] = v[:len(v) - k]
                return out
            if f == "lead":
                if not a:
                    raise CalcError("lead(column, k) needs a column")
                v = _ensure_num(a[0])
                if np.isscalar(v):
                    return v
                k = int(a[1]) if len(a) > 1 and np.isscalar(a[1]) else 1
                out = np.full(len(v), math.nan)
                if 0 <= k < len(v):
                    out[:len(v) - k] = v[k:]
                return out
            if f == "diff":
                v = _ensure_num(a[0]) if a else None
                if v is None:
                    raise CalcError("diff(column) needs a column")
                if np.isscalar(v):
                    return math.nan
                k = int(a[1]) if len(a) > 1 and np.isscalar(a[1]) else 1
                out = np.full(len(v), math.nan)
                if 0 < k < len(v):
                    out[k:] = v[k:] - v[:-k]
                return out
            if f == "rank":
                v = one()
                if np.isscalar(v):
                    return 1.0 if math.isfinite(float(v)) else math.nan
                arr = np.asarray(v, dtype=float)
                valid_idx = [idx for idx, val in enumerate(arr) if math.isfinite(val)]
                out = np.full(len(arr), math.nan)
                if valid_idx:
                    rks = S.ranks([float(arr[idx]) for idx in valid_idx])[0]
                    for idx, rk in zip(valid_idx, rks):
                        out[idx] = rk
                return out
            if f in ("zscore", "standardize"):
                v = one()
                if np.isscalar(v):
                    return v
                c = _clean(v)
                s = S.sd(c)
                return (v - S.mean(c)) / s if s > 0 else np.full(len(v), math.nan)
            if f == "pnorm":
                v = one()
                if np.isscalar(v):
                    return S.norm_cdf(float(v))
                return np.array([S.norm_cdf(float(x)) if math.isfinite(x) else math.nan for x in v], dtype=float)
            if f == "qnorm":
                v = one()
                if np.isscalar(v):
                    return S.norm_ppf(float(v))
                return np.array([S.norm_ppf(float(x)) if math.isfinite(x) else math.nan for x in v], dtype=float)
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
    if isinstance(v, str) or (isinstance(v, np.ndarray) and v.dtype == object):
        raise CalcError("Expression evaluated to text; use '=' or 'if(...)' to produce numbers")
    return v


def eval_column(expr: str, ws) -> list:
    """Evaluate and return a column (scalars are broadcast); NaN / ±inf become missing."""
    n = max(ws.used_rows(), 1)
    v = evaluate(expr, ws)
    if np.isscalar(v) or np.ndim(v) == 0:
        x = float(v)
        return [None if not math.isfinite(x) else x] * n
    return [None if not math.isfinite(x) else float(x) for x in v]


def eval_mask(expr: str, ws) -> list[bool]:
    """Evaluate a boolean condition row-by-row over used_rows() for Subset Worksheet."""
    n = ws.used_rows()
    if n == 0:
        return []
    vals = eval_column(expr, ws)[:n]
    return [bool(v is not None and v != 0.0) for v in vals]
