from __future__ import annotations

from molecule_editor.gui.camera_transition import build_camera_transition_plan, normalize_camera_center


def test_per_file_with_saved_camera_pre_applies_state_without_reset() -> None:
    state = {"position": (1.0, 2.0, 3.0), "focal_point": (0.0, 0.0, 0.0)}
    plan = build_camera_transition_plan(policy="per_file", saved_camera_state=state, center_changed=True, center=(9, 9, 9))
    assert plan.reset_camera is False
    assert plan.camera_state is state
    assert plan.view_center is None
    assert plan.applies_pre_scene_camera


def test_per_file_without_saved_camera_resets_after_actor_bounds_exist() -> None:
    plan = build_camera_transition_plan(policy="per_file", saved_camera_state=None, center_changed=True, center=(1, 2, 3))
    assert plan.reset_camera is True
    assert plan.camera_state is None
    assert plan.view_center is None


def test_shared_zoom_restores_shared_state_and_moves_center_before_render() -> None:
    shared = {"position": (10.0, 0.0, 0.0), "focal_point": (0.0, 0.0, 0.0)}
    plan = build_camera_transition_plan(policy="shared_zoom", shared_camera_state=shared, center_changed=True, center=(4, 5, 6))
    assert plan.reset_camera is False
    assert plan.camera_state is shared
    assert plan.view_center == (4.0, 5.0, 6.0)


def test_reset_policy_does_not_pre_apply_center() -> None:
    plan = build_camera_transition_plan(policy="reset", shared_camera_state={"position": (1, 1, 1)}, center_changed=True, center=(4, 5, 6))
    assert plan.reset_camera is True
    assert plan.camera_state is None
    assert plan.view_center is None


def test_invalid_center_is_ignored() -> None:
    assert normalize_camera_center((1, 2)) is None
    assert normalize_camera_center("1,2,3") is None
    plan = build_camera_transition_plan(policy="shared_zoom", center_changed=True, center=(1, "bad", 3))
    assert plan.view_center is None
