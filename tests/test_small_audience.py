"""Shares from very few accounts carry their own context.

Expected values are worked by hand, not by the app's code:
- equal-listening top-10 share = min(10, accounts) / accounts
  (3 accounts -> 3/3 = 100%; 14 accounts -> 10/14 = 71.43%).
- 95% Wilson interval, z = 1.96, for k single-song accounts of n:
  centre = (p + z^2/2n) / (1 + z^2/n), half = z*sqrt(p(1-p)/n + z^2/4n^2) / (1 + z^2/n).
  1 of 1  -> 1/(1+z^2) = 0.2065 to 1.0.
  12 of 14 -> 0.6006 to 0.9599.
"""
from datetime import date
from unittest.mock import patch

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.analysis import compare_artists
from src.contracts import typed_rows
from src.explore import single_song_summary
from tests.test_loader import source  # noqa: F401  (fixture)

DAY = date(2026, 9, 3)


def rows_for(artist, accounts, single=None):
    """One play per account; accounts beyond `single` also play a second song."""
    single = accounts if single is None else single
    data = [(DAY, artist, artist, u, artist + '-a', 'song a', 1) for u in range(1, accounts + 1)]
    data += [(DAY, artist, artist, u, artist + '-b', 'song b', 1) for u in range(single + 1, accounts + 1)]
    return typed_rows(data)


def test_equal_listening_top_10_share_beside_the_share():
    rows = pd.concat([rows_for('Tiny', 3), rows_for('Small', 14)])
    c = compare_artists(rows).set_index('artist_key')
    assert c.loc['Tiny', 'top_10_share'] == 1.0
    assert c.loc['Tiny', 'equal_listening_top_10_share'] == 1.0
    assert c.loc['Small', 'equal_listening_top_10_share'] == pytest.approx(10 / 14)


def test_single_song_share_has_a_95_percent_range():
    rows = pd.concat([rows_for('One', 1), rows_for('Small', 14, single=12)])
    s = single_song_summary(rows, ['One', 'Small']).set_index('artist_key')
    assert s.loc['One', 'single_song_share'] == 1.0
    assert s.loc['One', 'single_song_share_low'] == pytest.approx(0.2065, abs=1e-4)
    assert s.loc['One', 'single_song_share_high'] == pytest.approx(1.0)
    assert s.loc['Small', 'single_song_share'] == pytest.approx(12 / 14)
    assert s.loc['Small', 'single_song_share_low'] == pytest.approx(0.6006, abs=1e-4)
    assert s.loc['Small', 'single_song_share_high'] == pytest.approx(0.9599, abs=1e-4)


def test_no_accounts_gives_no_range():
    empty = rows_for('One', 1).iloc[:0]
    s = single_song_summary(empty, ['One']).iloc[0]
    assert pd.isna(s.single_song_share_low) and pd.isna(s.single_song_share_high)


def test_screens_show_the_context_columns(source):  # noqa: F811
    with patch('src.load_data.resolve_source', return_value=source):
        app = AppTest.from_file('../dashboard.py', default_timeout=20).run()
        app.multiselect[0].set_value(['A', 'B']).run()
        assert 'Equal-listening top-10 share' in app.dataframe[0].value
        app.radio(key='workspace').set_value('Audience patterns').run()
        assert not app.exception and not app.error
        assert 'Single-song share range (95%)' in app.dataframe[0].value
