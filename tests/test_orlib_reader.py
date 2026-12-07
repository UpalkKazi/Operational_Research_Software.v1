from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from src.ingestion.orlib_reader import OrlibError, build_spec, read_cap
from src.modeling.format_detect import detect_format
from src.services.model_entry import import_upload, parse_structured
from src.solvers.backends import solve_spec

# 2 warehouses, 3 customers; costs are for serving each customer's full demand.
CAP_SMALL = """ 2 3
 capacity 100.
 capacity 120.
 10
 5. 30.
 20
 40. 8.
 15
 6. 9.
"""


def test_detected_without_ai():
    assert detect_format(CAP_SMALL).format == "orlib"
    assert detect_format("maximize profit: 3*x;").format != "orlib"
    assert detect_format("1 2 3 4 5 6 7 8 9").format != "orlib"


def test_counts_match_the_indexed_model():
    spec = build_spec(read_cap(CAP_SMALL))
    stats = spec.stats()
    # m binaries, m*n continuous; n assign + m capacity + m*n link rows
    assert (stats["binary"], stats["continuous"], stats["constraints"]) == (2, 6, 3 + 2 + 6)
    assert spec.constraint_by_uid("cc1").expression.coefficients["y[1]"] == -read_cap(CAP_SMALL).capacity[0]


def test_capacity_placeholder_uses_stated_value():
    inst = read_cap("Replace each capacity placeholder with 30.\n" + CAP_SMALL)
    assert inst.capacity == [30.0, 30.0]
    assert any("as stated" in note for note in inst.notes)
    assert read_cap(CAP_SMALL).capacity == [5000.0, 5000.0]


def test_wrong_number_count_is_reported():
    with pytest.raises(OrlibError, match="Expected"):
        read_cap(CAP_SMALL + " 7\n")


def test_solves_to_hand_checked_optimum():
    # capacity 30 forces both open: y1 serves c1 + c3 (5+6+100), y2 serves c2 (8+120) = 239
    outcome = parse_structured("capacity = 30\n" + CAP_SMALL, "orlib")
    assert outcome.ok and outcome.ampl["indexed"]["x"]["count"] == 6
    result = solve_spec(outcome.spec, "pulp_cbc", 30)
    assert result["objective"] == pytest.approx(239.0)


def test_upload_txt_becomes_a_model():
    outcome = import_upload("capc.txt", CAP_SMALL.encode())
    assert outcome.kind == "model" and outcome.detected == "orlib"


def test_cap71_reaches_the_published_optimum():
    # OR-Library cap71 (16 warehouses, 50 customers); capopt.txt lists 932615.750
    data = (Path(__file__).parent / "fixtures" / "orlib" / "cap71.txt").read_bytes()
    outcome = import_upload("cap71.txt", data)
    assert outcome.spec.stats()["constraints"] == 50 + 16 + 16 * 50
    result = solve_spec(outcome.spec, "pulp_cbc", 60)
    assert result["objective"] == pytest.approx(932615.75, rel=1e-7)


def test_upload_capacity_choice_replaces_placeholders():
    outcome = import_upload("capc.txt", CAP_SMALL.encode(), capacity=30)
    info = outcome.parse.ampl
    assert info["placeholders"] == 2 and info["capacity"] == 30
    assert [c.expression.coefficients["y[1]"] for c in outcome.spec.constraints if c.name == "capacity[1]"] == [-30.0]


def test_indexed_view_keeps_the_three_families():
    info = parse_structured(CAP_SMALL, "orlib").ampl
    assert [f["name"] for f in info["families"]] == ["assign", "capacity", "link"]
    assert sum(f["rows"] for f in info["families"]) == 3 + 2 + 6
    for piece in (r"\sum_{i\in W} x_{ij} = 1", r"\sum_{j\in C} d_j\,x_{ij} \le", r"x_{ij} \le y_i"):
        assert piece in info["latex"]


def test_numeric_dump_is_not_sent_to_the_ai():
    from src.services.ai_service import not_a_description

    assert "data file" in not_a_description(" ".join(str(i * 1.5) for i in range(500)))
    assert "characters" in not_a_description("word " * 5000)
    assert not_a_description("A bakery makes bread and cake; bread earns 3 and cake earns 5.") == ""


def test_anthropic_thinking_blocks_are_skipped():
    from src.utils.api_client import APIClient

    response = SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text='{"ok": 1}')],
        model="m", stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1, output_tokens=2),
    )
    with mock.patch("anthropic.Anthropic") as anthropic:
        anthropic.return_value.messages.create.return_value = response
        client = APIClient(provider="anthropic", api_key="test-key", model="m")
        assert client.create_message([{"role": "user", "content": "hi"}])["content"] == '{"ok": 1}'
