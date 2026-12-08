"""Design rules lint-imports cannot see (docs/engineering-guide.md, "Rules").

- Every application feature exposes its use cases as classes whose dependencies come in
  through the constructor.
- No module-level state in domain, application or infra: a module-level value is a named
  UPPER_CASE constant, a type alias or a logger, never a lowercase global built by a call or
  a mutable literal (clients, caches, registries).
"""

import ast
import tomllib
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
PACKAGE = next(p for p in SRC.iterdir() if p.is_dir() and (p / "__init__.py").exists())
PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
ENTRY = "api"
ROOT = "dependencies"
STATE_FREE_LAYERS = ("domain", "application", "infra")
STATELESS_FACTORIES = frozenset({"logging.getLogger", "getLogger"})


def _features() -> list[Path]:
    root = PACKAGE / "application"
    return sorted(
        p for p in root.iterdir() if p.is_dir() and (p / "__init__.py").exists()
    )


def _takes_dependencies(node: ast.ClassDef) -> bool:
    return any(
        isinstance(item, ast.FunctionDef)
        and item.name == "__init__"
        and len(item.args.args) + len(item.args.kwonlyargs) > 1
        for item in node.body
    )


def _injected_classes(feature: Path) -> list[str]:
    return [
        f"{module.name}:{node.name}"
        for module in feature.rglob("*.py")
        for node in ast.parse(module.read_text()).body
        if isinstance(node, ast.ClassDef)
        and not node.name.startswith("_")
        and _takes_dependencies(node)
    ]


def test_every_application_feature_has_a_use_case_class_with_injected_dependencies() -> (
    None
):
    missing = [f.name for f in _features() if not _injected_classes(f)]
    assert missing == []


def _module_state(module: Path, root: Path = PACKAGE) -> list[str]:
    bad = []
    for node in ast.parse(module.read_text()).body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        names = [t.id for t in targets if isinstance(t, ast.Name)]
        if not names or all(n.isupper() or n.startswith("__") for n in names):
            continue
        if any(n[:1].isupper() for n in names):  # type aliases
            continue
        built = (
            isinstance(value, ast.Call)
            and ast.unparse(value.func) not in STATELESS_FACTORIES
        )
        mutable = isinstance(value, (ast.List, ast.Dict, ast.Set))
        if built or mutable:
            bad.append(f"{module.relative_to(root)}:{node.lineno} {', '.join(names)}")
    return bad


def test_no_module_level_state_in_domain_application_or_infra() -> None:
    found = [
        entry
        for layer in STATE_FREE_LAYERS
        if (PACKAGE / layer).is_dir()
        for module in sorted((PACKAGE / layer).rglob("*.py"))
        for entry in _module_state(module)
    ]
    assert found == []


def test_module_state_check_catches_globals(tmp_path: Path) -> None:
    module = tmp_path / "probe.py"
    module.write_text(
        "import logging\n"
        "logger = logging.getLogger(__name__)\n"
        "LIMIT = 5\n"
        "client = make_client()\n"
        "cache = {}\n"
    )
    found = _module_state(module, root=tmp_path)
    assert [entry.split(" ")[1] for entry in found] == ["client", "cache"]


def test_only_the_composition_root_is_ignored() -> None:
    """The one `ignore_imports` entry is the composition root that builds adapters."""
    config = tomllib.loads(PYPROJECT.read_text())
    ignored = [
        entry
        for contract in config["tool"]["importlinter"]["contracts"]
        for entry in contract.get("ignore_imports", [])
    ]
    assert ignored == [f"{PACKAGE.name}.{ENTRY}.{ROOT} -> {PACKAGE.name}.infra.**"]
