import copy
from dataclasses import FrozenInstanceError, replace
from uuid import UUID, uuid4

import pytest

from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.resolver import resolve as resolve_for_tenant

from .helpers import document, inventory, snapshot

TENANT = UUID("11111111-1111-4111-8111-111111111111")


def resolve(*args, **kwargs):
    kwargs.setdefault("tenant_id", TENANT)
    return resolve_for_tenant(*args, **kwargs)


def selected(plan):
    return {i["name"]: i["version"] for i in plan.document()["items"]}


def test_latest_stable_and_deterministic_plan():
    docs = [document(version="1.2.0"), document(version="1.10.0"), document(version="2.0.0-dev")]
    first = resolve(inventory(*docs), {"notes": ">=1.0.0 <2.0.0"})
    second = resolve(inventory(*reversed(docs)), {"notes": ">=1.0.0 <2.0.0"})
    assert selected(first) == {"notes": "1.10.0"} and first.plan_hash == second.plan_hash
    assert selected(resolve(inventory(*docs), {"notes": "=2.0.0-dev"})) == {"notes": "2.0.0-dev"}
    changed = first.document()
    changed["items"][0]["configuration"]["maximum_body_length"] = 1
    assert first.document()["items"][0]["configuration"]["maximum_body_length"] == 2000
    with pytest.raises(FrozenInstanceError):
        first.plan_hash = "changed"


def test_backtracking_diamond_and_dependency_order():
    registry = inventory(
        document("rootmod", required={"leftmod": ">=1.0.0 <3.0.0", "rightmod": "=1.0.0"}),
        document("leftmod", "2.0.0", required={"sharedmod": "=2.0.0"}),
        document("leftmod", "1.0.0", required={"sharedmod": "=1.0.0"}),
        document("rightmod", required={"sharedmod": "=1.0.0"}),
        document("sharedmod", "1.0.0"),
        document("sharedmod", "2.0.0"),
    )
    plan = resolve(registry, {"rootmod": "=1.0.0"})
    assert selected(plan)["leftmod"] == "1.0.0"
    assert selected(plan)["sharedmod"] == "1.0.0"
    assert plan.document()["setup_order"] == ["sharedmod", "leftmod", "rightmod", "rootmod"]


def test_conflicting_diamond_has_no_partial_plan():
    registry = inventory(
        document("rootmod", required={"leftmod": "=1.0.0", "rightmod": "=1.0.0"}),
        document("leftmod", required={"sharedmod": "=1.0.0"}),
        document("rightmod", required={"sharedmod": "=2.0.0"}),
        document("sharedmod", "1.0.0"),
        document("sharedmod", "2.0.0"),
    )
    with pytest.raises(ModuleEngineError) as failure:
        resolve(registry, {"rootmod": "=1.0.0"})
    assert failure.value.code == "dependency_conflict"


@pytest.mark.parametrize("length", [2, 3])
def test_cycle_path_is_stable_and_safe(length):
    names = ["rootmod", "secondmod", "thirdmod"][:length]
    docs = [
        document(name, required={names[(i + 1) % length]: "=1.0.0"}) for i, name in enumerate(names)
    ]
    with pytest.raises(ModuleEngineError) as first:
        resolve(inventory(*docs), {"rootmod": "=1.0.0"})
    with pytest.raises(ModuleEngineError) as second:
        resolve(inventory(*reversed(docs)), {"rootmod": "=1.0.0"})
    assert first.value.code == "dependency_cycle" and first.value.cycle == second.value.cycle
    assert first.value.cycle[0] == first.value.cycle[-1]


def test_cycle_in_latest_version_backtracks_to_a_valid_lower_version():
    registry = inventory(
        document("rootmod", "2.0.0", required={"secondmod": "=1.0.0"}),
        document("rootmod", "1.0.0"),
        document("secondmod", required={"rootmod": ">=1.0.0 <3.0.0"}),
    )
    assert selected(resolve(registry, {"rootmod": ">=1.0.0 <3.0.0"})) == {"rootmod": "1.0.0"}


