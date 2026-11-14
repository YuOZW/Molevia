from __future__ import annotations

"""Static GUI refactor checks for Molevia.

This helper complements ``static_name_check.py``.  It focuses on mistakes that
are common after Qt GUI refactors: connecting a signal to ``self.some_handler``
when the handler no longer exists on the class or any local mixin, and exposing
names through ``__all__`` that are no longer defined by the module.

It is intentionally stdlib-only and source-based so it can run in environments
without PySide6 or VTK.
"""

import ast
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

CONNECT_RE = re.compile(r"\.connect\(\s*self\.([A-Za-z_][A-Za-z0-9_]*)\s*\)")
QT_BASE_METHODS = {
    "accept",
    "reject",
    "close",
    "deleteLater",
    "update",
    "repaint",
    "show",
    "hide",
    "raise_",
    "lower",
    "setFocus",
}
SKIP_DIRS = {"__pycache__", ".pytest_cache", "build", "dist", ".venv"}


@dataclass
class ClassInfo:
    module: str
    name: str
    bases: list[str]
    methods: set[str] = field(default_factory=set)
    attributes: set[str] = field(default_factory=set)


@dataclass
class ModuleInfo:
    module: str
    path: Path
    classes: dict[str, ClassInfo] = field(default_factory=dict)
    module_names: set[str] = field(default_factory=set)
    imports: dict[str, str] = field(default_factory=dict)
    all_names: list[tuple[str, int]] = field(default_factory=list)


def module_name_for_path(root: Path, path: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    return ".".join(rel.parts)


def iter_python_files(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*.py")
        if not any(part in SKIP_DIRS for part in path.parts)
    )


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="cp932")


def _literal_string_list(node: ast.AST) -> list[str] | None:
    if not isinstance(node, (ast.List, ast.Tuple)):
        return None
    values: list[str] = []
    for elt in node.elts:
        if not isinstance(elt, ast.Constant) or not isinstance(elt.value, str):
            return None
        values.append(elt.value)
    return values


