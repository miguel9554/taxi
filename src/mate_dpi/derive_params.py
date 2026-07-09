"""Derive mate --params interface bindings from a cocotb testbench.

Convention-based: taxi testbenches instantiate the DUT's interfaces as

    taxi_apb_if #(
        .DATA_W(DATA_W),
        .ADDR_W(ADDR_W+16),
        ...
    ) s_apb();

or, sharing one parameter block across several instances,

    taxi_apb_if #( ... ) s_apb_a(), s_apb_b();

with instance names matching the DUT's interface port names. Parameter values
are integer expressions over the testbench's own parameters (a bare identifier
and an integer literal are the common cases; simple arithmetic like `ADDR_W+16`
is also allowed). This module extracts those bindings ("s_apb.DATA_W" ->
"DATA_W", "s_apb.ADDR_W" -> "ADDR_W+16") so the qualified interface parameters
passed to mate never have to be written by hand.

Array interface instances (`m_apb[M_CNT]()`) are skipped: mate does not support
arrayed interface ports, so there is no single qualified port to bind — the
mate run fails loudly on the array port itself, which is the informative error.

CLI mode resolves each testbench parameter through a PARAM_<name> environment
variable (the taxi Makefiles export exactly those) and prints the finished
mate --params string:

    python3 derive_params.py test_taxi_apb_adapter.sv
"""

import ast
import operator
import os
import re
import sys

_COMMENT_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)

# `<iface> #( <param connections> ) <inst-list> ;` where <inst-list> is one or
# more `name()` / `name[dims]()` separated by commas. The empty port list `()`
# is what distinguishes an interface instantiation from a module instantiation.
# The `.*?` on params is anchored by the required instance-list tail, so it
# correctly spans the nested parens of `.NAME(expr)` connections.
_IFACE_INST_RE = re.compile(
    r"\b(?P<iface>\w+)\s*#\s*\((?P<params>.*?)\)\s*"
    r"(?P<insts>\w+\s*(?:\[[^\]]*\])?\s*\(\s*\)"
    r"(?:\s*,\s*\w+\s*(?:\[[^\]]*\])?\s*\(\s*\))*)\s*;",
    re.DOTALL,
)

_PARAM_CONN_RE = re.compile(r"\.(?P<param>\w+)\s*\(\s*(?P<value>[^()]*(?:\([^()]*\)[^()]*)*?)\s*\)")

# `name` or `name[dims]`, one instance in the shared instance list.
_INST_RE = re.compile(r"(?P<name>\w+)\s*(?P<array>\[[^\]]*\])?\s*\(\s*\)")

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.floordiv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def derive_interface_param_bindings(tb_text):
    """Return {"<inst>.<PARAM>": "<value expression>"} for scalar instances."""
    text = _COMMENT_RE.sub("", tb_text)
    bindings = {}
    found_any = False
    for inst_match in _IFACE_INST_RE.finditer(text):
        found_any = True
        conns = list(_PARAM_CONN_RE.finditer(inst_match.group("params")))
        insts = list(_INST_RE.finditer(inst_match.group("insts")))
        scalar_names = [m.group("name") for m in insts if not m.group("array")]
        for name in scalar_names:
            if not conns:
                raise ValueError(
                    f"interface instance '{name}': no named parameter "
                    "connections found; only .NAME(value) connections are "
                    "supported")
            for conn in conns:
                bindings[f"{name}.{conn.group('param')}"] = conn.group("value").strip()
    if not found_any:
        raise ValueError("no interface instantiations found in testbench")
    return bindings


def _eval_expr(text, params):
    """Evaluate a restricted integer expression over the testbench params."""
    try:
        node = ast.parse(text, mode="eval").body
    except SyntaxError as exc:
        raise ValueError(f"cannot parse parameter value '{text}': {exc}") from exc

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, int):
            return n.value
        if isinstance(n, ast.Name):
            if n.id not in params:
                raise KeyError(
                    f"parameter value '{text}' references '{n.id}', which has "
                    "no value (expected it among the test parameters)")
            return int(params[n.id])
        if isinstance(n, ast.BinOp) and type(n.op) in _BINOPS:
            return _BINOPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        raise ValueError(
            f"parameter value '{text}' is not a supported integer expression "
            "(allowed: test parameter names, integer literals, + - * / % **)")

    return ev(node)


def resolve_bindings(bindings, tb_params):
    return {q: str(_eval_expr(v, tb_params)) for q, v in bindings.items()}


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
