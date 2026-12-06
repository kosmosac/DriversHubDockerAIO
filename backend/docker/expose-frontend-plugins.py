#!/usr/bin/env python3

from pathlib import Path


path = Path("src/external_plugins/client-config.py")
source = path.read_text(encoding="utf-8")

if 'config["external_plugins"] = list(external_plugins)' in source:
    print("Loaded external plugins are already exposed to the frontend.")
    raise SystemExit(0)

old_signature = "def normalize_client_config(config, plugins, frontend_domain, api_host, source_repositories):"
new_signature = "def normalize_client_config(config, plugins, frontend_domain, api_host, source_repositories, external_plugins):"
if source.count(old_signature) != 1:
    raise RuntimeError("Unsupported client-config normalization signature.")
source = source.replace(old_signature, new_signature, 1)

marker = '    config["api_host"] = api_host\n'
if source.count(marker) != 1:
    raise RuntimeError("Unsupported client-config API host assignment.")
source = source.replace(marker, marker + '    config["external_plugins"] = list(external_plugins)\n', 1)

call_suffix = "app.config.source_repositories)"
replacement = "app.config.source_repositories, app.loaded_external_plugins)"
if source.count(call_suffix) != 2:
    raise RuntimeError("Expected exactly two client-config normalization calls.")
source = source.replace(call_suffix, replacement)

compile(source, str(path), "exec")
path.write_text(source, encoding="utf-8")
print("Exposed loaded external plugins to the frontend configuration.")
