"""Worksheet commands shared by the desktop, macro recorder and plugin API (v1)."""
import ast
import csv
import io
from pathlib import Path

from . import calc
from .data import fmt_num, parse_number

MAX_BYTES = 1_000_000
MAX_STEPS = 2000
MAX_CELLS = 2_000_000


def read_small(path):
    with Path(path).open('rb') as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError('File exceeds the 1 MB automation limit.')
    return data


def column_ref(ws, index):
    name = ws.custom_col_name(index)
    if name and sum(c.name.casefold() == name.casefold() for c in ws.cols)==1:
        return name
    return index+1


def column_index(ws, ref):
    if type(ref) is int and 1 <= ref <= len(ws.cols):
        return ref - 1
    if isinstance(ref, str):
        found = [i for i, c in enumerate(ws.cols) if c.name.casefold() == ref.casefold()]
        if len(found) == 1:
            return found[0]
    raise ValueError(f'Missing or ambiguous column: {ref!r}')


def bounds(ws, rows, cols):
    if cols > 2048 or max(ws.rows, rows) * max(len(ws.cols), cols) > MAX_CELLS:
        raise ValueError('Worksheet exceeds the automation size limit.')


def headings(ws, start, names):
    # Compute the entire band first: swaps are valid, duplicate labels get suffixes.
    taken = {c.name.casefold() for i,c in enumerate(ws.cols) if not start <= i < start+len(names)}
    result = []
    for i, raw in enumerate(names, start):
        base = raw.strip() or f'C{i+1}'
        name = base
        n = 2
        while name.casefold() in taken:
            name = f'{base} ({n})'; n += 1
        result.append(name); taken.add(name.casefold())
    return result


class SheetAPI:
    def __init__(self, ws):
        self.ws = ws

    def set_cell(self, row, column, value):
        i = column_index(self.ws, column)
        if type(row) is not int or row < 1 or not isinstance(value, str):
            raise ValueError('Expected positive row and text value.')
        bounds(self.ws, row, i+1)
        self.ws.ensure_rows(row)
        self.ws.cols[i].set_str(row-1, value)

    def rename(self, column, name):
        i = column_index(self.ws, column)
        explicit = bool(name.strip())
        name = name.strip() or f'C{i+1}'
        if any(c.name.casefold() == name.casefold() for j,c in enumerate(self.ws.cols) if j != i):
            raise ValueError('That heading already exists.')
        self.ws.cols[i].name = name
        self.ws.cols[i].explicit_heading = explicit

    def sort(self, column, descending=False):
        if type(descending) is not bool:
            raise ValueError('Expected True or False.')
        self.ws.sort_by(column_index(self.ws, column), descending)

    def paste(self, row, column, text, with_headings=False):
        if type(row) is not int or row < 1 or type(with_headings) is not bool:
            raise ValueError('Invalid paste arguments.')
        start = column_index(self.ws, column)
        rows = list(csv.reader(io.StringIO(text, newline=''), delimiter='\t', strict=True))
        if not rows or not any(rows):
            raise ValueError('Nothing to paste.')
        width = max(map(len, rows))
        raw = rows.pop(0) if with_headings else []
        bounds(self.ws, row-1+len(rows), start+width)
        names = headings(self.ws, start, raw)
        self.ws.ensure_rows(row-1+len(rows))
        while len(self.ws.cols) < start+width:
            self.ws.add_col()
        for j, name in enumerate(names, start):
            self.ws.cols[j].name = name
            self.ws.cols[j].explicit_heading = bool(raw[j-start].strip())
        for i, cells in enumerate(rows, row-1):
            for j, value in enumerate(cells, start):
                self.ws.cols[j].set_str(i, value)

    def promote_headings(self):
        if not self.ws.used_rows():
            raise ValueError('The worksheet is empty.')
        # Preserve existing headings where the first cell is empty.
        names = headings(self.ws, 0, [c.display(0) or c.name for c in self.ws.cols])
        for col, name in zip(self.ws.cols, names):
            col.explicit_heading = bool(col.display(0)) or col.explicit_heading
            col.name = name
        self.ws.delete_row(0)
        # A heading pasted as data turns the entire column into text. Recover
        # numeric eligibility only if each remaining display value is unchanged.
        for col in self.ws.cols:
            if col.numeric:
                continue
            cells = [v for v in col.values if v != '']
            if cells and all(parse_number(v) is not None and fmt_num(parse_number(v)) == v for v in cells):
                col.to_numeric()

    def calculate(self, target, expression):
        if not isinstance(target,str) or not target.strip() or not isinstance(expression,str) or len(expression)>4096:
            raise ValueError('Expected a target column and a calculator expression (up to 4096 characters).')
        values = calc.eval_column(expression,self.ws)
        bounds(self.ws,len(values)+20,len(self.ws.cols)+(self.ws.find(target) is None))
        self.ws.set_column(target,True,values)

    def fill_down(self, column, first, last):
        i = column_index(self.ws, column)
        if type(first) is not int or type(last) is not int or not 1 <= first <= last <= self.ws.rows:
            raise ValueError('Fill range outside worksheet.')
        col = self.ws.cols[i]
        col.values[first:last] = [col.values[first-1]] * (last-first)


COMMANDS = {k: getattr(SheetAPI,k) for k in ('set_cell','rename','sort','paste','promote_headings','fill_down','calculate')}


def script(steps):
    lines = ['def run(sheet):']
    for name,args in steps:
        lines.append('    sheet.' + name + '(' + ', '.join(map(repr,args)) + ')')
    return '\n'.join(lines + ([] if steps else ['    pass'])) + '\n'


def parse_script(source):
    if len(source) > MAX_BYTES:
        raise ValueError('Macro too large.')
    tree = ast.parse(source)
    fn = tree.body[0] if len(tree.body) == 1 else None
    if not isinstance(fn, ast.FunctionDef) or fn.name != 'run' or ast.unparse(fn.args) != 'sheet' or fn.decorator_list or fn.returns or len(fn.body)>MAX_STEPS:
        raise ValueError('Expected def run(sheet) with up to 2000 worksheet commands.')
    result = []
    for node in fn.body:
        if isinstance(node, ast.Pass): continue
        c = node.value if isinstance(node,ast.Expr) else None
        if not (isinstance(c,ast.Call) and isinstance(c.func,ast.Attribute) and isinstance(c.func.value,ast.Name) and c.func.value.id=='sheet' and c.func.attr in COMMANDS and not c.keywords and all(isinstance(a,ast.Constant) and type(a.value) in (str,int,bool) for a in c.args)):
            raise ValueError(f'Unsupported command on line {node.lineno}.')
        result.append((c.func.attr, tuple(a.value for a in c.args)))
    return result


def replay(ws, steps):
    staged = ws.clone()
    api = SheetAPI(staged)
    work = 0
    for n,(name,args) in enumerate(steps,1):
        try:
            work += staged.rows * len(staged.cols) if name in ('sort','promote_headings','calculate') else 1
            if work > 20*MAX_CELLS: raise ValueError('Macro work limit exceeded.')
            COMMANDS[name](api,*args)
        except Exception as e:
            raise ValueError(f'Step {n} ({name}): {e}') from e
    return staged
