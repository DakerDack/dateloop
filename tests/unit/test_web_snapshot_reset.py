"""Regression: changing or clearing the image must clear the stale snapshot."""

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "apps" / "web" / "app.py"


def load_reset():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "reset_prediction"
    )
    namespace = {}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace["reset_prediction"]


def test_reset_clears_old_result_and_snapshot():
    reset = load_reset()

    image_out, info, snapshot, feedback = reset(object())
    assert image_out is None
    assert snapshot is None
    assert feedback == ""
    assert "重新" in info

    image_out, info, snapshot, feedback = reset(None)
    assert image_out is None
    assert snapshot is None
    assert feedback == ""
    assert "清空" in info


def test_image_change_is_wired_to_reset_with_snapshot_output():
    source = SOURCE.read_text(encoding="utf-8")
    assert "image_in.change(" in source
    assert "reset_prediction" in source
    # The change handler must clear the state that submit_feedback reads.
    assert "outputs=[image_out, info, snapshot_state, feedback_status]" in source
