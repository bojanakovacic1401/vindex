import pytest

from packages.analyzer.diff import DiffError, parse_patch, verify_patch
from packages.analyzer.python_rules import AnalysisError, analyze_python, decode_source


def test_multi_hunk_and_no_newline():
    patch = parse_patch(
        "@@ -1,2 +1,3 @@\n line one\n+line two\n line three\n"
        "@@ -5 +6 @@\n-old end\n+new end\n\\ No newline at end of file"
    )
    assert [(line.number, line.text) for line in patch.added] == [(2, "line two"), (6, "new end")]
    assert verify_patch(
        patch, "line one\nline two\nline three\nline four\nline five\nnew end",
        additions=2, deletions=1,
    ) == {2, 6}


@pytest.mark.parametrize("value", [
    "",
    "@@ -1,2 +1,2 @@\n line one",
    "@@ -0,0 +1 @@\n+line\n+extra",
    "@@ -99999999999999 +1 @@\n-old\n+new",
    "@@ -1 +1 @@\n-old\n+new\n@@ -1 +1 @@\n-old\n+again",
])
def test_invalid_or_truncated_diff(value):
    with pytest.raises(DiffError):
        parse_patch(value)


def test_diff_must_match_source_and_counts():
    patch = parse_patch("@@ -1 +1 @@\n-old\n+new")
    with pytest.raises(DiffError, match="source_diff_mismatch"):
        verify_patch(patch, "different", 1, 1)
    with pytest.raises(DiffError, match="diff_count_mismatch"):
        verify_patch(patch, "new", 2, 1)


def test_deleted_only():
    patch = parse_patch("@@ -1,2 +1 @@\n keep\n-remove")
    assert verify_patch(patch, "keep", 0, 1) == set()


def test_changed_python_only():
    # Never execute this fixture. It exists solely to exercise AST detection.
    source = 'api_key = "synthetic-credential-fixture"\nresult = eval(input_text)\nnormal = 1\n'
    assert analyze_python(source, {3}) == []
    findings = analyze_python(source, {1, 2})
    assert {item.rule_id for item in findings} == {"PY-001", "PY-002"}
    assert "synthetic-credential-fixture" not in repr(findings)


def test_placeholder_and_exception():
    source = 'api_key = "example-placeholder"\ntry:\n    run()\nexcept Exception:\n    pass\n'
    findings = analyze_python(source, {1, 5})
    assert [item.rule_id for item in findings] == ["PY-003"]


def test_complexity_only_for_changed_function():
    source = "def complex_function(x):\n" + "".join(
        f"    if x == {i}:\n        return {i}\n" for i in range(10)
    )
    assert "PY-004" in {item.rule_id for item in analyze_python(source, {5})}


def test_syntax_error_and_binary():
    with pytest.raises(AnalysisError, match="python_parse_error"):
        analyze_python("def invalid(\n", {1})
    with pytest.raises(AnalysisError, match="source_too_large_or_binary"):
        decode_source(b"\x00test")


def test_python_encoding():
    assert decode_source(b"# coding: latin-1\r\nname = '\xe9'\r\n") == "# coding: latin-1\nname = 'é'\n"
