import pytest
from services.reminder_service import parse_reminder_input, ReminderFormatError


def test_parse_valid():
    day, time = parse_reminder_input("週五 21:00")
    assert day == "週五"
    assert time == "21:00"


def test_parse_all_days():
    for day in ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]:
        d, t = parse_reminder_input(f"{day} 09:00")
        assert d == day


def test_parse_non_integer_hour():
    with pytest.raises(ReminderFormatError):
        parse_reminder_input("週五 25:00")


def test_parse_non_zero_minutes():
    with pytest.raises(ReminderFormatError, match="整點"):
        parse_reminder_input("週五 21:30")


def test_parse_bad_format():
    with pytest.raises(ReminderFormatError):
        parse_reminder_input("Friday 21:00")


def test_parse_zero_padded_hour():
    day, time = parse_reminder_input("週三 09:00")
    assert time == "09:00"
