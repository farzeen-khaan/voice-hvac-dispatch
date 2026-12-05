import pytest

from app.validators import normalize_name, normalize_phone, normalize_state, normalize_zip


@pytest.mark.parametrize(
    "raw", ["5125550199", "(512) 555-0199", "512.555.0199", "+1 512 555 0199", "15125550199"]
)
def test_phone_formats_normalise(raw):
    assert normalize_phone(raw) == "5125550199"


@pytest.mark.parametrize("raw", ["555-0199", "51255501999", "0125550199", "1125550199", ""])
def test_bad_phones_rejected(raw):
    with pytest.raises(ValueError):
        normalize_phone(raw)


def test_state_is_uppercased_and_checked():
    assert normalize_state(" tx ") == "TX"
    with pytest.raises(ValueError):
        normalize_state("Texas")
    with pytest.raises(ValueError):
        normalize_state("XX")


@pytest.mark.parametrize(
    ("raw", "out"),
    [
        ("78704", "78704"),
        ("78704-1234", "78704-1234"),
        ("787041234", "78704-1234"),
        ("78 704", "78704"),
    ],
)
def test_zip_formats(raw, out):
    assert normalize_zip(raw) == out


@pytest.mark.parametrize("raw", ["7870", "ABCDE", "78704-12"])
def test_bad_zips_rejected(raw):
    with pytest.raises(ValueError):
        normalize_zip(raw)


def test_names_allow_real_world_punctuation():
    assert normalize_name("  Mary-Jane   O'Neil ") == "Mary-Jane O'Neil"
    assert normalize_name("José") == "José"
    with pytest.raises(ValueError):
        normalize_name("R2D2")
