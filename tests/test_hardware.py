import sys
import types

from forgepath.core.hardware import (
    collect_hardware_info,
    detect_gpus,
    get_cpu_info,
    recommend_profile,
)


def test_get_cpu_info_has_cores():
    info = get_cpu_info()
    assert "logical_cores" in info
    assert "available_cores" in info
    # may be None in weird envs, but usually int
    if info["logical_cores"] is not None:
        assert info["logical_cores"] >= 1


def test_detect_gpus_not_installed(monkeypatch):
    # ensure import fails
    import builtins

    monkeypatch.delitem(sys.modules, "gpu_detector", raising=False)
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "gpu_detector":
            raise ImportError("nope")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    res = detect_gpus()
    assert res.error == "not_installed"
    assert list(res) == []


def test_detect_gpus_with_fake_detector(monkeypatch):
    fake_mod = types.SimpleNamespace()

    class G:
        name = "Test GPU"
        vendor = "NVIDIA"
        memory_mb = 8192
        driver_version = "1.0"

    fake_mod.detect = lambda: [G()]
    monkeypatch.setitem(sys.modules, "gpu_detector", fake_mod)
    res = detect_gpus()
    assert res.error is None
    assert len(res) == 1
    assert res.gpus[0].vram_gb == 8.0


def test_recommend_profile_cloud_first():
    hw = {"gpus": [], "memory": {"total_mb": 8192, "available_mb": 4096}}
    rec = recommend_profile(hw)
    assert rec["profile"] == "cloud_first"


def test_collect_hardware_info_shape(monkeypatch):
    import builtins

    monkeypatch.delitem(sys.modules, "gpu_detector", raising=False)
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "gpu_detector":
            raise ImportError("nope")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    hw = collect_hardware_info()
    assert "system" in hw
    assert "cpu" in hw
    assert "memory" in hw
    assert "gpus" in hw
    assert "recommendation" in hw
    assert hw["gpu_detection_error"] == "not_installed"
