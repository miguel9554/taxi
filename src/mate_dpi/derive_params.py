"""Derive mate --params interface bindings from a cocotb testbench.

Convention-based: taxi testbenches instantiate the DUT's interfaces as

    taxi_apb_if #(
        .DATA_W(S_DATA_W),
        ...
    ) s_apb();

with instance names matching the DUT's interface port names, and parameter
values that are either plain TB parameter identifiers or integer literals.
This module extracts those bindings ("s_apb.DATA_W" -> "S_DATA_W") so the
qualified interface parameters passed to mate never have to be written by
hand. Anything outside the convention (expressions, computed values) is
rejected loudly rather than guessed at.

CLI mode resolves each TB parameter through a PARAM_<name> environment
variable (the taxi Makefiles export exactly those) and prints the finished
mate --params string:

    python3 derive_params.py test_taxi_apb_adapter.sv
"""

import os
import re
import sys

_COMMENT_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)

# `<iface> #( <param connections> ) <inst> ();` — the empty port list is what
# distinguishes an interface instantiation from a module instantiation.
_IFACE_INST_RE = re.compile(
    r"\b(?P<iface>\w+)\s*#\s*\((?P<params>[^;]*?)\)\s*(?P<inst>\w+)\s*\(\s*\)\s*;",
    re.DOTALL,
)

_PARAM_CONN_RE = re.compile(r"\.(?P<param>\w+)\s*\(\s*(?P<value>[^()]*?)\s*\)")

_IDENT_RE = re.compile(r"[A-Za-z_]\w*")
_INT_RE = re.compile(r"\d+")


def derive_interface_param_bindings(tb_text):
    """Return {"<inst>.<PARAM>": "<TB parameter name or integer literal>"}."""
    text = _COMMENT_RE.sub("", tb_text)
    bindings = {}
    for inst_match in _IFACE_INST_RE.finditer(text):
        inst = inst_match.group("inst")
        params_blob = inst_match.group("params")
        conns = list(_PARAM_CONN_RE.finditer(params_blob))
        if not conns:
            raise ValueError(
                f"interface instance '{inst}': no named parameter connections "
                "found; only .NAME(value) connections are supported")
        for conn in conns:
            value = conn.group("value").strip()
            if not (_IDENT_RE.fullmatch(value) or _INT_RE.fullmatch(value)):
                raise ValueError(
                    f"interface instance '{inst}', parameter "
                    f"'{conn.group('param')}': value '{value}' is not a plain "
                    "TB parameter name or integer literal; extend the "
                    "convention or bind it explicitly")
            bindings[f"{inst}.{conn.group('param')}"] = value
    if not bindings:
        raise ValueError("no interface instantiations found in testbench")
    return bindings


def resolve_bindings(bindings, tb_params):
    """Substitute TB parameter values; integer literals pass through."""
    resolved = {}
    for qualified, value in bindings.items():
        if _INT_RE.fullmatch(value):
            resolved[qualified] = value
        elif value in tb_params:
            resolved[qualified] = str(tb_params[value])
        else:
            raise KeyError(
                f"'{qualified}' binds to TB parameter '{value}', which has no "
                "value (expected it among the test parameters)")
    return resolved


def mate_params_string(bindings, tb_params):
    resolved = resolve_bindings(bindings, tb_params)
    return ",".join(f"{k}={v}" for k, v in resolved.items())


def main(argv):
    if len(argv) != 2:
        print(f"usage: {argv[0]} <testbench.sv>", file=sys.stderr)
        return 1
    with open(argv[1]) as f:
        bindings = derive_interface_param_bindings(f.read())
    env_params = {
        name.removeprefix("PARAM_"): value
        for name, value in os.environ.items() if name.startswith("PARAM_")
    }
    print(mate_params_string(bindings, env_params))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