def test_optional_dependencies_never_expand_closure_but_selected_cycles_fail():
    registry = inventory(
        document("rootmod", optional={"secondmod": "=1.0.0"}),
        document("secondmod", optional={"rootmod": "=1.0.0"}),
    )
    assert selected(resolve(registry, {"rootmod": "=1.0.0"})) == {"rootmod": "1.0.0"}
    with pytest.raises(ModuleEngineError) as failure:
        resolve(registry, {"rootmod": "=1.0.0", "secondmod": "=1.0.0"})
    assert failure.value.code == "dependency_cycle"


def test_present_optional_dependency_must_be_compatible():
    registry = inventory(
        document("rootmod", optional={"secondmod": "=2.0.0"}), document("secondmod", "1.0.0")
    )
    installed = snapshot(resolve(registry, {"secondmod": "=1.0.0"}))
    with pytest.raises(ModuleEngineError):
        resolve(registry, {"rootmod": "=1.0.0"}, installed=installed)
    assert selected(resolve(registry, {"rootmod": "=1.0.0"})) == {"rootmod": "1.0.0"}


def test_installed_dependency_is_pinned_and_snapshot_is_verified():
    registry = inventory(
        document("rootmod", required={"secondmod": ">=1.0.0 <3.0.0"}),
        document("secondmod", "1.0.0"),
        document("secondmod", "2.0.0"),
    )
    installed = snapshot(resolve(registry, {"secondmod": "=1.0.0"}))
    plan = resolve(registry, {"rootmod": "=1.0.0"}, installed=installed)
    assert selected(plan)["secondmod"] == "1.0.0"
    for bad in [
        replace(installed[0], package_digest="f" * 64),
        replace(installed[0], revision=0),
        replace(installed[0], configuration=b"{}"),
        replace(installed[0], applied_steps=()),
        replace(installed[0], state="FAILED"),
    ]:
        with pytest.raises(ModuleEngineError) as failure:
            resolve(registry, {"rootmod": "=1.0.0"}, installed=(bad,))
        assert failure.value.code == "stale_snapshot"


def test_missing_and_forged_snapshot_locks_are_rejected():
    registry = inventory(
        document("rootmod", required={"secondmod": "=1.0.0"}), document("secondmod")
    )
    installed = snapshot(resolve(registry, {"rootmod": "=1.0.0"}))
    with pytest.raises(ModuleEngineError):
        resolve(
            registry,
            {"rootmod": "=1.0.0"},
            installed=tuple(i for i in installed if i.name != "secondmod"),
        )
    altered = tuple(replace(i, locks=()) if i.name == "rootmod" else i for i in installed)
    with pytest.raises(ModuleEngineError):
        resolve(registry, {"rootmod": "=1.0.0"}, installed=altered)


def test_update_preserves_configuration_and_shows_grant_changes_and_steps():
    one = document()
    two = document(version="2.0.0", edition=2)
    two["permissions"][1]["default_roles"].append("member")
    registry = inventory(one, two)
    initial = resolve(
        registry, {"notes": "=1.0.0"}, configuration={"notes": {"maximum_body_length": 100}}
    )
    installed = snapshot(initial, state="SUSPENDED")
    plan = resolve(registry, {"notes": "=2.0.0"}, installed=installed, action="update")
    item = plan.document()["items"][0]
    assert item["tenant_steps"] == ["notes.upgrade.v2"]
    assert item["configuration"] == {"maximum_body_length": 100, "default_category": "general"}
    assert item["grant_changes"] == [
        {
            "permission": "notes.note.create",
            "before": ["admin", "owner"],
            "after": ["admin", "member", "owner"],
        }
    ]
    assert item["uninstall_retains_data"]
    assert initial.document()["items"][0]["configuration"] == {"maximum_body_length": 100}
    with pytest.raises(ModuleEngineError):
        resolve(registry, {"notes": "=1.0.0"}, installed=installed, action="update")
    with pytest.raises(ModuleEngineError):
        resolve(
            registry,
            {"notes": "=2.0.0"},
            installed=tuple(replace(i, state="ACTIVE") for i in installed),
            action="update",
        )


