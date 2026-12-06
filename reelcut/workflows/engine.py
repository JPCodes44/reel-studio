"""Workflow prompt cards: a TOML definition (the card's fields) plus a template, filled live.

Template syntax, deliberately tiny:
  {{name}}                            the field's value (text trimmed; numbers printed like JavaScript)
  {{name.text}} / {{name.label}}      an attribute of the chosen option of a select field
  {{#if name}}A{{else}}B{{/if}}       A when the value is non-empty (a select: its option id is non-empty)
  {{#eq name "id"}}A{{else}}B{{/eq}}  A when the value (a select: its option id) equals "id"
Blocks nest; {{else}} is optional. [computed] entries are arithmetic over number fields:
numbers, names, + - * / ( ) and round() (JavaScript's Math.round: halves go up).
"""

from __future__ import annotations

import ast
import math
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class WorkflowError(ValueError):
    pass


@dataclass(frozen=True)
class Option:
    id: str
    label: str
    text: str = ""


@dataclass(frozen=True)
class Field:
    id: str
    label: str
    kind: str = "text"  # text | textarea | select | multi | number
    default: Any = ""
    placeholder: str = ""
    options: tuple[Option, ...] = ()
    min: float | None = None
    max: float | None = None


@dataclass(frozen=True)
class Workflow:
    id: str
    title: str
    description: str
    fields: tuple[Field, ...]
    template: str = ""
    computed: dict[str, str] = field(default_factory=dict)
    builder: str = "template"  # "template", or the name of a Python builder (blockframe)
    order: int = 100

    def field(self, field_id: str) -> Field:
        for f in self.fields:
            if f.id == field_id:
                return f
        raise WorkflowError(f"{self.id} has no field {field_id!r}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "description": self.description, "builder": self.builder,
            "fields": [{"id": f.id, "label": f.label, "kind": f.kind, "default": f.default,
                        "placeholder": f.placeholder, "min": f.min, "max": f.max,
                        "options": [{"id": o.id, "label": o.label} for o in f.options]} for f in self.fields],
        }


KINDS = ("text", "textarea", "select", "multi", "number")


def _field(data: dict[str, Any], where: str) -> Field:
    kind = data.get("kind", "text")
    if kind not in KINDS:
        raise WorkflowError(f"{where}: kind must be one of {', '.join(KINDS)}")
    options = tuple(Option(str(o["id"]), str(o["label"]), str(o.get("text", ""))) for o in data.get("options", []))
    if kind == "select" and not options:
        raise WorkflowError(f"{where}: a select needs options")
    return Field(id=str(data["id"]), label=str(data.get("label", data["id"])), kind=kind,
                 default=data.get("default", ""), placeholder=str(data.get("placeholder", "")), options=options,
                 min=data.get("min"), max=data.get("max"))


def load(path: Path) -> Workflow:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        fields = tuple(_field(f, f"{path.name} field {i}") for i, f in enumerate(data.get("fields", [])))
        template = ""
        if data.get("template"):
            template = (path.parent / data["template"]).read_text(encoding="utf-8")
            template = template[:-1] if template.endswith("\n") else template  # editors add one; the prompt has none
        wf = Workflow(id=str(data["id"]), title=str(data["title"]), description=str(data.get("description", "")),
                      fields=fields, template=template, computed=dict(data.get("computed", {})),
                      builder=str(data.get("builder", "template")), order=int(data.get("order", 100)))
    except (OSError, KeyError, TypeError, ValueError, tomllib.TOMLDecodeError) as e:
        raise WorkflowError(f"{path.name}: {e}") from None
    if wf.builder == "template":
        parse(wf.template)  # a broken template fails at load, not when the card is used
    return wf


def load_all(folder: Path) -> list[Workflow]:
    return sorted((load(p) for p in sorted(folder.glob("*.toml"))), key=lambda w: (w.order, w.id))


# ── values ──

_INT = re.compile(r"^\s*([+-]?\d+)")


def clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def pick(options: tuple[Option, ...], option_id: str) -> Option:
    """The option with this id, else the first one (like the old app's pick())."""
    for o in options:
        if o.id == option_id:
            return o
    return options[0]


def number(f: Field, raw: Any) -> int:
    """parseInt semantics: leading digits count; anything out of [min, max] falls back to the default."""
    m = _INT.match(clean(raw))
    if m:
        n = int(m.group(1))
        if (f.min is None or n >= f.min) and (f.max is None or n <= f.max):
            return n
    return int(f.default)


def ids(raw: Any) -> list[str]:
    items = raw if isinstance(raw, list) else clean(raw).split(",")
    return [s for s in (clean(x) for x in items) if s]


