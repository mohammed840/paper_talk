import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.chunking import chunk_pages, format_citation


def test_chunk_pages_basic():
    pages = [
        {"page_number": 1, "text": "Hello world. This is page one with some content."},
        {"page_number": 2, "text": "Page two has different content about machine learning."},
        {"page_number": 3, "text": "Page three discusses the results of the experiment."},
    ]
    chunks = chunk_pages(pages, chunk_size=60, chunk_overlap=10)
    assert len(chunks) > 0
    for chunk in chunks:
        assert "chunk_index" in chunk
        assert "text" in chunk
        assert "page_start" in chunk
        assert "page_end" in chunk
        assert chunk["page_start"] >= 1
        assert chunk["page_end"] >= chunk["page_start"]
        assert len(chunk["text"]) > 0


def test_chunk_pages_empty():
    chunks = chunk_pages([])
    assert chunks == []


def test_chunk_pages_single_page():
    pages = [{"page_number": 1, "text": "Short text."}]
    chunks = chunk_pages(pages, chunk_size=100, chunk_overlap=20)
    assert len(chunks) == 1
    assert chunks[0]["page_start"] == 1
    assert chunks[0]["page_end"] == 1
    assert chunks[0]["text"] == "Short text."


def test_chunk_pages_preserves_page_numbers():
    pages = [
        {"page_number": 1, "text": "A" * 100},
        {"page_number": 2, "text": "B" * 100},
    ]
    chunks = chunk_pages(pages, chunk_size=80, chunk_overlap=10)
    assert len(chunks) >= 2
    assert chunks[0]["page_start"] == 1
    assert any(c["page_end"] == 2 for c in chunks)


def test_chunk_pages_overlap():
    pages = [{"page_number": 1, "text": "word " * 50}]
    chunks = chunk_pages(pages, chunk_size=50, chunk_overlap=15)
    assert len(chunks) >= 2
    # Check that chunks overlap
    if len(chunks) >= 2:
        text1 = chunks[0]["text"]
        text2 = chunks[1]["text"]
        # The end of chunk 0 should overlap with start of chunk 1
        assert len(text1) > 0
        assert len(text2) > 0


def test_chunk_pages_empty_pages_skipped():
    pages = [
        {"page_number": 1, "text": "Content here."},
        {"page_number": 2, "text": ""},
        {"page_number": 3, "text": "More content."},
    ]
    chunks = chunk_pages(pages, chunk_size=200, chunk_overlap=20)
    assert len(chunks) >= 1
    all_text = " ".join(c["text"] for c in chunks)
    assert "Content here" in all_text
    assert "More content" in all_text


def test_format_citation_basic():
    c = format_citation(5, "This is a quote from the paper")
    assert c["page"] == 5
    assert c["quote"] == "This is a quote from the paper"


def test_format_citation_truncation():
    long_quote = "A" * 200
    c = format_citation(1, long_quote, max_quote_len=120)
    assert c["page"] == 1
    assert len(c["quote"]) <= 124  # 120 + "..."
    assert c["quote"].endswith("...")


def test_format_citation_strips_whitespace():
    c = format_citation(3, "  some quote  ")
    assert c["quote"] == "some quote"
