from __future__ import annotations

import pytest

from molecule_editor.core.coordinate_text_parser import CoordinateTextParseError, parse_coordinate_text


def test_coordinate_apply_error_message_lists_supported_formats_1_1_183() -> None:
    with pytest.raises(CoordinateTextParseError) as exc_info:
        parse_coordinate_text("this is not coordinate data\njust prose\n", preferred_format="cif")

    message = str(exc_info.value)
    assert "座標テキストを解釈できませんでした" in message
    assert "対応形式:" in message
    assert "XYZ" in message
    assert "Gaussian orientation table" in message
    assert "PDB" in message
    assert "MOL V2000" in message
    assert "CIF Cartesian" in message