def test_dependency_update_never_rewrites_an_installed_consumers_lock():
    registry = inventory(
        document("rootmod", required={"secondmod": ">=1.0.0 <3.0.0"}),
        document("secondmod", "1.0.0"),
        document("secondmod", "2.0.0"),
    )
    installed = snapshot(resolve(registry, {"rootmod": "=1.0.0", "secondmod": "=1.0.0"}))
    with pytest.raises(ModuleEngineError) as failure:
        resolve(registry, {"secondmod": "=2.0.0"}, installed=installed, action="update")
    assert failure.value.code == "dependency_update_blocked"


def test_new_optional_presence_is_an_explicit_lock_change():
    registry = inventory(
        document("rootmod", optional={"secondmod": "=1.0.0"}), document("secondmod")
    )
    installed = snapshot(resolve(registry, {"rootmod": "=1.0.0"}))
    plan = resolve(registry, {"secondmod": "=1.0.0"}, installed=installed)
    root = next(i for i in plan.document()["items"] if i["name"] == "rootmod")
    assert root["locks_changed"] and root["locks"][0]["kind"] == "optional"
    assert root["tenant_steps"] == []


def test_hash_binds_release_revisions_state_locks_requests_and_configuration():
    registry = inventory(document())
    initial = resolve(registry, {"notes": "=1.0.0"})
    installed = snapshot(initial)
    baseline = resolve(registry, {"notes": "=1.0.0"}, installed=installed)
    higher = resolve(registry, {"notes": "=1.0.0"}, installed=snapshot(initial, revision=2))
    state = resolve(registry, {"notes": "=1.0.0"}, installed=snapshot(initial, state="SUSPENDED"))
    configured = resolve(
        registry,
        {"notes": "=1.0.0"},
        installed=installed,
        configuration={"notes": {"maximum_body_length": 12}},
    )
    changed = copy.deepcopy(document())
    changed["description"] = "New artifact"
    release = resolve(inventory(changed), {"notes": "=1.0.0"})
    assert len({p.plan_hash for p in [initial, baseline, higher, state, configured, release]}) == 6
    for overrides in [
        {"unknown": {"maximum_body_length": 20}},
        {"notes": {}},
        {"notes": {"maximum_body_length": 1, "admin": True}},
    ]:
        with pytest.raises(ModuleEngineError):
            resolve(registry, {"notes": "=1.0.0"}, configuration=overrides)


def test_search_and_graph_bounds_have_explicit_errors():
    registry = inventory(
        document("rootmod", required={"secondmod": "=1.0.0"}), document("secondmod")
    )
    with pytest.raises(ModuleEngineError) as failure:
        resolve(registry, {"rootmod": "=1.0.0"}, max_assignments=1)
    assert failure.value.code == "complexity_limit"
    with pytest.raises(ModuleEngineError):
        resolve(registry, {"missing": "=1.0.0"})
    with pytest.raises(ModuleEngineError):
        resolve(registry, {"rootmod": "=9.0.0"})
    with pytest.raises(ModuleEngineError):
        resolve(registry, {})
    with pytest.raises(ModuleEngineError):
        resolve(registry, {"rootmod": "=1.0.0"}, max_assignments=10001)
    # A valid catalogue can still produce an unsupported >200-edge selected graph.
    docs = [
        document(f"module_{i}", required={f"module_{j}": "=1.0.0" for j in range(i + 1, 22)})
        for i in range(22)
    ]
    with pytest.raises(ModuleEngineError) as dense:
        resolve(inventory(*docs), {"module_0": "=1.0.0"})
    assert dense.value.code == "graph_limit"


def test_plan_is_tenant_bound_without_granting_authority():
    registry = inventory(document())
    first = resolve(registry, {"notes": "=1.0.0"})
    second = resolve(registry, {"notes": "=1.0.0"}, tenant_id=uuid4())
    assert first.plan_hash != second.plan_hash
    assert first.document()["tenant_id"] == str(TENANT)


def test_oversized_candidate_backtracks_to_a_supported_graph():
    dense = [
        document(f"module_{i}", required={f"module_{j}": "=1.0.0" for j in range(i + 1, 22)})
        for i in range(22)
    ]
    registry = inventory(
        document("rootmod", "2.0.0", required={"module_0": "=1.0.0"}),
        document("rootmod", "1.0.0"),
        *dense,
    )
    assert selected(resolve(registry, {"rootmod": ">=1.0.0 <3.0.0"})) == {"rootmod": "1.0.0"}
