"""Bounded reference exposure and responsibility tests with invented text/JSON."""


import pytest

from moparse_eval.expected_readback import read_expected
from moparse_eval.packaging import write_json


def selected_reference(tmp_path):
    directory = tmp_path / "reference" / "invented"
    directory.mkdir(parents=True)
    (directory / "expected.md").write_text(
        "# Outside secret\n\n# Selected\n\nAmount: 17\n\nForbidden tail: 900\n"
    )
    write_json(
        directory / "manifest.json",
        {
            "markdown": {"path": "expected.md"},
            "source_map": {
                "entries": [
                    {"source_pages": [2], "markdown_lines": [3, 5]},
                    {"source_pages": [1], "markdown_lines": [1, 1]},
                    {"source_pages": [3], "markdown_lines": [7, 7]},
                ]
            },
        },
    )
    return {"id": "one", "document_id": "invented", "source_pages": [2]}, directory.parent


def test_selection_only_reader_never_exposes_other_selection_or_context(tmp_path):
    sample, root = selected_reference(tmp_path)
    result = read_expected(sample, root, selection_only=True)
    assert [target["text"] for target in result["targets"]] == ["Selected", "Amount: 17"]
    assert [target["reference"]["lines"] for target in result["targets"]] == [[3, 3], [5, 5]]
    assert result["authorized_raw_segments"][0]["raw"] == "# Selected\n\nAmount: 17\n"
    assert all(not target["outside_selection_context"] for target in result["targets"])
    assert "secret" not in str(result) and "900" not in str(result)


def test_selection_only_cannot_reuse_whole_document_cache(tmp_path):
    sample, root = selected_reference(tmp_path)
    with pytest.raises(ValueError, match="cannot use a document cache"):
        read_expected(sample, root, selection_only=True, cache={})
















def test_equal_literals_in_different_native_paragraphs_cannot_share_a_source_frame():
    from moparse_eval.document_requirements import _same_record

    first = {"path": "#/region", "lines": [], "block": "region", "block_lines": [1, 1]}
    second = {**first, "block_lines": [3, 3]}
    assert not _same_record(first, second)
    assert not _same_record({"path": "#/region", "lines": [], "block": "region"}, second)
    assert _same_record(second, dict(second))
