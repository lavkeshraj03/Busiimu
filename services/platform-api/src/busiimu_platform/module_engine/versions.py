"""A deliberately restricted constraint grammar on maintained SemVer parsing."""

import re
from dataclasses import dataclass

from semver import Version

from busiimu_platform.module_engine.errors import ModuleEngineError


def parse_version(value: str) -> Version:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9A-Za-z.-]{1,80}", value):
        raise ModuleEngineError("invalid_version")
    try:
        return Version.parse(value)
    except ValueError:
        raise ModuleEngineError("invalid_version") from None


@dataclass(frozen=True)
class Constraint:
    text: str
    exact: Version | None = None
    lower: Version | None = None
    upper: Version | None = None

    @classmethod
    def parse(cls, value: str) -> "Constraint":
        if not isinstance(value, str) or not 1 <= len(value) <= 128:
            raise ModuleEngineError("invalid_constraint")
        try:
            if re.fullmatch(r"=[0-9A-Za-z.-]+", value):
                return cls(value, exact=parse_version(value[1:]))
            match = re.fullmatch(r">=([0-9.]+) <([0-9.]+)", value)
            if match:
                lower, upper = map(parse_version, match.groups())
                if lower.prerelease is None and upper.prerelease is None and lower < upper:
                    return cls(value, lower=lower, upper=upper)
        except ModuleEngineError:
            pass
        raise ModuleEngineError("invalid_constraint")

    def matches(self, version: Version) -> bool:
        if self.exact is not None:
            return version == self.exact
        assert self.lower is not None and self.upper is not None
        return version.prerelease is None and self.lower <= version < self.upper