class ModuleCollector(ast.NodeVisitor):
    def __init__(self, module: str, path: Path) -> None:
        self.info = ModuleInfo(module=module, path=path)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            local = alias.asname or alias.name.split(".")[0]
            self.info.module_names.add(local)
            self.info.imports[local] = alias.name

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module is None:
            return
        base_module = node.module
        for alias in node.names:
            if alias.name == "*":
                continue
            local = alias.asname or alias.name
            self.info.module_names.add(local)
            self.info.imports[local] = f"{base_module}.{alias.name}"

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.info.module_names.add(target.id)
                if target.id == "__all__":
                    values = _literal_string_list(node.value)
                    if values is not None:
                        self.info.all_names = [(value, node.lineno) for value in values]
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.target, ast.Name):
            self.info.module_names.add(node.target.id)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.info.module_names.add(node.name)
        # Do not descend into module-level functions when collecting classes.

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        bases: list[str] = []
        for base in node.bases:
            if isinstance(base, ast.Name):
                bases.append(base.id)
            elif isinstance(base, ast.Attribute):
                parts: list[str] = []
                cur: ast.AST = base
                while isinstance(cur, ast.Attribute):
                    parts.append(cur.attr)
                    cur = cur.value
                if isinstance(cur, ast.Name):
                    parts.append(cur.id)
                bases.append(".".join(reversed(parts)))
        methods = {
            stmt.name
            for stmt in node.body
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        attributes: set[str] = set()
        for stmt in node.body:
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        attributes.add(target.id)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                attributes.add(stmt.target.id)
        self.info.classes[node.name] = ClassInfo(
            module=self.info.module,
            name=node.name,
            bases=bases,
            methods=methods,
            attributes=attributes,
        )
        self.info.module_names.add(node.name)
        # Nested classes are not part of the public GUI mixin model.


def collect_modules(root: Path) -> tuple[dict[str, ModuleInfo], dict[str, ClassInfo]]:
    modules: dict[str, ModuleInfo] = {}
    classes: dict[str, ClassInfo] = {}
    for path in iter_python_files(root):
        module = module_name_for_path(root.parent, path)
        try:
            tree = ast.parse(_read_text(path), filename=str(path))
        except SyntaxError:
            continue
        collector = ModuleCollector(module, path)
        collector.visit(tree)
        modules[module] = collector.info
        for class_name, info in collector.info.classes.items():
            classes[f"{module}.{class_name}"] = info
    return modules, classes


def _resolve_base_class(base: str, owner: ClassInfo, modules: dict[str, ModuleInfo], classes: dict[str, ClassInfo]) -> ClassInfo | None:
    if "." in base:
        # QtWidgets.QDialog and similar external bases are not source classes.
        return classes.get(base)
    module_info = modules.get(owner.module)
    if module_info is None:
        return None
    imported = module_info.imports.get(base)
    if imported and imported in classes:
        return classes[imported]
    same_module = classes.get(f"{owner.module}.{base}")
    if same_module is not None:
        return same_module
    # Last resort: unique class name among source classes.
    matches = [info for full, info in classes.items() if full.endswith(f".{base}")]
    return matches[0] if len(matches) == 1 else None


def class_method_closure(info: ClassInfo, modules: dict[str, ModuleInfo], classes: dict[str, ClassInfo], seen: set[str] | None = None) -> set[str]:
    seen = seen or set()
    key = f"{info.module}.{info.name}"
    if key in seen:
        return set(info.methods)
    seen.add(key)
    methods = set(info.methods) | set(info.attributes)
    for base in info.bases:
        resolved = _resolve_base_class(base, info, modules, classes)
        if resolved is not None:
            methods.update(class_method_closure(resolved, modules, classes, seen))
    return methods


def _line_to_class(tree: ast.Module) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            end = getattr(node, "end_lineno", node.lineno)
            for line in range(node.lineno, int(end) + 1):
                mapping[line] = node.name
    return mapping


def check_connect_handlers(root: Path, modules: dict[str, ModuleInfo], classes: dict[str, ClassInfo]) -> list[str]:
    errors: list[str] = []
    for path in iter_python_files(root):
        text = _read_text(path)
        if ".connect(" not in text:
            continue
        module = module_name_for_path(root.parent, path)
        module_info = modules.get(module)
        if module_info is None:
            continue
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError:
            continue
        line_to_class = _line_to_class(tree)
        for lineno, line in enumerate(text.splitlines(), start=1):
            for handler in CONNECT_RE.findall(line):
                class_name = line_to_class.get(lineno)
                if class_name is None:
                    continue
                info = module_info.classes.get(class_name)
                if info is None:
                    continue
                available = class_method_closure(info, modules, classes) | QT_BASE_METHODS
                if handler not in available:
                    # Thin mixins often connect to host MainWindow methods provided by a sibling mixin.
                    # Treat a handler as available when it exists anywhere in the local source tree;
                    # concrete aggregate classes such as MainWindow are still checked against their full
                    # inherited closure, so missing application-level handlers remain visible.
                    if class_name.endswith("Mixin") and any(handler in (ci.methods | ci.attributes) for ci in classes.values()):
                        continue
                    rel = path.relative_to(root.parent)
                    errors.append(f"{rel}:{lineno}: {class_name} connects to missing self.{handler}")
    return errors


def check_public_all(modules: dict[str, ModuleInfo]) -> list[str]:
    errors: list[str] = []
    for module_info in modules.values():
        if not module_info.all_names:
            continue
        available = set(module_info.module_names)
        available.update(module_info.classes)
        for name, lineno in module_info.all_names:
            if name not in available:
                rel = module_info.path.relative_to(module_info.path.parents[len(module_info.path.parts)-1]) if False else module_info.path
                errors.append(f"{module_info.path}:{lineno}: __all__ exports undefined name {name}")
    return errors


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    root = Path(args[0]) if args else Path("molecule_editor")
    root = root.resolve()
    modules, classes = collect_modules(root)
    errors = []
    errors.extend(check_connect_handlers(root, modules, classes))
    errors.extend(check_public_all(modules))
    for error in errors:
        print(error)
    if errors:
        print(f"gui refactor check failed: {len(errors)} issue(s)")
        return 1
    print(f"gui refactor check passed: {len(modules)} modules, {len(classes)} classes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
