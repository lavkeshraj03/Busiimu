"""Shared field constraints used by the Phase 4 domain contracts."""

from typing import Annotated

from pydantic import StrictBool, StringConstraints

from busiimu_platform.tenant_http import TenantBody, Text160

Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9._-]{0,31}$")]


class RecordDetails(TenantBody):
    display_name: Text160
    active: StrictBool = True
