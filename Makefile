PYTHON ?= python3
GRAPHIFY := .venv-graphify/bin/graphify

.PHONY: graph docs
graph: .venv-graphify/.installed
	$(GRAPHIFY) update .

docs: graph
	sphinx-build -b html -W --keep-going docs docs/_build/html
	test -s graphify-out/graph.html
	install -m 644 graphify-out/graph.html docs/_build/html/graph.html

.venv-graphify/.installed: requirements_graphify.txt
	$(PYTHON) -m venv .venv-graphify
	.venv-graphify/bin/python -m pip install -q --only-binary=:all: -r $<
	touch $@
