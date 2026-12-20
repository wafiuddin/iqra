from backend.word_wrap import join_runs, printed_compounds, year_continuation


def test_compound_proof_excludes_ocr_partial_tokens_and_competing_spellings():
    pages = [
        {"ocr": True, "lines": [{"text": "Over-cautious and riskaware."}]},
        {"ocr": False, "lines": [{"text": "Re-creation, risk-aware, well-known."},
                                 {"text": "Recreation, half-opened, never-ever-after."}]},
    ]
    evidence = printed_compounds(pages)
    assert evidence == {("risk", "aware"), ("well", "known"), ("half", "opened")}
    joined = join_runs([{"text": "An over-"}], [{"text": "cautious choice"}], True, compounds=evidence)
    assert joined == [{"text": "An overcautious choice"}]


def test_discretionary_hyphen_in_its_own_run_keeps_note_links_and_emphasis():
    left = [{"text": "1", "note_id": "fn", "superscript": True}, {"text": "extra"}, {"text": "-", "italic": True}]
    right = [{"text": "ordinary", "bold": True}]
    assert join_runs(left, right, True) == left[:-1] + right
    assert left[-1]["text"] == "-" and right[0]["text"] == "ordinary"
    assert join_runs([{"text": "A"}], [{"text": "word"}], False, soft=True)[0]["text"] == "A word"
    assert join_runs([{"text": "A"}], [{"text": "2"}], True, soft=True)[0]["text"] == "A 2"


def test_year_wrap_is_limited_to_increasing_pairs_of_complete_years():
    assert year_continuation("During 1900–", "1908, there")
    for a, b in [("1908-", "1900"), ("1999–", "99"), ("ORDER1999-", "2000"),
                 ("1900-", "1901b"), ("12345-", "2000"), ("12-", "15")]:
        assert not year_continuation(a, b)
