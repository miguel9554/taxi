# Shared Mate DPI hook for taxi cocotb Makefiles.
#
# Usage: in a tb Makefile, replace
#     include $(shell cocotb-config --makefiles)/Makefile.sim
# with
#     include <relative path to>/mate_dpi.mk
#
# With MATE_DPI=1 (SIM=verilator only), the DUT RTL is replaced by a
# mate-compiled native model behind a generated drop-in module (same module
# name, same interface ports, elaboration-time parameter guards), regenerated
# by mate on every build. Everything is derived from what the tb Makefile
# already declares:
#   DUT             — module the generated drop-in replaces (mate --top)
#   VERILOG_SOURCES — mate compiles these minus the testbench; the file
#                     defining $(DUT) is swapped for the generated module
#   COCOTB_TOPLEVEL — names the testbench file, whose interface
#                     instantiations define the qualified interface
#                     parameters (resolved from the exported PARAM_* vars
#                     by derive_params.py)
# The mate toolchain is staged at <taxi root>/.mate-dist (see
# scripts/stage-taxi-mate-dist.sh in the compiler repo).
#
# Without MATE_DPI, this include is exactly Makefile.sim.

MATE_DPI_MK_DIR := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))

MATE_DPI ?= 0
ifeq ($(MATE_DPI), 1)
ifneq ($(SIM), verilator)
$(error MATE_DPI=1 requires SIM=verilator)
endif

MATE_DIST ?= $(abspath $(MATE_DPI_MK_DIR)/../../.mate-dist)
MATE_GEN_DIR = mate-dpi
MATE_GEN_PKG = $(MATE_GEN_DIR)/$(DUT)_pkg.sv
MATE_GEN_SV  = $(MATE_GEN_DIR)/$(DUT).sv
MATE_GEN_LIB = $(MATE_GEN_DIR)/$(DUT)_dpi.a

# Snapshot before VERILOG_SOURCES is rewritten below.
MATE_RTL_SOURCES := $(filter-out $(COCOTB_TOPLEVEL).sv %/$(COCOTB_TOPLEVEL).sv,$(VERILOG_SOURCES))
MATE_DUT_RTL := $(filter $(DUT).sv %/$(DUT).sv,$(MATE_RTL_SOURCES))
MATE_DOMAINS := $(firstword $(foreach f,$(MATE_DUT_RTL),$(wildcard $(patsubst %.sv,%.domains.yaml,$(f)))))

VERILOG_SOURCES := $(filter-out $(DUT).sv %/$(DUT).sv,$(VERILOG_SOURCES)) $(MATE_GEN_PKG) $(MATE_GEN_SV)
COMPILE_ARGS += --timing -Wno-TIMESCALEMOD -LDFLAGS $(abspath $(MATE_GEN_LIB))
endif

include $(shell cocotb-config --makefiles)/Makefile.sim

ifeq ($(MATE_DPI), 1)
.PHONY: mate_dpi_gen
mate_dpi_gen:
	mkdir -p $(MATE_GEN_DIR)
	$(MATE_DIST)/bin/mate \
		--dpi-lib \
		--top $(DUT) \
		$(if $(MATE_DOMAINS),--domains $(MATE_DOMAINS),--infer-top-domains) \
		--params "$$(python3 $(MATE_DPI_MK_DIR)derive_params.py $(COCOTB_TOPLEVEL).sv)" \
		--output-dir $(MATE_GEN_DIR) \
		--module-name $(DUT) \
		--function-prefix mate_$(DUT) \
		--dpi-out-lib $(MATE_GEN_LIB) \
		--dpi-include-dirs $(MATE_DIST)/include/mate-src,$(MATE_DIST)/include/ieee1800 \
		--dpi-link-libs $(MATE_DIST)/lib/libmate-abi-native.a \
		$(MATE_RTL_SOURCES)

$(MATE_GEN_PKG) $(MATE_GEN_SV) $(MATE_GEN_LIB): mate_dpi_gen
endif
