from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class ImageExportTemplate:
    name: str
    scale: int = 3
    transparent: bool = False
    include_axes: bool = False
    background: str = "white"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class RotationFramePlan:
    directory: Path
    prefix: str = "frame"
    frames: int = 36
    scale: int = 3
    transparent: bool = False
    degrees: float = 360.0

    def frame_paths(self) -> list[Path]:
        n = max(1, int(self.frames))
        prefix = self.prefix or "frame"
        return [self.directory / f"{prefix}_{idx + 1:04d}.png" for idx in range(n)]

    def azimuths(self) -> list[float]:
        n = max(1, int(self.frames))
        return [float(self.degrees) * idx / n for idx in range(n)]

    def to_manifest(self) -> dict:
        return {
            "directory": str(self.directory),
            "prefix": self.prefix,
            "frames": int(self.frames),
            "scale": int(self.scale),
            "transparent": bool(self.transparent),
            "degrees": float(self.degrees),
            "paths": [str(p) for p in self.frame_paths()],
        }


@dataclass(frozen=True)
class AnimationExportPlan:
    kind: str
    frame_count: int
    fps: int = 24
    output_name: str = "animation"
    optional_writer: str = "imageio"

    def is_video_writer_required(self) -> bool:
        return self.optional_writer == "imageio"


def default_image_templates() -> dict[str, ImageExportTemplate]:
    return {
        "screen": ImageExportTemplate("screen", 1, False, True, "white"),
        "publication_png": ImageExportTemplate("publication_png", 4, True, False, "transparent"),
        "poster": ImageExportTemplate("poster", 6, False, False, "white"),
    }
