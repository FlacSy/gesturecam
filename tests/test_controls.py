from __future__ import annotations

from gesturecam.vision import controls

# real v4l2-ctl output
SAMPLE = """
User Controls

                     brightness 0x00980900 (int)    : min=-64 max=64 step=1 default=0 value=30
                          gamma 0x00980910 (int)    : min=100 max=300 step=1 default=100 value=220
        white_balance_automatic 0x0098090c (bool)   : default=1 value=1
           power_line_frequency 0x00980918 (menu)   : min=0 max=2 default=1 value=1 (50 Hz)
                                0: Disabled
                                1: 50 Hz
                                2: 60 Hz

Camera Controls

                  auto_exposure 0x009a0901 (menu)   : min=0 max=3 default=3 value=1 (Manual Mode)
                                1: Manual Mode
                                3: Aperture Priority Mode
         exposure_time_absolute 0x009a0902 (int)    : min=3 max=2047 step=1 default=166 value=300 inactive
"""


def test_parse_v4l2_ctl_output():
    parsed = {c.name: c for c in controls.parse(SAMPLE)}
    assert parsed["brightness"].minimum == -64 and parsed["brightness"].value == 30
    assert parsed["white_balance_automatic"].kind == "bool"
    assert parsed["power_line_frequency"].menu == {0: "Disabled", 1: "50 Hz", 2: "60 Hz"}
    assert parsed["auto_exposure"].menu[3] == "Aperture Priority Mode"
    assert parsed["exposure_time_absolute"].inactive


def test_auto_controls_go_first(monkeypatch):
    calls = []
    monkeypatch.setattr(controls, "available", lambda: True)
    monkeypatch.setattr(
        controls, "_run", lambda *a: calls.append(a[-1]) or type("R", (), {"returncode": 0})()
    )
    controls.apply("0", {"exposure_time_absolute": 300, "auto_exposure": 1})
    assert calls == ["auto_exposure=1", "exposure_time_absolute=300"]


def test_device_path():
    assert controls.device_path("2") == "/dev/video2"
    assert controls.device_path("http://phone:4747/video") is None
