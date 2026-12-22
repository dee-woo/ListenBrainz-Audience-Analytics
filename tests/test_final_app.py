"""Final required fixes: exact expected values, state transitions and export scope."""
from datetime import date
from unittest.mock import patch
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from tests.test_loader import source
from src.analysis import compare_artists, remaining_activity, comparison_for_selection
from src.contracts import typed_rows
from src.explore import observation_summary, period_comparison, single_song_summary

DAY=date(2026,9,3)

def test_peak_day_uses_weighted_plays_and_numeric_account_days():
    rows=typed_rows([(DAY,'A','A',1,'x','x',500),(DAY,'A','A',1,'y','y',461),
                     (date(2026,9,4),'A','A',1,'x','x',3),(date(2026,9,4),'A','A',2,'x','x',2)])
    result=observation_summary(rows,['A','Absent']).set_index('artist_key')
    a=result.loc['A']
    assert a.plays==966 and a.peak_day==DAY and a.peak_day_plays==961
    assert a.peak_day_share==pytest.approx(961/966)
    assert a.observed_days==2 and a.heavy_account_days==1 and a.heavy_account_day_plays==961
    assert result.loc['Absent','plays']==0 and pd.isna(result.loc['Absent','peak_day_share'])


def test_comparison_export_has_exact_zero_rows_remaining_and_original_intensity():
    rows=typed_rows([(DAY,'A','A',u,'x','x',13-u) for u in range(1,13)])
    answer=comparison_for_selection(compare_artists(rows),remaining_activity(rows),{'A':'A','B':'B'}).set_index('artist_key')
    assert answer.loc['A','original_plays_per_account']==6.5
    assert answer.loc['A','remaining_plays']==3 and answer.loc['A','remaining_accounts']==2
    assert answer.loc['A','top_ten_exclusion_applied']
    assert answer.loc['B','total_plays']==0 and answer.loc['B','remaining_plays']==0
    assert 'No observed activity' in answer.loc['B','observation']
    assert pd.isna(answer.loc['B','original_plays_per_account'])
    original=comparison_for_selection(compare_artists(rows),None,{'A':'A'})
    assert 'remaining_plays' not in original and not original.top_ten_exclusion_applied.any()


def test_unequal_periods_do_not_present_raw_total_percentage_as_comparable():
    rows=typed_rows([(DAY,'A','A',1,'x','x',2)])
    answer=period_comparison(rows,rows,['A'],(DAY,DAY),(DAY,date(2026,9,4))).iloc[0]
    assert answer.plays_difference==0 and answer.accounts_difference==0
    assert pd.isna(answer.plays_change) and pd.isna(answer.accounts_change)


def test_repeat_share_uses_all_original_accounts():
    rows=typed_rows([(DAY,'A','A',1,'x','x',5),(DAY,'A','A',2,'x','x',1),
                     (DAY,'A','A',3,'x','x',1),(DAY,'A','A',3,'y','y',1)])
    answer=single_song_summary(rows,['A']).iloc[0]
    assert answer.single_song_share==pytest.approx(2/3)
    assert answer.repeat_single_song_share==pytest.approx(1/3)


def test_credits_survive_workspace_changes_and_detail_follows_selector(source):
    with patch('src.load_data.resolve_source',return_value=source):
        app=AppTest.from_file('../dashboard.py',default_timeout=20).run()
        app.multiselect(key='artist_keys').set_value(['A','B']).run()
        app.radio(key='workspace').set_value('Credit groups').run()
        app.text_input(key='credit_search').set_value('B').run()
        app.multiselect(key='credits_A').set_value(['B']).run()
        assert app.dataframe[0].value.Plays.tolist()==[2,3]
        app.radio(key='workspace').set_value('Overview').run()
        app.radio(key='workspace').set_value('Credit groups').run()
        assert app.multiselect(key='credits_A').value==['B']
        assert app.dataframe[0].value.Plays.tolist()==[2,3]
        app.radio(key='workspace').set_value('Overview').run()
        app.button(key='open_detail').click().run()
        app.selectbox(key='detail_selector').set_value('B').run()
        assert app.session_state['detail_artist']=='B'
        assert not app.exception and not app.error
        assert any('One incremental submission extract' in w.value for w in app.warning)
        assert any('playback days' in c.value for c in app.caption)


def test_candidate_preview_does_not_change_group_counts(source):
    with patch('src.load_data.resolve_source',return_value=source):
        app=AppTest.from_file('../dashboard.py',default_timeout=20).run()
        app.multiselect(key='artist_keys').set_value(['A']).run()
        app.radio(key='workspace').set_value('Credit groups').run()
        app.text_input(key='credit_search').set_value('B').run()
        app.checkbox(key='preview_credit_enabled').set_value(True).run()
        assert not app.exception and not app.error
        assert app.dataframe[0].value.Plays.tolist()==[2,2]
        assert app.dataframe[1].value['Candidate plays'].tolist()==[1]
        assert app.dataframe[1].value['Accounts new to current group'].tolist()==[0]


def test_remaining_columns_have_plain_names(source):
    with patch('src.load_data.resolve_source',return_value=source):
        app=AppTest.from_file('../dashboard.py',default_timeout=20).run()
        app.multiselect(key='artist_keys').set_value(['A']).run()
        app.radio(key='workspace').set_value('Remaining listeners').run()
        assert not app.exception and not app.error
        assert not any('most_played_track_plays' in d.value.columns for d in app.dataframe)


def test_limit_is_explained_before_and_after_ten_selected(source):
    import src.load_data as loader
    meta=loader.load_startup(source)
    extra=pd.concat([meta.artists.iloc[[0]].copy() for _ in range(12)],ignore_index=True)
    extra['artist_key']=[f'Artist {i}' for i in range(12)];extra['artist_label']=extra.artist_key
    meta.artists=pd.concat([meta.artists,extra],ignore_index=True)
    with patch('src.load_data.resolve_source',return_value=source),patch('src.load_data.load_startup',return_value=meta),patch('src.load_data.load_rows',return_value=typed_rows([])):
        app=AppTest.from_file('../dashboard.py',default_timeout=20).run()
        assert any('at most 10' in c.value for c in app.caption)
        app.multiselect(key='artist_keys').set_value(extra.artist_key.head(10).tolist()).run()
        assert not app.exception and not app.error
        assert any('Only 10 of' in w.value for w in app.warning)
