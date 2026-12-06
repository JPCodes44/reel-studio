from reelcut.core.model import Project, Text, Word
from reelcut.core.render import ass, fonts
from reelcut.core.render.util import even, num, qround


def test_num_qround_even():
    assert num(1.5) == "1.5" and num(2.0) == "2" and num(-0.0001) == "0" and num(0.33333) == "0.333"
    assert num(1.23456, 4) == "1.2346"
    assert qround(2.5) == 3 and qround(-2.5) == -3 and qround(2.4) == 2
    assert even(1079.2) == 1080 and even(1081) == 1082


def test_ass_time_and_escape():
    assert ass.ass_time(0) == "0:00:00.00"
    assert ass.ass_time(3723.456) == "1:02:03.46"
    assert ass.escape("a{b}\\c\nd") == "a(b)⧵c\\Nd"


def test_group_lines_breaks_on_count_chars_and_pauses():
    words = [Word("one", 0.0, 0.3), Word("two", 0.3, 0.6), Word("three", 0.6, 0.9),
             Word("four", 0.9, 1.2), Word("later", 3.0, 3.4)]
    lines = ass.group_lines(words)
    assert [l.text for l in lines] == ["one two three", "four", "later"]
    assert lines[0].end == 0.9  # held until the next line starts
    assert lines[1].end == 1.2  # a real pause: not held


def test_highlight_captions_light_one_word_each():
    p = Project()
    p.captions.words = [Word("hi", 0.0, 0.5), Word("you", 0.5, 1.0)]
    doc = ass.document(p, "#FFD60A")
    events = [l for l in doc.splitlines() if l.startswith("Dialogue:")]
    assert len(events) == 2
    assert "{\\c&H0AD6FF&}HI{\\c&HFFFFFF&} YOU" in events[0]
    assert events[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.50,Caption,")
    assert "PlayResX: 1080" in doc and "PlayResY: 1920" in doc


def test_plain_text_tags():
    p = Project()
    p.texts.append(Text(text="Big hook", start=1.0, end=3.0, animation="slide", x=0.5, y=0.25))
    doc = ass.document(p, "#FFD60A")
    (event,) = [l for l in doc.splitlines() if l.startswith("Dialogue:")]
    assert ",Hook," in event
    assert "\\move(540,640,540,480,0,250)\\fad(200,0)" in event
    assert "\\fnNoto Sans\\b1\\i0" in event
    assert "\\bord8" in event and event.endswith("}Big hook")


def test_fisheye_text_is_left_to_the_image_renderer():
    p = Project()
    p.texts.append(Text(text="Bend", style="fisheye"))
    assert "Dialogue:" not in ass.document(p, "#FFD60A")


def test_wrap_breaks_long_lines():
    font = fonts.load("Noto Sans", True, False, 96)
    lines = fonts.wrap("word " * 30, font, 1015)
    assert len(lines) > 1
    assert all(fonts.text_width(font, l) <= 1015 for l in lines)
