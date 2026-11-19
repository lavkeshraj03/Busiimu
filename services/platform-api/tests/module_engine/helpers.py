import json
from pathlib import Path

from busiimu_platform.module_engine.manifest import canonical
from busiimu_platform.module_engine.registry import CompiledHandler, Registration, Registry
from busiimu_platform.module_engine.resolver import DependencyLock, InstalledModule

ROOT = Path(__file__).resolve().parents[4]


def never_execute(*args: object) -> object:
    raise AssertionError("Planning must never execute a module handler")


def another_handler(*args: object) -> object:
    raise AssertionError("Different compiled code")


def document(name="notes", version="1.0.0", *, required=None, optional=None, edition=1):
    source = ROOT / "docs/modules/examples" / f"workspace_notes-0.{edition}.0.json"
    data = json.loads(source.read_text().replace("workspace_notes", name))
    data["version"] = version
    data["dependencies"] = required or {}
    data["optional_dependencies"] = optional or {}
    return data


def registration(data):
    return Registration(
        canonical(data),
        canonical({"package": data}),
        tuple(CompiledHandler(c["name"], never_execute) for c in data["capabilities"]),
        tuple(CompiledHandler(s, never_execute) for s in data["migrations"]["tenant_steps"]),
        CompiledHandler(data["name"] + ".activation.check", never_execute),
        frozenset({data["navigation"]["route"]}) if data["navigation"]["enabled"] else frozenset(),
    )


def inventory(*documents, **kwargs):
    revisions = frozenset(r for d in documents for r in d["migrations"]["schema_revisions"])
    return Registry(
        tuple(registration(d) for d in documents),
        platform_version="0.1.0-dev",
        build_identifier="test-release",
        schema_revisions=revisions,
        **kwargs,
    )


def snapshot(plan, *, revision=1, state="INSTALLED"):
    return tuple(
        InstalledModule(
            item["name"],
            item["version"],
            item["manifest_digest"],
            item["package_digest"],
            revision,
            canonical(item["configuration"]),
            tuple(item["tenant_steps"]),
            tuple(DependencyLock(**lock) for lock in item["locks"]),
            state,
        )
        for item in plan.document()["items"]
    )
