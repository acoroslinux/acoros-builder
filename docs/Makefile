.PHONY: html check clean
SPHINXBUILD ?= sphinx-build
PYTHON ?= python3

html:
	$(SPHINXBUILD) -W -b html . _build/html

check:
	$(SPHINXBUILD) -E -W -b html . _build/html
	$(PYTHON) ../tools/check-manual.py _build/html

clean:
	$(RM) -r _build
