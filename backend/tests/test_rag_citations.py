import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.rag import parse_citations


def test_parse_citations_double_quotes():
    answer = 'The paper states that [Page 3: "transformers outperform RNNs"] in this task.'
    citations = parse_citations(answer)
    assert len(citations) >= 1
    assert citations[0].page == 3
    assert "transformers outperform RNNs" in citations[0].quote


def test_parse_citations_single_quotes():
    answer = "The authors mention [Page 7: 'the dataset contains 10k samples'] for training."
    citations = parse_citations(answer)
    assert len(citations) >= 1
    assert citations[0].page == 7


def test_parse_citations_no_quotes():
    answer = "According to [Page 12: the model achieves 95% accuracy], this is significant."
    citations = parse_citations(answer)
    assert len(citations) >= 1
    assert citations[0].page == 12


def test_parse_citations_multiple():
    answer = (
        'First finding [Page 1: "result A"]. '
        'Second finding [Page 5: "result B"]. '
        'Third [Page 10: "result C"].'
    )
    citations = parse_citations(answer)
    assert len(citations) == 3
    pages = {c.page for c in citations}
    assert pages == {1, 5, 10}


def test_parse_citations_none():
    answer = "This answer has no citations at all."
    citations = parse_citations(answer)
    assert len(citations) == 0


def test_parse_citations_dedup():
    answer = (
        '[Page 3: "same quote"] and again [Page 3: "same quote"].'
    )
    citations = parse_citations(answer)
    assert len(citations) == 1


def test_parse_citations_long_quote_truncated():
    long_quote = "A" * 200
    answer = f'[Page 1: "{long_quote}"]'
    citations = parse_citations(answer)
    assert len(citations) >= 1
    assert len(citations[0].quote) <= 124  # 120 + "..."


def test_parse_citations_lowercase_page():
    answer = '[page 5: "some finding"] is important.'
    citations = parse_citations(answer)
    assert len(citations) >= 1
    assert citations[0].page == 5


def test_parse_citations_p_dot_format():
    answer = '[p. 8: "another finding"] was noted.'
    citations = parse_citations(answer)
    assert len(citations) >= 1
    assert citations[0].page == 8


def test_parse_citations_smart_quotes():
    answer = '[Page 2: \u201csmart quoted text\u201d] is here.'
    citations = parse_citations(answer)
    assert len(citations) >= 1
    assert citations[0].page == 2
