"""Mate DPI backend for taxi cocotb tests (cocotb-test / pytest flow).

With MATE_DPI=1, the DUT RTL is replaced by a mate-compiled native model.
On every build, ``mate --dpi-lib`` consumes the *original* RTL sources and
emits into ``sim_build/mate-dpi``:

- ``<dut>.sv``: a drop-in module with the DUT's exact name and interface
  ports, guarded by elaboration-time parameter checks
- ``<dut>_pkg.sv``: the DPI-C import package
- ``<dut>_dpi.a``: the compiled native model, linked into the Verilator build

Without MATE_DPI, ``run()`` is a pass-through to ``cocotb_test.simulator``.

The mate toolchain is expected at ``<taxi root>/.mate-dist`` (override with
the MATE_DIST env var); stage it from the compiler repo with
``scripts/stage-taxi-mate-dist.sh``.
"""

from dataclasses import dataclass, field
import os
from pathlib import Path

import cocotb_test.simulator
import pytest

TAXI_ROOT = Path(__file__).resolve().parents[2]


def env_enabled(name="MATE_DPI"):
    value = os.getenv(name, "0").strip().lower()
    return value not in {"", "0", "false", "no", "off"}


def mate_dist_dir():
    return Path(os.getenv("MATE_DIST", str(TAXI_ROOT / ".mate-dist")))


@dataclass(frozen=True)
class MateDpiConfig:
    # Module name the generated drop-in replaces (and mate's --top).
    dut: str
    # RTL file defining the DUT; removed from the Verilator build.
    dut_source: str
    # Sources mate compiles: the DUT plus the interface definitions it uses.
    rtl_sources: list[str]
    # mate --params entries: qualified interface parameter (e.g.
    # "s_apb.DATA_W") -> cocotb-test parameter name (e.g. "S_DATA_W").
    param_map: dict[str, str]
    # Parameter combos mate is known to compile today; others pytest.skip.
    supported_parameters: dict[str, object] = field(default_factory=dict)
    env_var: str = "MATE_DPI"
    skip_message: str = "Mate DPI backend does not support this parameter set yet"


class MateVerilator(cocotb_test.simulator.Verilator):
    """Verilator runner that regenerates the mate DPI model on every build."""

    def __init__(self, *argv, mate_config, **kwargs):
        self.mate = mate_config
        dut = mate_config.dut

        self.mate_gen_dir = os.path.abspath(
            os.path.join(kwargs.get("sim_build", "sim_build"), "mate-dpi"))
        self.mate_pkg_sv = os.path.join(self.mate_gen_dir, f"{dut}_pkg.sv")
        self.mate_top_sv = os.path.join(self.mate_gen_dir, f"{dut}.sv")
        self.mate_lib = os.path.join(self.mate_gen_dir, f"{dut}_dpi.a")

        dut_source = os.path.abspath(mate_config.dut_source)
        sources = list(kwargs.get("verilog_sources") or [])
        filtered = [s for s in sources if os.path.abspath(s) != dut_source]
        if len(filtered) == len(sources):
            raise ValueError(
                f"Mate DPI: dut_source '{dut_source}' not found in verilog_sources")
        kwargs["verilog_sources"] = [self.mate_pkg_sv, self.mate_top_sv] + filtered

        compile_args = list(kwargs.get("compile_args") or [])
        compile_args += ["--timing", "-Wno-TIMESCALEMOD", "-LDFLAGS", self.mate_lib]
        kwargs["compile_args"] = compile_args

        super().__init__(*argv, **kwargs)

    def _mate_command(self):
        dist = mate_dist_dir()
        mate_bin = dist / "bin" / "mate"
        if not mate_bin.is_file():
            raise FileNotFoundError(
                f"Mate toolchain not staged at '{dist}'; run "
                "scripts/stage-taxi-mate-dist.sh in the compiler repo")

        missing = [name for name in self.mate.param_map.values()
                   if name not in self.parameters]
        if missing:
            raise KeyError(f"Mate DPI param_map references unknown parameters: {missing}")
        params = ",".join(f"{iface_param}={self.parameters[tb_param]}"
                          for iface_param, tb_param in self.mate.param_map.items())

        return [
            str(mate_bin),
            "--dpi-lib",
            "--top", self.mate.dut,
            "--infer-top-domains",
            "--params", params,
            "--output-dir", self.mate_gen_dir,
            "--module-name", self.mate.dut,
            "--function-prefix", f"mate_{self.mate.dut}",
            "--dpi-out-lib", self.mate_lib,
            "--dpi-include-dirs",
            f"{dist / 'include' / 'mate-src'},{dist / 'include' / 'ieee1800'}",
            "--dpi-link-libs", str(dist / "lib" / "libmate-abi-native.a"),
        ] + [os.path.abspath(s) for s in self.mate.rtl_sources]

    def build_command(self):
        os.makedirs(self.mate_gen_dir, exist_ok=True)
        return [self._mate_command()] + super().build_command()


def run(*, mate_config=None, **kwargs):
    if mate_config is None or not env_enabled(mate_config.env_var):
        return cocotb_test.simulator.run(**kwargs)

    simulator = kwargs.pop("simulator", "verilator")
    if simulator != "verilator":
        raise ValueError("Mate DPI cocotb backend supports simulator='verilator' only")

    parameters = kwargs.get("parameters") or {}
    for name, expected in mate_config.supported_parameters.items():
        actual = parameters.get(name)
        if actual != expected:
            pytest.skip(f"{mate_config.skip_message}: {name}={actual!r}, "
                        f"expected {expected!r}")

    return MateVerilator(mate_config=mate_config, **kwargs).run()
