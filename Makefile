# Version comes from the latest tag, e.g. v1.2.0; override with `make dist VERSION=...`.
VERSION ?= $(shell git describe --tags --always --dirty 2>/dev/null || echo dev)
NAME    := alamo-showtimes
DIST    := dist
ZIP     := $(DIST)/$(NAME)-$(VERSION).zip

# Everything a user needs, placed at the top level of the zip.
FILES := alamo_showtimes.star manifest.yaml README.md LICENSE preview.gif preview_64x32.gif

PYTHON ?= python3

.PHONY: all test dist clean

all: test

test:
	$(PYTHON) -m unittest discover -s tests -v

dist: $(ZIP)

$(ZIP): $(FILES)
	@mkdir -p $(DIST)
	rm -f $@
	zip -X -j $@ $(FILES)
	@echo "Created $@"

clean:
	rm -rf $(DIST)
