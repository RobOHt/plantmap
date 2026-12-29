import pytest

from plantmap.charts import _num, thin, ticks
from plantmap.checks import agrees, read_html, unchecked_numbers
from plantmap.data import PlantError


@pytest.mark.parametrize("says, found", [
    ("9,728", 9728), ("21", 20.97), ("7.4", 7.38), ("0.9", 0.893), ("12%", 12.07), ("61", "61.0"),
    ("23 April 2017", "2017-04-23 08:00:00"), ("April 2017", "2017-04-23"), ("5 March", "2026-03-05"), ("10:07", "2026-01-01 10:07:33"),
    ("5 March 00:16", "2026-03-05 00:16:06"), ("5 March 2026, 00:16", "2026-03-05 00:16:06"), ("Leak", "leak"),
])
def test_right_numbers_pass(says, found):
    assert agrees(says, found)


@pytest.mark.parametrize("says, found", [
    ("9,728", 9729), ("22", 20.97), ("7.4", 7.33), ("24 April", "2017-04-23"), ("23 April 2016", "2017-04-23"),
    ("10:08", "2026-01-01 10:07:33"), ("5 March 00:17", "2026-03-05 00:16:06"), ("6 March 00:16", "2026-03-05 00:16:06"), ("3", None), ("3", "three"),
])
def test_wrong_numbers_fail(says, found):
    assert not agrees(says, found)


def test_every_number_in_the_text_needs_a_check():
    text = "Stop 1 fell from 9,728 to 278 in 21 seconds on 23 April 2017 {{chart:4}}"
    assert unchecked_numbers(text, ["9,728", "278", "23 April 2017"]) == ["1", "21"]
    assert unchecked_numbers(text, ["9,728", "278", "23 April 2017", "21", "Stop 1"]) == []


def test_a_short_number_does_not_hide_inside_a_longer_one():
    assert unchecked_numbers("It rose to 1,210 bar", ["10"]) == ["1,210"]


@pytest.mark.parametrize("html", [
    "<script>x</script>", "<p onclick='x'>a</p>", "<a href='https://x.y'>a</a>", "<img src=x>", "<iframe></iframe>", "<form></form>",
    "<style>@import 'x'</style>", "<p style='background:url(x)'>a</p>", "<style>p{color:#fff}</style>", "<p style='color:rgb(1,2,3)'>a</p>",
])
def test_unsafe_pages_are_refused(html):
    with pytest.raises(PlantError):
        read_html(html)


def test_a_plain_page_passes():
    assert read_html("<h2>Hi &amp; bye</h2><style>p{color:var(--ink)}</style><svg><text>9</text></svg><p>ok</p>") == "Hi & bye ok"


def test_thinning_keeps_the_peak():
    points = [(float(i), 0.0) for i in range(100_000)]
    points[54_321] = (54_321.0, 14.8)
    small = thin(points)
    assert len(small) < 1500 and (54_321.0, 14.8) in small


def test_small_negative_readings_are_not_minus_zero():
    assert [_num(-0.02), _num(17273), _num(7.92), _num(61.0)] == ["0", "17,273", "7.9", "61"]


def test_ticks_stay_inside_the_chart():
    for unit, a, b in (("s", 165, 240), ("date", 1_775_368_800, 1_775_437_200), ("date", 1_769_212_800, 1_787_616_000)):
        t = ticks(unit, a, b)
        assert 1 < len(t) <= 9 and all(a <= x <= b for x, _ in t)
