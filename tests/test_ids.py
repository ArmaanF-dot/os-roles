from scripts.oslib.ids import make_id, is_valid_id, slug


def test_example_from_brief():
    assert make_id("Morgan Stanley", "ST Placement", "placement", 2027) == "morgan-stanley-st-placement-placement-2027"


def test_ascii_and_ampersand():
    assert slug("Rothschild & Co") == "rothschild-and-co"
    assert slug("Société Générale") == "societe-generale"


def test_valid_id():
    assert is_valid_id("mako-summer-2027")
    assert not is_valid_id("Mako Summer")
    assert not is_valid_id("a--b")
