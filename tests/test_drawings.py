"""chart_marks: the repeated bars, dots, wedges and ticks that make a drawing a chart."""

from reflow.extract.drawings import SubPath, chart_marks


def _sub(kind, x0, top, x1, bottom, fill=True, nline=4, ncurve=0, vertices=()):
    return SubPath(kind, (x0, top, x1, bottom), fill, nline, ncurve, vertices)


def test_chart_marks_count_repeated_bars_dots_wedges_and_ticks():
    bars = [_sub("rect", 100, 100 + 20 * i, 100 + w, 112 + 20 * i)
            for i, w in enumerate([300, 240, 180, 150])]
    assert chart_marks(bars) == (("bars", 4),)
    dots = [_sub("curve", 50 + 20 * i, 300, 58 + 20 * i, 308, fill=False, nline=0, ncurve=4)
            for i in range(4)]
    assert chart_marks(dots) == (("dots", 4),)
    ticks = [_sub("line", 100 + 9 * i, 400, 100 + 9 * i, 406, fill=False, nline=1) for i in range(10)]
    assert chart_marks(ticks) == (("ticks", 10),)
    wedges = [_sub("curve", 200, 300, 400, 500, nline=2, ncurve=1,
                   vertices=((300.0, 400.0), (200.0 + 10 * i, 350.0))) for i in range(8)]
    assert chart_marks(wedges) == (("wedges", 8),)
