"""Deterministic compiled-code identity without paths, line tables or hash-seed order."""

import struct
from types import CodeType
from typing import Any

from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.manifest import canonical, checksum


def _constant(value: object) -> dict[str, Any]:
    if value is None or value is Ellipsis:
        return {"type": "none" if value is None else "ellipsis"}
    if isinstance(value, bool):
        return {"type": "bool", "value": value}
    if isinstance(value, int):
        return {"type": "int", "value": hex(value)}
    if isinstance(value, str):
        return {"type": "str", "value": value.encode("utf-8", errors="surrogatepass").hex()}
    if isinstance(value, bytes):
        return {"type": "bytes", "value": value.hex()}
    if isinstance(value, float):
        return {"type": "float", "value": struct.pack("!d", value).hex()}
    if isinstance(value, complex):
        return {"type": "complex", "value": struct.pack("!dd", value.real, value.imag).hex()}
    if isinstance(value, tuple):
        return {"type": "tuple", "value": [_constant(item) for item in value]}
    if isinstance(value, frozenset):
        return {
            "type": "frozenset",
            "value": sorted((_constant(item) for item in value), key=canonical),
        }
    if isinstance(value, CodeType):
        return {"type": "code", "value": _code(value)}
    raise ModuleEngineError("registry_invalid")


def _code(code: CodeType) -> dict[str, Any]:
    return {
        "name": code.co_name,
        "qualname": code.co_qualname,
        "argcount": code.co_argcount,
        "posonly": code.co_posonlyargcount,
        "kwonly": code.co_kwonlyargcount,
        "locals": code.co_nlocals,
        "stacksize": code.co_stacksize,
        "flags": code.co_flags,
        "bytecode": code.co_code.hex(),
        "exceptions": code.co_exceptiontable.hex(),
        "constants": [_constant(value) for value in code.co_consts],
        "names": code.co_names,
        "variables": code.co_varnames,
        "freevars": code.co_freevars,
        "cellvars": code.co_cellvars,
    }


def code_digest(code: CodeType) -> str:
    # Serialization only: no eval, exec, marshal loading or handler invocation.
    return checksum(canonical(_code(code)))
