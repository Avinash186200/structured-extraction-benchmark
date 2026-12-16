from sxbench.parsing import parse_strict, scrape

FIELDS = ["invoice_number", "total", "po_number"]


def test_strict_accepts_one_object():
    assert parse_strict('{"a": 1}').value == {"a": 1}


def test_strict_refuses_fences_prose_and_arrays():
    assert not parse_strict('```json\n{"a": 1}\n```').ok
    assert not parse_strict('Sure! {"a": 1}').ok
    r = parse_strict("[1, 2]")
    assert not r.ok and "list" in r.error


def test_strict_reports_where_it_broke():
    r = parse_strict('{"a": 1,}')
    assert not r.ok and "character" in r.error


def test_scrape_plain_json_has_no_signs():
    r = scrape('{"total": 5}', FIELDS)
    assert r.value == {"total": 5} and r.signs == ()


def test_scrape_fence_and_prose():
    r = scrape('Here you go:\n```json\n{"total": 5}\n```\nAnything else?', FIELDS)
    assert r.value == {"total": 5}
    assert set(r.signs) == {"fence", "prose"}


def test_scrape_prose_without_fence():
    r = scrape('The answer is {"total": 5} as requested.', FIELDS)
    assert r.value == {"total": 5} and r.signs == ("prose",)


def test_scrape_trailing_comma():
    r = scrape('{"total": 5, "po_number": null,\n}', FIELDS)
    assert r.value == {"total": 5, "po_number": None}
    assert "trailing_comma" in r.signs


def test_scrape_key_value_lines():
    r = scrape("invoice_number: INV-1\ntotal: 1,200.00\npo_number: null\nnotes: ignore me", FIELDS)
    assert r.value == {"invoice_number": "INV-1", "total": "1,200.00", "po_number": None}
    assert r.signs == ("kv_lines",)


def test_scrape_single_quoted_lines_fall_back_to_key_value():
    r = scrape("{\n  'invoice_number': 'INV-1',\n  'total': 5\n}", FIELDS)
    assert r.value == {"invoice_number": "INV-1", "total": "5"}
    assert "kv_lines" in r.signs


def test_scrape_truncated_json_recovers_some_fields():
    r = scrape('{\n  "invoice_number": "INV-1",\n  "total": 5', FIELDS)
    assert r.value == {"invoice_number": "INV-1", "total": "5"}


def test_scrape_gives_up_on_nothing_useful():
    r = scrape("I could not find an invoice here.", FIELDS)
    assert not r.ok and r.error


def test_scrape_ignores_unknown_keys_in_lines():
    assert not scrape("colour: blue\nsize: 4", FIELDS).ok
