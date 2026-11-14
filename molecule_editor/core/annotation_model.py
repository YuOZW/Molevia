from __future__ import annotations

"""GUI-neutral annotation/callout model for publication-oriented scenes."""

from dataclasses import asdict, dataclass, field
from typing import Any, Literal
from uuid import uuid4

AnchorKind = Literal["atom", "bond", "contact", "position", "legend"]
AnnotationKind = Literal["label", "arrow", "distance", "angle", "callout", "legend"]


@dataclass(frozen=True)
class AnnotationAnchor:
    kind: AnchorKind
    atom_index: int | None = None
    atom_indices: tuple[int, ...] = ()
    position: tuple[float, float, float] | None = None
    contact_id: str = ""

    def __post_init__(self) -> None:
        if self.kind == "atom" and self.atom_index is None:
            raise ValueError("atom annotations require atom_index")
        if self.kind == "bond" and len(self.atom_indices) != 2:
            raise ValueError("bond annotations require exactly two atom_indices")
        if self.kind == "position" and self.position is None:
            raise ValueError("position annotations require a 3D position")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AnnotationAnchor":
        return cls(
            kind=str(data.get("kind", "position")),  # type: ignore[arg-type]
            atom_index=data.get("atom_index"),
            atom_indices=tuple(int(x) for x in data.get("atom_indices", ()) if x is not None),
            position=tuple(float(x) for x in data["position"]) if isinstance(data.get("position"), (list, tuple)) else None,
            contact_id=str(data.get("contact_id", "")),
        )


@dataclass(frozen=True)
class AnnotationStyle:
    color: tuple[float, float, float] = (0.05, 0.05, 0.05)
    opacity: float = 1.0
    font_size: int = 14
    line_width: float = 1.5
    show_background: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "opacity", max(0.0, min(1.0, float(self.opacity))))
        object.__setattr__(self, "font_size", max(4, min(72, int(self.font_size))))
        object.__setattr__(self, "line_width", max(0.25, min(12.0, float(self.line_width))))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AnnotationStyle":
        return cls(
            color=tuple(float(x) for x in data.get("color", (0.05, 0.05, 0.05)))[:3],
            opacity=float(data.get("opacity", 1.0)),
            font_size=int(data.get("font_size", 14)),
            line_width=float(data.get("line_width", 1.5)),
            show_background=bool(data.get("show_background", True)),
        )


@dataclass(frozen=True)
class AnnotationItem:
    annotation_id: str
    kind: AnnotationKind
    text: str
    anchor: AnnotationAnchor
    style: AnnotationStyle = field(default_factory=AnnotationStyle)
    offset_px: tuple[float, float] = (10.0, -10.0)
    visible: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["anchor"] = self.anchor.to_dict()
        data["style"] = self.style.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AnnotationItem":
        return cls(
            annotation_id=str(data.get("annotation_id") or uuid4().hex),
            kind=str(data.get("kind", "label")),  # type: ignore[arg-type]
            text=str(data.get("text", "")),
            anchor=AnnotationAnchor.from_dict(data.get("anchor", {"kind": "position", "position": (0.0, 0.0, 0.0)})),
            style=AnnotationStyle.from_dict(data.get("style", {})),
            offset_px=tuple(float(x) for x in data.get("offset_px", (10.0, -10.0)))[:2],
            visible=bool(data.get("visible", True)),
            metadata=dict(data.get("metadata", {})) if isinstance(data.get("metadata", {}), dict) else {},
        )


@dataclass(frozen=True)
class AnnotationLayer:
    annotations: tuple[AnnotationItem, ...] = ()

    def add(self, item: AnnotationItem) -> "AnnotationLayer":
        existing = [ann for ann in self.annotations if ann.annotation_id != item.annotation_id]
        return AnnotationLayer(tuple(existing + [item]))

    def remove(self, annotation_id: str) -> "AnnotationLayer":
        return AnnotationLayer(tuple(ann for ann in self.annotations if ann.annotation_id != annotation_id))

    def visible_items(self) -> tuple[AnnotationItem, ...]:
        return tuple(ann for ann in self.annotations if ann.visible)

    def to_dict(self) -> dict[str, Any]:
        return {"annotations": [ann.to_dict() for ann in self.annotations]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AnnotationLayer":
        raw = data.get("annotations", []) if isinstance(data, dict) else []
        return cls(tuple(AnnotationItem.from_dict(item) for item in raw if isinstance(item, dict)))


def new_atom_label(atom_index: int, text: str, *, annotation_id: str | None = None) -> AnnotationItem:
    return AnnotationItem(
        annotation_id=annotation_id or uuid4().hex,
        kind="label",
        text=text,
        anchor=AnnotationAnchor("atom", atom_index=int(atom_index)),
    )


def new_position_callout(position: tuple[float, float, float], text: str, *, annotation_id: str | None = None) -> AnnotationItem:
    return AnnotationItem(
        annotation_id=annotation_id or uuid4().hex,
        kind="callout",
        text=text,
        anchor=AnnotationAnchor("position", position=position),
    )
