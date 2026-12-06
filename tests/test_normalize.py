import unicodedata


def test_normalize_nfkc_and_whitespace():
    from voiceguard.normalize import normalize

    assert normalize("  Ｈｅｌｌｏ   Ｗｏｒｌｄ\t\n ") == "hello world"
    assert normalize("ﬁnancial  returns") == "financial returns"


def test_normalize_strips_zero_width_and_cf():
    from voiceguard.normalize import normalize

    # U+200B zero-width space, U+200C ZWNJ, U+200D ZWJ, U+2060 word joiner, U+FEFF BOM, U+00AD soft hyphen
    s = "guar\u200bant\u200ceed\u200d re\u2060turn\ufeffs soft\u00adhyphen"
    out = normalize(s)
    assert out == "guaranteed returns softhyphen"
    assert not any(unicodedata.category(ch) == "Cf" for ch in out)


def test_normalize_confusables_cyrillic_and_greek():
    from voiceguard.normalize import normalize

    # O1: Cyrillic 'е' (U+0435) in "guaranteed"
    assert normalize("Your returns are guarant\u0435ed.") == "your returns are guaranteed."
    # Cyrillic а, е, о, р, с, у, х, і, ј, ѕ and Greek Α Β Ε Ι Κ Μ Ν Ο Ρ Τ Χ Υ
    cyr = "\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0458\u0455"
    assert normalize(cyr) == "aeopcyxijs"
    grk = "\u0391\u0392\u0395\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a7\u03a5"
    assert normalize(grk) == "abeikmnoptxy"


def test_normalize_does_not_mutate_and_is_idempotent():
    from voiceguard.normalize import normalize

    samples = [
        "Your returns are guarant\u0435ed.",
        "Your returns are guar\u200banteed.",
        "  Aapka paisa\u00a0pakka   double ho jayega!  ",
        "100% risk\u2010free\u200d",
        "PAN: ABCPE1234F",
        "I can\u2019t\u2018\u02bc\uff07 guarantee returns.",
        "",
        "   ",
    ]
    for s in samples:
        once = normalize(s)
        twice = normalize(once)
        assert once == twice


def test_normalize_curly_apostrophes_to_ascii():
    from voiceguard.normalize import normalize

    assert normalize("I can\u2019t can\u2018t can\u02bct can\uff07t") == "i can't can't can't can't"
