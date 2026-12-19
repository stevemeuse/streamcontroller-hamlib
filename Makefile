# Hamlib for StreamController: developer shortcuts.

PLUGIN_ID   := com_stevemeuse_Hamlib
FLATPAK_ID  := com.core447.StreamController
PLUGIN_DIR  := $(HOME)/.var/app/$(FLATPAK_ID)/data/plugins
PYTHON      ?= python3

.PHONY: test lint install uninstall restart thumbnail logs

test:
	$(PYTHON) -m unittest discover -s tests -v

lint:
	ruff check .

# Link this checkout into StreamController's plugin folder, so edits here are what
# StreamController loads (after `make restart`).
install:
	@if [ -e "$(PLUGIN_DIR)/$(PLUGIN_ID)" ] && [ ! -L "$(PLUGIN_DIR)/$(PLUGIN_ID)" ]; then \
		echo "$(PLUGIN_DIR)/$(PLUGIN_ID) exists and is not a link: move it away first"; exit 1; fi
	ln -sfn "$(CURDIR)" "$(PLUGIN_DIR)/$(PLUGIN_ID)"
	@echo "Linked. Run 'make restart' to load it."

uninstall:
	@if [ -L "$(PLUGIN_DIR)/$(PLUGIN_ID)" ]; then rm "$(PLUGIN_DIR)/$(PLUGIN_ID)"; echo "Unlinked."; fi

# Restart StreamController the way its autostart entry starts it (in the background).
restart:
	-flatpak kill $(FLATPAK_ID)
	sleep 2
	setsid -f flatpak run --command=/app/bin/launch.sh $(FLATPAK_ID) --daemon-only >/dev/null 2>&1

thumbnail:
	flatpak run --command=python3 $(FLATPAK_ID) tools/make_thumbnail.py

logs:
	grep -i -E "hamlib|rigctld|$(PLUGIN_ID)" $(HOME)/.var/app/$(FLATPAK_ID)/data/logs/logs.log | tail -40
