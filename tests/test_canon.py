import math

import pytest

from mneme.canon import CanonError, canonical_json, table_bytes


def test_rfc8785_numbers(expected):
    for v, s in expected["numbers"]:
        assert canonical_json(v) == s.encode()


def test_rfc8785_example_keys_sorted_by_utf16():
    # RFC 8785 section 3.2.3: sorting by UTF-16 code units puts U+1F600 before U+FB33
    obj = {"€": 1, "\r": 2, "דּ": 3, "1": 4, "\U0001f600": 5, "\u0080": 6, "ö": 7}
    keys = canonical_json(obj).decode()
    order = [keys.index(f'"{k}"') if k != "\r" else keys.index('"\\r"') for k in
             ["\r", "1", "\u0080", "ö", "€", "\U0001f600", "דּ"]]
    assert order == sorted(order)


def test_no_whitespace_and_literals():
    assert canonical_json({"b": [True, None, "x\n"], "a": 1.0}) == b'{"a":1,"b":[true,null,"x\\n"]}'


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_rejected(bad):
    with pytest.raises(CanonError):
        canonical_json(bad)
    with pytest.raises(CanonError):
        table_bytes([("y", "float64", [bad])])


def test_table_bytes_null_differs_from_zero():
    assert table_bytes([("y", "float64", [None])]) != table_bytes([("y", "float64", [0.0])])