def values(wf: Workflow, raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in wf.fields:
        given = raw.get(f.id, f.default)
        if f.kind == "number":
            out[f.id] = number(f, given)
        elif f.kind == "select":
            out[f.id] = pick(f.options, clean(given))
        elif f.kind == "multi":
            out[f.id] = ids(given)
        else:
            out[f.id] = clean(given)
    for name, expr in wf.computed.items():
        out[name] = evaluate(expr, out)
    return out


# ── computed numbers ──


def js_round(x: float) -> int:
    return math.floor(x + 0.5)


def evaluate(expr: str, scope: dict[str, Any]) -> float:
    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.Name):
            value = scope.get(node.id)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise WorkflowError(f"{expr!r}: {node.id} is not a number field")
            return value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if b == 0:
                raise WorkflowError(f"{expr!r}: division by zero")
            return a / b
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "round"
                and len(node.args) == 1 and not node.keywords):
            return js_round(ev(node.args[0]))
        raise WorkflowError(f"{expr!r}: only numbers, number fields, + - * / and round() are allowed")

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise WorkflowError(f"{expr!r}: {e.msg}") from None
    return ev(tree)


def js_str(value: Any) -> str:
    """How JavaScript prints a value: 60 not 60.0, 2.5 as 2.5."""
    if isinstance(value, Option):
        return value.label
    if isinstance(value, list):
        return ",".join(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


# ── templates ──

_TAG = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
_OPEN = re.compile(r'^#(if|eq)\s+([A-Za-z_][\w.]*)(?:\s+"([^"]*)")?$')
_VAR = re.compile(r"^([A-Za-z_]\w*)(?:\.(id|label|text))?$")


@dataclass
class _Block:
    kind: str  # "if" | "eq"
    name: str
    arg: str | None
    yes: list[Any] = field(default_factory=list)
    no: list[Any] = field(default_factory=list)


def parse(template: str) -> list[Any]:
    """Text and {{name}} tags become a list of str / ("var", name, attr) / _Block."""
    root: list[Any] = []
    stack: list[tuple[_Block, bool]] = []  # (block, in_else)

    def target() -> list[Any]:
        if not stack:
            return root
        block, in_else = stack[-1]
        return block.no if in_else else block.yes

    pos = 0
    for m in _TAG.finditer(template):
        if m.start() > pos:
            target().append(template[pos:m.start()])
        pos = m.end()
        tag = m.group(1).strip()
        opened = _OPEN.match(tag)
        if opened:
            kind, name, arg = opened.groups()
            if kind == "eq" and arg is None:
                raise WorkflowError(f'{{{{#eq {name}}}}} needs a quoted value, like {{{{#eq {name} "id"}}}}')
            block = _Block(kind, name, arg)
            target().append(block)
            stack.append((block, False))
        elif tag == "else":
            if not stack or stack[-1][1]:
                raise WorkflowError("{{else}} without an open block")
            stack[-1] = (stack[-1][0], True)
        elif tag in ("/if", "/eq"):
            if not stack or stack[-1][0].kind != tag[1:]:
                raise WorkflowError(f"{{{{{tag}}}}} doesn't close the open block")
            stack.pop()
        elif _VAR.match(tag):
            name, attr = _VAR.match(tag).groups()
            target().append(("var", name, attr))
        else:
            raise WorkflowError(f"unknown template tag {{{{{tag}}}}}")
    if pos < len(template):
        target().append(template[pos:])
    if stack:
        raise WorkflowError(f"{{{{#{stack[-1][0].kind} {stack[-1][0].name}}}}} is never closed")
    return root


def _lookup(scope: dict[str, Any], name: str) -> Any:
    if name not in scope:
        raise WorkflowError(f"the template uses {name!r}, which is not a field")
    return scope[name]


def _render(nodes: list[Any], scope: dict[str, Any]) -> str:
    out: list[str] = []
    for node in nodes:
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, tuple):
            _, name, attr = node
            value = _lookup(scope, name)
            if attr:
                if not isinstance(value, Option):
                    raise WorkflowError(f"{name}.{attr}: {name} is not a select field")
                out.append(getattr(value, attr))
            else:
                out.append(js_str(value))
        else:
            value = _lookup(scope, node.name)
            key = value.id if isinstance(value, Option) else value
            hit = bool(key) if node.kind == "if" else js_str(key) == node.arg
            out.append(_render(node.yes if hit else node.no, scope))
    return "".join(out)


def fill(wf: Workflow, raw: dict[str, Any]) -> str:
    return _render(parse(wf.template), values(wf, raw))
