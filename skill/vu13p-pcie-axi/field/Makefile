# Run from a workspace. Paths passed explicitly are relative to field/.
PYTHON ?= python3
NAME ?= dev
RTL ?= ../myip/rtl
TB ?= ../myip/tb.sv
SIM ?= auto
DEFINE ?=
KIT ?=
OUT ?= ../build/field
SIM_OUT ?= ../build/sim
export NAME RTL TB SIM DEFINE KIT OUT SIM_OUT
LAB := $(PYTHON) -B ../lab.py

.PHONY: help sim sim-user module verify-module import-base base
help:
	@$(LAB) guide

sim:
	$(LAB) sim loop --sim "$$SIM" --rtl examples --tb sim/tb.sv --define LOOPBACK --out "$$SIM_OUT"
	$(LAB) sim xor --sim "$$SIM" --rtl examples --tb sim/tb.sv --out "$$SIM_OUT"

sim-user:
	$(LAB) sim "$$NAME" --sim "$$SIM" --rtl "$$RTL" --tb "$$TB" --define "$$DEFINE" --out "$$SIM_OUT"

module:
	$(LAB) build "$$NAME" --rtl "$$RTL" --define "$$DEFINE" --out "$$OUT"

verify-module:
	$(LAB) verify --name "$$NAME" --out "$$OUT"

import-base:
	test -n "$$KIT" && $(LAB) import-base --kit "$$KIT" --out "$$OUT"

base:
	$(LAB) base --out "$$OUT"
