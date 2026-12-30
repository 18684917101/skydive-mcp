.PHONY: setup check register unregister
setup: build/SkydiveAX build/Capture build/Observe build/Caption
	uv sync --frozen

build/SkydiveAX: SkydiveAX.swift
	mkdir -p build
	xcrun swiftc "$<" -o "$@.new"
	mv "$@.new" "$@"

check: setup
	$(MAKE) test
	.venv/bin/python check_mcp.py

register: check
	.venv/bin/python register.py
	.venv/bin/python check_codex.py

unregister:
	.venv/bin/python register.py --remove

build/Capture: Capture.swift
	mkdir -p build
	xcrun swiftc -O -parse-as-library "$<" -o "$@.new"
	mv "$@.new" "$@"

build/Observe: $(wildcard Observe*.swift)
	mkdir -p build
	xcrun swiftc -O -parse-as-library $^ -o "$@.new"
	mv "$@.new" "$@"

build/Caption: Caption.swift CaptionFrame.swift ObserveAX.swift
	mkdir -p build
	xcrun swiftc -O -parse-as-library $^ -o "$@.new"
	mv "$@.new" "$@"

.PHONY: test demo demo-check
test: build/CaptionFixture
	build/CaptionFixture
	.venv/bin/python -B -m unittest discover -s tests -v

build/CaptionFixture: tests/CaptionFixture.swift CaptionFrame.swift ObserveAX.swift
	mkdir -p build
	xcrun swiftc -parse-as-library $^ -o "$@"

demo:
	python3 -B examples/replay.py

demo-check:
	.venv/bin/python -B examples/replay.py --check
