from __future__ import annotations

"""Small stdlib-only undefined-name check for Molevia source files.

This is intentionally conservative and focused on catching refactor mistakes such
as moving a method to another module without moving the corresponding import.  It
is not a full Python type checker.  It skips annotations when
``from __future__ import annotations`` is active, matching runtime semantics.
"""

import ast
import builtins
import sys
from pathlib import Path

BUILTINS = set(dir(builtins)) | {
    "__file__",
    "__name__",
    "__package__",
    "__doc__",
    "__spec__",
    "__loader__",
    "__cached__",
}

SKIP_DIRS = {".venv", "__pycache__", ".pytest_cache", "dist", "build"}


class TargetCollector(ast.NodeVisitor):
    def __init__(self) -> None:
        self.names: set[str] = set()

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names.add(node.id)

    def visit_arg(self, node: ast.arg) -> None:
        self.names.add(node.arg)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.names.add(node.name)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.names.add(node.name)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.add(node.name)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.names.add(node.name)
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.names.add(alias.asname or alias.name.split(".")[0])

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.name == "*":
                self.names.add("*")
            else:
                self.names.add(alias.asname or alias.name)


class LocalCollector(ast.NodeVisitor):
    def __init__(self) -> None:
        self.names: set[str] = set()
        self.global_names: set[str] = set()
        self.nonlocal_names: set[str] = set()
        self.has_star = False

    def visit_Global(self, node: ast.Global) -> None:
        self.global_names.update(node.names)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self.nonlocal_names.update(node.names)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.names.add(alias.asname or alias.name.split(".")[0])

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.name == "*":
                self.has_star = True
            else:
                self.names.add(alias.asname or alias.name)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.names.add(node.name)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.names.add(node.name)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.add(node.name)

    def visit_arg(self, node: ast.arg) -> None:
        self.names.add(node.arg)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names.add(node.id)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.names.add(node.name)
        self.generic_visit(node)


class ModuleSymbolCollector(ast.NodeVisitor):
    def __init__(self) -> None:
        self.names: set[str] = set()
        self.has_star = False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.names.add(alias.asname or alias.name.split(".")[0])

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.name == "*":
                self.has_star = True
            else:
                self.names.add(alias.asname or alias.name)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.names.add(node.name)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.names.add(node.name)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.add(node.name)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names.add(node.id)


