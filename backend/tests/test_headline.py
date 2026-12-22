import pytest

from clipforge.core.paths import fonts_dir
from clipforge.publish import headline
from clipforge.render import fontmetrics
from clipforge.render.captions import build_headline


@pytest.mark.parametrize(("titles", "expected"), [
    (["x", "gg", "DAS BÖSE", "zzz"], "DAS BÖSE"),
    (["denjsndsdnjsn", "Warum schreißt du"], "Warum schreißt du"),
    (["pppppp", "21321", "gg"], ""),
    (["lange Geschichte über gar nichts Besonderes heute", "Schokocroissant Witz"], "Schokocroissant Witz"),
])
def test_from_viewer_titles(titles, expected):
    assert headline.from_titles(titles) == expected


def test_from_speech_and_nothing():
    seg = [{"start": 0, "end": 9, "text": "Ich habe das Hähnchen gebraten. Also das Hähnchen war hart, Alter."}]
    assert headline.suggest(["x"], seg, "coachlim", 0, 10) == "CoachLim: Hähnchen"
    assert headline.suggest(["x"], [], "coachlim", 0, 10) == ""


def test_headline_sits_above_picture_or_below_tiktok_bar():
    def lines(text, top):
        return [x for x in build_headline(text, 1080, 1920, top).splitlines() if x.startswith("Dialogue")]

    def top_of(line):
        return int(line.split("\\pos(")[1].split(")")[0].split(",")[1])

    box, text = lines("Das Böse", 656)
    assert text.endswith("}DAS BÖSE") and 400 < top_of(box) < 560
    assert top_of(lines("Das Böse", None)[0]) > 200
    long = lines("Der Schokocroissant Witz von heute", 656)
    assert len(long) == 3 and top_of(long[0]) > 200  # zwei Zeilen, weiter unter der TikTok-Leiste


def test_font_metrics():
    m = fontmetrics.load(fonts_dir() / "Anton-Regular.ttf")
    assert 0.2 < m.widths[ord("A")] < 0.5 and m.width("ÄÖÜ") > m.width("I") and 0.4 < m.cap < 0.8
