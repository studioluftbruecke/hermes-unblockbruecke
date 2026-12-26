"""After an update the page's routes run the new code without a restart of Hermes."""
import importlib.util
import json
import re
import shutil
import sys

import pytest
from ub_fakes import ROOT


@pytest.fixture
def installed(tmp_path):
    """A copy of the plugin folder an update may write to; modules imported from it are dropped again."""
    before = set(sys.modules)
    folder = tmp_path / "unblockbruecke"
    shutil.copytree(ROOT, folder, ignore=shutil.ignore_patterns("node_modules", "__pycache__", "tests"))
    yield folder
    for name in set(sys.modules) - before:
        if str(folder) in str(getattr(sys.modules[name], "__file__", "")):
            del sys.modules[name]


def mount(folder):
    """Import plugin_api.py as Hermes does: always under the same name, evicted before a remount."""
    name = "hermes_dashboard_plugin_unblockbruecke"
    spec = importlib.util.spec_from_file_location(name, folder / "dashboard" / "plugin_api.py")
    module = sys.modules[name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_remount_after_an_update_runs_the_new_code_and_open_requests_keep_the_old(installed):
    pytest.importorskip("fastapi")
    plugin_of = lambda api: json.loads(api.health().body)["plugin"]  # noqa: E731
    old = mount(installed)
    assert plugin_of(old) == "unblockbruecke"
    source = (installed / "api.py").read_text(encoding="utf-8")
    assert source.count('"plugin": "unblockbruecke"') == 1
    (installed / "api.py").write_text(source.replace('"plugin": "unblockbruecke"', '"plugin": "updated"'), encoding="utf-8")
    new = mount(installed)
    assert plugin_of(new) == "updated"
    assert plugin_of(old) == "unblockbruecke"


def test_the_dashboard_manifest_carries_the_plugins_version():
    """Hermes remounts the routes when a file in dashboard/ changed; the version there changes with each release."""
    manifest = json.loads((ROOT / "dashboard" / "manifest.json").read_text(encoding="utf-8"))
    version = re.search(r'(?m)^version: "([^"]+)"', (ROOT / "plugin.yaml").read_text(encoding="utf-8")).group(1)
    assert manifest["version"] == version
