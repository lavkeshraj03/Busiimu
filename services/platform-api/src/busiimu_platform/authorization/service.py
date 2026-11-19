from busiimu_platform.security import require

PERMISSIONS = {
    "owner": {
        "platform.organization.read",
        "platform.organization.update",
        "platform.membership.read",
        "platform.membership.manage",
        "platform.invitation.manage",
        "platform.owner.transfer",
        "platform.audit.read",
    },
    "admin": {
        "platform.organization.read",
        "platform.organization.update",
        "platform.membership.read",
        "platform.membership.manage",
        "platform.invitation.manage",
        "platform.audit.read",
    },
    "member": {"platform.organization.read"},
}

for grants in PERMISSIONS.values():
    grants.add("platform.module.read")
PERMISSIONS["owner"].add("platform.module.manage")


def check(role: str, permission: str) -> None:
    require(permission in PERMISSIONS.get(role, set()))


def may_manage(role: str, target_role: str, requested_role: str | None = None) -> None:
    require(target_role != "owner" and requested_role != "owner", 409, "Use ownership transfer")
    require(
        role == "owner"
        or (role == "admin" and target_role == "member" and requested_role in {None, "member"})
    )
