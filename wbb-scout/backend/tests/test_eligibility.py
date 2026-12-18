from app.eligibility import Season, compute, entry_year


def played(year, games=25, team="A", **kw):
    return Season(year, team, games, **kw)


def test_four_year_player_out_after_senior_year():
    ss = [played(y) for y in (2022, 2023, 2024, 2025)]
    r = compute(ss, 2025, recruit_class=2021)
    assert (r.seasons_used, r.clock_used, r.eligibility_left) == (4, 4, 0)
    assert not r.covid


def test_covid_year_adds_a_season():
    # freshman in 2020-21: that season doesn't count, so four more remain after it
    ss = [played(y) for y in (2021, 2022, 2023, 2024)]
    r = compute(ss, 2024, recruit_class=2020)
    assert r.covid and r.seasons_used == 3 and r.eligibility_left == 1
    r = compute(ss + [played(2025)], 2025, recruit_class=2020)
    assert r.eligibility_left == 0


def test_redshirt_by_games_keeps_a_season():
    ss = [played(2022, games=3), played(2023), played(2024), played(2025)]
    r = compute(ss, 2025, recruit_class=2021)
    assert r.seasons_used == 3 and r.clock_used == 4 and r.eligibility_left == 1
    assert any("redshirt" in e for e in r.evidence)


def test_redshirt_on_roster_without_box_score():
    ss = [Season(2023, "A", None, on_roster=True, class_code="Fr"), played(2024), played(2025)]
    r = compute(ss, 2025, recruit_class=2022)
    assert r.seasons_used == 2 and r.eligibility_left == 2


def test_redshirt_label_before_data_starts():
    # R-Jr. in 2019-20: entered fall 2016, redshirted once before our data
    ss = [played(2020, on_roster=True, class_code="Jr", redshirt_label=True), played(2021), played(2022)]
    e, src, _ = entry_year(ss)
    assert (e, src) == (2017, "roster")
    r = compute(ss, 2022)
    # 2017,2018,2019 (one redshirt) + 2020 + 2022 = 4 used; clock 2017..2022 minus 2021 = 5
    assert r.seasons_used == 4 and r.eligibility_left == 0


def test_grad_transfer():
    # four years at A including the COVID year, then a graduate season at B
    ss = [played(y, team="A") for y in (2020, 2021, 2022, 2023)]
    ss += [played(2024, team="B", on_roster=True, class_code="Gr", previous_school="A")]
    r = compute(ss, 2023, recruit_class=2019)
    assert r.covid and r.eligibility_left == 1
    r = compute(ss, 2024, recruit_class=2019)
    assert r.seasons_used == 4 and r.eligibility_left == 0


def test_entry_from_roster_label_takes_earliest_implied_year():
    # COVID-year senior relisted as "Sr." the next year
    ss = [Season(2021, "A", 20, on_roster=True, class_code="Sr"), Season(2022, "A", 20, on_roster=True, class_code="Sr")]
    assert entry_year(ss)[0] == 2018


def test_current_season_in_progress_counts():
    ss = [played(2025), played(2026), Season(2027, "A", None, on_roster=True, class_code="Jr")]
    r = compute(ss, 2027, recruit_class=2024, current_year=2027)
    assert r.seasons_used == 3 and r.eligibility_left == 1


def test_unknown_entry():
    r = compute([played(2020)], 2020)
    assert r.eligibility_left is None


def test_seasons_with_no_d1_record_count_as_played_elsewhere():
    # JUCO transfer: Jr label on arrival, two earlier seasons with no D1 trace
    ss = [Season(2026, "B", 30, on_roster=True, class_code="Jr", previous_school="Some CC")]
    r = compute(ss, 2026)
    assert r.entry_year == 2024 and r.seasons_used == 3 and r.eligibility_left == 1


def test_grad_label_only_uses_first_box_score_when_more_specific():
    ss = [played(2022, team="A"), played(2023, team="A"),
          Season(2025, "B", 23, on_roster=True, class_code="Gr"), Season(2026, "B", 21, on_roster=True, class_code="Gr")]
    e, src, _ = entry_year(ss)
    assert (e, src) == (2022, "synergy")
    r = compute(ss, 2026)
    assert r.seasons_used == 4 and r.eligibility_left == 0
