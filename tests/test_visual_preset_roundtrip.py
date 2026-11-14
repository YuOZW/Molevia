from molecule_editor.core.visual_presets import CameraState, VisualPreset, builtin_visual_presets, get_visual_preset


class DummyCamera:
    def __init__(self) -> None:
        self.position = (1.0, 2.0, 3.0)
        self.focal = (0.0, 0.0, 0.0)
        self.up = (0.0, 1.0, 0.0)
        self.scale = 4.0
        self.clip = (0.1, 100.0)

    def GetPosition(self):
        return self.position

    def GetFocalPoint(self):
        return self.focal

    def GetViewUp(self):
        return self.up

    def GetParallelScale(self):
        return self.scale

    def GetClippingRange(self):
        return self.clip

    def SetPosition(self, *value):
        self.position = tuple(value)

    def SetFocalPoint(self, *value):
        self.focal = tuple(value)

    def SetViewUp(self, *value):
        self.up = tuple(value)

    def SetParallelScale(self, value):
        self.scale = float(value)

    def SetClippingRange(self, *value):
        self.clip = tuple(value)


def test_builtin_visual_presets_exist() -> None:
    presets = builtin_visual_presets()
    assert {"gaussview", "chemcraft", "mercury", "publication"}.issubset(presets)
    assert get_visual_preset("publication").outline_emphasis is True


def test_visual_preset_roundtrip_with_camera() -> None:
    preset = VisualPreset("custom", "Custom", camera=CameraState((1, 2, 3), (0, 0, 0), (0, 1, 0), 5.0, (0.1, 50.0)))
    loaded = VisualPreset.from_dict(preset.to_dict())
    assert loaded == preset
