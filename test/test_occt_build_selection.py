"""Windows automatic OCCT selection, exercised without a compiler or a local OCCT install."""

import importlib.util
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest


@pytest.fixture
def backend(tmp_path, monkeypatch):
    # scikit-build-core lives in the isolated PEP 517 environment. These tests
    # exercise only prefix selection and must not require it at SDK runtime.
    package = ModuleType("scikit_build_core")
    package.build = ModuleType("scikit_build_core.build")
    monkeypatch.setitem(sys.modules, package.__name__, package)
    monkeypatch.setitem(sys.modules, package.build.__name__, package.build)
    path = Path(__file__).resolve().parents[1] / "tools/build_backend/scad_build.py"
    spec = importlib.util.spec_from_file_location("scad_build", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.delenv("SCAD_OCCT_PREFIX", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(module, "_has_msvc", lambda: False)
    monkeypatch.setattr(module, "_MINGW_PREFIXES", (tmp_path / "older", tmp_path / "current"))
    return module


def install(prefix, signature=None):
    (prefix / "lib/cmake/opencascade").mkdir(parents=True)
    if signature is not None:
        stamp = prefix / "share/simplecadapi/occt-recipe.sha256"
        stamp.parent.mkdir(parents=True)
        stamp.write_bytes(signature.encode("ascii") + b"\r\n")


@pytest.mark.parametrize("stale", [None, "0" * 64])
def test_implicit_prefix_must_match_recipe(backend, stale):
    first, second = backend._MINGW_PREFIXES
    install(first, stale)
    assert backend._find_occt() is None
    install(second, backend._occt_recipe())
    assert backend._find_occt() == second


def test_toolchain_cache_takes_priority_and_msvc_ignores_mingw(backend, monkeypatch):
    recipe = backend._occt_recipe()
    install(backend._MINGW_PREFIXES[0], recipe)
    cache = backend._occt_cache_dir(recipe)
    install(cache, recipe)
    assert backend._find_occt() == cache
    monkeypatch.setattr(backend, "_has_msvc", lambda: True)
    assert backend._find_occt() is None
    assert backend._occt_cache_dir(recipe) != cache


def test_explicit_prefix_requires_a_cmake_installation(backend, tmp_path, monkeypatch):
    custom = tmp_path / "control"
    monkeypatch.setenv("SCAD_OCCT_PREFIX", str(custom))
    with pytest.raises(RuntimeError, match="SCAD_OCCT_PREFIX"):
        backend._find_occt()
    install(custom)
    assert backend._find_occt() == custom


def test_source_build_rejects_other_versions_before_downloading(backend, tmp_path):
    tool = backend.REPO / "src/cpp/tools/build_occt.py"
    prefix = tmp_path / "prefix"
    result = subprocess.run(
        [sys.executable, str(tool), "--prefix", str(prefix), "--tag", "V7_9_3"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 2
    assert "requires V8_0_2" in result.stderr
    assert backend.OCCT_TAG == "V8_0_2"
    assert not prefix.exists()
