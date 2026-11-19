"""Safe diagnostics: never echo manifest/configuration contents or exception text."""

MESSAGES = {
    "invalid_context": "Invalid planning context",
    "manifest_too_large": "Manifest exceeds the supported size",
    "invalid_json": "Invalid JSON document",
    "invalid_unicode": "Invalid Unicode document",
    "duplicate_key": "Duplicate JSON object key",
    "invalid_number": "Non-finite JSON number",
    "nesting_limit": "JSON nesting exceeds the supported limit",
    "schema_invalid": "Manifest does not match the supported schema",
    "semantic_invalid": "Manifest contains inconsistent declarations",
    "invalid_configuration": "Invalid module configuration",
    "invalid_version": "Unsupported semantic version",
    "invalid_constraint": "Unsupported version constraint",
    "registry_invalid": "Release inventory contains inconsistent registrations",
    "incompatible_platform": "Package is incompatible with this platform release",
    "unknown_module": "Requested package is not in the release inventory",
    "dependency_conflict": "No compatible dependency plan is available",
    "dependency_cycle": "Selected dependencies contain a cycle",
    "complexity_limit": "Dependency search exceeds the supported limit",
    "graph_limit": "Dependency graph exceeds the supported limit",
    "stale_snapshot": "Installed package snapshot is inconsistent with the release",
    "dependency_update_blocked": "An installed dependent pins the current package version",
}


class ModuleEngineError(ValueError):
    def __init__(self, code: str, *, cycle: tuple[str, ...] = ()) -> None:
        self.code = code
        self.cycle = cycle
        super().__init__(MESSAGES[code])
