import pytest

from tts_doc_reader.normalizer import normalize_text as N


@pytest.mark.parametrize("src,expected", [
    ("p. 14", "page fourteen"),
    ("pp. 14-15", "pages fourteen to fifteen"),
    ("3.5%", "three point five percent"),
    ("$1,234.56", "one thousand two hundred thirty-four dollars and fifty-six cents"),
    ("£5", "five pounds"),
    ("March 5, 2024", "March fifth, twenty twenty-four"),
    ("2024-03-05", "March fifth, twenty twenty-four"),
    ("5 March 2024", "March fifth, twenty twenty-four"),
    ("Chapter XII", "Chapter twelve"),
    ("XIX century", "nineteenth century"),
    ("World War II", "World War two"),
    ("et al.", "and others"),
    ("Dr. Smith", "Doctor Smith"),
    ("Mr. Jones vs. Smith", "Mister Jones versus Smith"),
    ("e.g. this", "for example this"),
    ("i.e. that", "that is that"),
    ("Fig. 3", "Figure three"),
    ("3/4 mile", "three quarters mile"),
    ("1st place", "first place"),
    ("2nd and 3rd", "second and third"),
    ("2024", "twenty twenty-four"),
    ("in 1999", "in nineteen ninety-nine"),
    ("1999-2001", "nineteen ninety-nine to two thousand one"),
    ("5 km", "five kilometers"),
    ("10 kg", "ten kilograms"),
    ("72°F", "seventy-two degrees Fahrenheit"),
    ("10:30", "ten thirty"),
    ("the USA and NASA", "the U S A and NASA"),
    ("No. 5", "number five"),
    ("$5 and 10% off", "five dollars and ten percent off"),
    ("XII", "twelve"),
    ("-12 degrees", "minus twelve degrees"),
])
def test_normalizer(src, expected):
    assert N(src) == expected


def test_roman_pronoun_not_expanded_in_sentence():
    # lone lowercase-context "I" in prose must stay the pronoun
    assert N("I think so") == "I think so"
