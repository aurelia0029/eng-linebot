import pytest
from datetime import date
from services.date_parser import parse_date_input, FormatError, CrossYearError, InvalidDateError


REF = date(2026, 5, 14)


def test_single_date():
    start, end = parse_date_input("5/12", REF)
    assert start == date(2026, 5, 12)
    assert end == date(2026, 5, 12)


def test_date_range():
    start, end = parse_date_input("5/10-5/14", REF)
    assert start == date(2026, 5, 10)
    assert end == date(2026, 5, 14)


def test_cross_year_without_explicit_year():
    with pytest.raises(CrossYearError):
        parse_date_input("11/17-1/5", REF)


def test_cross_year_with_explicit_year():
    start, end = parse_date_input("2026/11/17-2027/1/3", REF)
    assert start == date(2026, 11, 17)
    assert end == date(2027, 1, 3)


def test_invalid_date_feb30():
    with pytest.raises(InvalidDateError):
        parse_date_input("2/30", REF)


def test_invalid_month():
    with pytest.raises(InvalidDateError):
        parse_date_input("13/5", REF)


def test_bad_format():
    with pytest.raises(FormatError):
        parse_date_input("hello", REF)


def test_bad_format_partial():
    with pytest.raises(FormatError):
        parse_date_input("5/", REF)


def test_explicit_full_year_single():
    start, end = parse_date_input("2026/3/1", REF)
    assert start == date(2026, 3, 1)
    assert end == date(2026, 3, 1)
