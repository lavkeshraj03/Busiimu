import hashlib
from importlib.resources import files

import pytest
from fastapi import HTTPException

from busiimu_platform.authorization.service import PERMISSIONS, module_check, registered_permissions
from busiimu_platform.module_engine.release import release_registry


def test_published_versioned_artifacts_are_unchanged():
    package = files("busiimu_platform.workspace_notes")
    for name, expected in {
        "package.py": "cf019c434d4ce070f7d4b6b10bc376e1dd2a66720af81810e506e9932e115b67",
        "manifest.json": "e306ccdcbdeab08497cf3e34d708f59596a517b6dde6256fb3d031cc483e0706",
        "v020/package.py": "18d432f6e17c84f2a39e1a3f280f1a23d9a8574bfc49759e4a0f891a2b7e6126",
        "v020/manifest.json": "376c405454c5016ccb9ee17f3fb675451e52ca0b89cff610512360d70179bf15",
    }.items():
        assert hashlib.sha256(package.joinpath(name).read_bytes()).hexdigest() == expected


def test_registered_permissions_do_not_change_platform_grants():
    registry = release_registry(
        frozenset({"0003_module_engine", "0004_workspace_notes", "0005_module_lifecycle"})
    )
    package = registry.get("workspace_notes", "0.1.0")
    original = {role: set(grants) for role, grants in PERMISSIONS.items()}
    definitions = registered_permissions(registry)
    assert definitions[0]["module_name"] == "workspace_notes"
    definitions.clear()
    for role in ("owner", "admin", "member"):
        module_check(role, package, "workspace_notes.note.read")
    for role in ("owner", "admin"):
        module_check(role, package, "workspace_notes.note.create")
    with pytest.raises(HTTPException):
        module_check("member", package, "workspace_notes.note.create")
    with pytest.raises(HTTPException):
        module_check("admin", package, "platform.module.manage")
    assert PERMISSIONS == original
