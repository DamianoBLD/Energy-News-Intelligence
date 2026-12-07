from ingestion.filters import is_energy_article, matched_keywords


def test_whole_words_only():
    # Real false positives of the old substring filter
    assert not is_energy_article(
        "Commission mobilises first coalition of corporate buyers",
        "Buyers commit to carbon removal projects.",
    )
    assert not is_energy_article(
        "Earth's Ores Beat Most Asteroids, a New Space Mining Report Finds",
        "Helium-3 could be mined from lunar soil.",
    )


def test_generic_energy_is_not_enough():
    assert not is_energy_article(
        "Mark your calendars: European Sustainable Energy Week 23-25 June 2027",
        "The energy community meets in Brussels.",
    )


def test_real_commodity_articles_pass():
    assert is_energy_article("Iran Claims Three More Tankers Hit Mines in Hormuz", None)
    assert is_energy_article(
        "Hydropower generation in the Southwest fell to record lows this summer",
        "",
    )
    assert is_energy_article(
        "Energy Secretary Keeps Critical Generation Available in Mid-Atlantic",
        "Emergency order keeps critical generation available to power Americans",
    )
    assert is_energy_article("Asian LNG prices climb on cold snap")
    assert is_energy_article("Can an Underwater Kite Finally Make Tidal Energy Viable?")


def test_plurals_case_and_line_breaks():
    assert matched_keywords("New PIPELINES and Renewables", "natural\ngas storage") == [
        "natural gas",
        "pipelines",
        "renewables",
    ]