class UndefinedChecker(ast.NodeVisitor):
    def __init__(
        self,
        path: Path,
        module_names: set[str],
        has_star: bool,
        *,
        future_annotations: bool,
    ) -> None:
        self.path = path
        self.module_names = set(module_names)
        self.has_star = has_star
        self.future_annotations = future_annotations
        self.scope_stack: list[dict[str, set[str] | bool]] = []
        self.errors: list[tuple[int, int, str]] = []

    def is_defined(self, name: str) -> bool:
        if name in BUILTINS:
            return True
        for scope in reversed(self.scope_stack):
            locals_ = scope["locals"]
            globals_ = scope["globals"]
            nonlocals_ = scope["nonlocals"]
            if isinstance(locals_, set) and name in locals_:
                return True
            if isinstance(nonlocals_, set) and name in nonlocals_:
                return True
            if isinstance(globals_, set) and name in globals_:
                return name in self.module_names or self.has_star or name in BUILTINS
        return name in self.module_names or self.has_star

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load) and not self.is_defined(node.id):
            self.errors.append((node.lineno, node.col_offset, node.id))

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.visit(node.target)
        if not self.future_annotations and node.annotation:
            self.visit(node.annotation)
        if node.value:
            self.visit(node.value)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        for default in [*node.args.defaults, *node.args.kw_defaults]:
            if default is not None:
                self.visit(default)
        if not self.future_annotations:
            args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            for arg in args:
                if arg.annotation:
                    self.visit(arg.annotation)
            if node.args.vararg and node.args.vararg.annotation:
                self.visit(node.args.vararg.annotation)
            if node.args.kwarg and node.args.kwarg.annotation:
                self.visit(node.args.kwarg.annotation)
            if node.returns:
                self.visit(node.returns)

        collector = LocalCollector()
        for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
            collector.names.add(arg.arg)
        if node.args.vararg:
            collector.names.add(node.args.vararg.arg)
        if node.args.kwarg:
            collector.names.add(node.args.kwarg.arg)
        for stmt in node.body:
            collector.visit(stmt)
        self.scope_stack.append(
            {
                "locals": collector.names - collector.global_names - collector.nonlocal_names,
                "globals": collector.global_names,
                "nonlocals": collector.nonlocal_names,
                "has_star": collector.has_star,
            }
        )
        for stmt in node.body:
            self.visit(stmt)
        self.scope_stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node: ast.Lambda) -> None:
        local_names = {arg.arg for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]}
        if node.args.vararg:
            local_names.add(node.args.vararg.arg)
        if node.args.kwarg:
            local_names.add(node.args.kwarg.arg)
        self.scope_stack.append({"locals": local_names, "globals": set(), "nonlocals": set(), "has_star": False})
        self.visit(node.body)
        self.scope_stack.pop()

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comprehension(node.generators, node.elt)

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._visit_comprehension(node.generators, node.elt)

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._visit_comprehension(node.generators, node.elt)

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._visit_comprehension(node.generators, node.key, node.value)

    def _visit_comprehension(self, generators: list[ast.comprehension], *exprs: ast.AST) -> None:
        local_names: set[str] = set()
        for generator in generators:
            self.visit(generator.iter)
            target_names = TargetCollector()
            target_names.visit(generator.target)
            local_names |= target_names.names
            self.scope_stack.append({"locals": local_names, "globals": set(), "nonlocals": set(), "has_star": False})
            for condition in generator.ifs:
                self.visit(condition)
            self.scope_stack.pop()
        self.scope_stack.append({"locals": local_names, "globals": set(), "nonlocals": set(), "has_star": False})
        for expr in exprs:
            self.visit(expr)
        self.scope_stack.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        for base in node.bases:
            self.visit(base)
        for keyword in node.keywords:
            self.visit(keyword.value)

        collector = LocalCollector()
        for stmt in node.body:
            collector.visit(stmt)
        self.scope_stack.append(
            {"locals": collector.names, "globals": set(), "nonlocals": set(), "has_star": collector.has_star}
        )
        for stmt in node.body:
            self.visit(stmt)
        self.scope_stack.pop()


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="cp932")


def check_file(path: Path) -> list[tuple[Path, int, int, str]]:
    try:
        tree = ast.parse(_read_text(path), filename=str(path))
    except SyntaxError as exc:
        return [(path, int(exc.lineno or 0), int(exc.offset or 0), f"SYNTAX: {exc.msg}")]
    module_symbols = ModuleSymbolCollector()
    module_symbols.visit(tree)
    future_annotations = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "__future__"
        and any(alias.name == "annotations" for alias in node.names)
        for node in tree.body
    )
    checker = UndefinedChecker(
        path,
        module_symbols.names,
        module_symbols.has_star,
        future_annotations=future_annotations,
    )
    checker.visit(tree)
    return [(path, line, col, name) for line, col, name in checker.errors]


def iter_python_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        files.append(path)
    return sorted(files)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    root = Path(args[0]) if args else Path("molecule_editor")
    root = root.resolve()
    errors: list[tuple[Path, int, int, str]] = []
    for path in iter_python_files(root):
        errors.extend(check_file(path))
    for path, line, col, name in errors:
        rel = path.relative_to(root.parent) if path.is_relative_to(root.parent) else path
        print(f"{rel}:{line}:{col}: undefined name {name}")
    if errors:
        print(f"static name check failed: {len(errors)} issue(s)")
        return 1
    print(f"static name check passed: {len(iter_python_files(root))} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
