from busiimu_platform.module_engine.registry import RegisteredPackage, Registry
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
    grants.update(("platform.module.read", "contacts.read"))
PERMISSIONS["owner"].update(("platform.module.manage", "contacts.write"))
PERMISSIONS["admin"].add("contacts.write")
for domain in ("organization.structure", "reference_data", "catalogue"):
    for grants in PERMISSIONS.values():
        grants.add(f"{domain}.read")
    for role in ("owner", "admin"):
        PERMISSIONS[role].add(f"{domain}.write")


for domain in ("crm", "sales", "inventory"):
    PERMISSIONS["member"].add(f"{domain}.read")
for role in ("owner", "admin"):
    for domain in ("crm", "sales", "inventory", "accounting", "purchase"):
        PERMISSIONS[role].update((f"{domain}.read", f"{domain}.write"))

PERMISSIONS["owner"].update(("events.read", "events.redrive", "integrations.odoo.write"))
PERMISSIONS["admin"].add("events.read")
for role in ("owner", "admin"):
    PERMISSIONS[role].update(("knowledge.read", "knowledge.write"))


def check(role: str, permission: str) -> None:
    require(permission in PERMISSIONS.get(role, set()))


def module_check(role: str, package: RegisteredPackage, permission: str) -> None:
    require(any(p.name == permission and role in p.roles for p in package.manifest.permissions))


def registered_permissions(registry: Registry) -> list[dict[str, object]]:
    return [
        {
            "module_name": package.manifest.name,
            "version": str(package.manifest.version),
            "permissions": [
                {"name": p.name, "description": p.description, "default_roles": list(p.roles)}
                for p in package.manifest.permissions
            ],
        }
        for package in registry.packages
    ]


def may_manage(role: str, target_role: str, requested_role: str | None = None) -> None:
    require(target_role != "owner" and requested_role != "owner", 409, "Use ownership transfer")
    require(
        role == "owner"
        or (role == "admin" and target_role == "member" and requested_role in {None, "member"})
    )
