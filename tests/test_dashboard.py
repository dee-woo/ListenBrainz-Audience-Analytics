from datetime import date
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from tests.test_loader import source
import src.load_data as loader


def test_dashboard_flow(source):
    real_load=loader.load_rows
    with patch('src.load_data.resolve_source',return_value=source), patch('src.load_data.load_rows',wraps=real_load) as loads:
        app=AppTest.from_file('../dashboard.py',default_timeout=20).run()
        assert not app.exception and not app.error
        assert loads.call_count==0
        assert any('Choose at least one artist' in x.value for x in app.info)
        app.multiselect[0].set_value(['A','B']).run()
        assert not app.exception and len(app.dataframe)==1
        assert set(app.dataframe[0].value.Artist)=={'A','B'}
        calls=loads.call_count
        app.toggle[0].set_value(True).run()
        assert not app.error and loads.call_count==calls
        assert 'Remaining plays' in app.dataframe[0].value
        app.button(key='open_detail').click().run()
        assert len(app.dataframe)==2
        assert set(app.dataframe[1].value['Account ID'])=={'1','2'}
        app.date_input[0].set_value((date(2026,9,3),date(2026,9,3))).run()
        assert not app.exception
        table=app.dataframe[0].value.set_index('Artist')
        assert table.loc['B','Total plays']==0 and table.loc['B','Original top-10 share']=='N/A'
        assert any('No observed activity' in x.value for x in app.markdown)
        assert len(app.dataframe)==2
        app.multiselect[0].set_value(['B']).run()
        assert len(app.dataframe)==1
        app.multiselect[0].set_value([]).run()
        assert not app.error and len(app.dataframe)==0


def test_loading_error(source):
    with patch('src.load_data.resolve_source',return_value=source),patch('src.load_data.load_rows',side_effect=loader.DataError('Select fewer artists or a shorter date range.')):
        app=AppTest.from_file('../dashboard.py',default_timeout=20).run()
        app.multiselect[0].set_value(['A']).run()
        assert app.error and 'fewer artists' in app.error[0].value
        assert len(app.dataframe)==0


def test_version_change(source,tmp_path):
    import shutil,json
    newer=source.coverage_path.parent.parent/'v2'
    shutil.copytree(source.coverage_path.parent,newer)
    m=json.loads((newer/'manifest.json').read_text()); m['version']='v2'; (newer/'manifest.json').write_text(json.dumps(m))
    new_source=loader.resolve_source(newer)
    selected=[source]
    with patch('src.load_data.resolve_source',side_effect=lambda *a,**kw:selected[0]):
        app=AppTest.from_file('../dashboard.py',default_timeout=20).run()
        app.multiselect[0].set_value(['A']).run()
        app.button(key='open_detail').click().run()
        assert app.session_state['detail_open']
        selected[0]=new_source
        app.run()
        assert not app.error and not app.session_state['detail_open']
        assert app.session_state['data_version']=='v2'
        assert any('version changed' in x.value for x in app.warning)


def test_artist_search_is_bounded(source):
    import pandas as pd
    meta=loader.load_startup(source)
    extra=pd.concat([meta.artists.iloc[[0]].copy() for _ in range(100)],ignore_index=True)
    extra['artist_key']=[f'Search Artist {i:03}' for i in range(100)]
    extra['artist_label']=extra.artist_key
    meta.artists=pd.concat([meta.artists,extra],ignore_index=True)
    with patch('src.load_data.resolve_source',return_value=source), patch('src.load_data.load_startup',return_value=meta):
        app=AppTest.from_file('../dashboard.py',default_timeout=20).run()
        assert not app.exception and len(app.multiselect[0].options)==50
        app.text_input(key='artist_search').set_value('a').run()
        app.multiselect[0].set_value(['A']).run()
        assert not app.exception and not app.error
        app.text_input(key='artist_search').set_value('search artist 099').run()
        assert set(app.multiselect[0].options)=={'A','Search Artist 099'}
        assert app.multiselect[0].value==['A']
        app.text_input(key='artist_search').set_value('[no match]').run()
        assert app.multiselect[0].options==['A']
        assert not app.exception and not app.error


def test_exploration_workspaces_and_empty_states(source):
    with patch('src.load_data.resolve_source', return_value=source):
        app = AppTest.from_file('../dashboard.py', default_timeout=20).run()
        app.multiselect[0].set_value(['A', 'B']).run()
        for name in ['Remaining listeners', 'Daily activity', 'Audience patterns', 'Exclusion sensitivity', 'Compare periods']:
            app.radio(key='workspace').set_value(name).run()
            assert not app.exception and not app.error, name
            assert len(app.dataframe) >= (0 if name == 'Remaining listeners' else 1)
        app.date_input(key='second_dates').set_value((date(2026,9,3),)).run()
        assert not app.exception and app.warning
        app.radio(key='workspace').set_value('Credit groups').run()
        app.text_input(key='credit_search').set_value('B').run()
        app.multiselect(key='credits_A').set_value(['B']).run()
        assert not app.exception and not app.error
        assert app.dataframe[0].value['Plays'].tolist() == [2, 3]
        assert app.dataframe[0].value['Distinct accounts'].tolist() == [2, 2]
        app.radio(key='workspace').set_value('Overview').run()
        app.button(key='open_detail').click().run()
        app.checkbox(key='show_tracks').set_value(True).run()
        assert not app.exception and not app.error
        assert len(app.dataframe) == 3


def test_exploration_reconciles_focus_when_selected_artist_changes(source):
    with patch('src.load_data.resolve_source', return_value=source):
        app = AppTest.from_file('../dashboard.py', default_timeout=20).run()
        app.multiselect(key='artist_keys').set_value(['A']).run()
        for workspace, focus in [('Credit groups', 'group_artist'), ('Daily activity', 'daily_artist'), ('Remaining listeners', 'remaining_artist'), ('Audience patterns', 'cohort_artist'), ('Exclusion sensitivity', 'sensitivity_artist')]:
            app.multiselect(key='artist_keys').set_value(['A']).run()
            app.radio(key='workspace').set_value(workspace).run()
            assert app.selectbox(key=focus).value == 'A'
            app.multiselect(key='artist_keys').set_value(['B']).run()
            assert not app.exception and not app.error
            assert app.selectbox(key=focus).value == 'B'
        app.radio(key='workspace').set_value('Overview').run()
        app.multiselect(key='artist_keys').set_value(['A']).run()
        app.button(key='open_detail').click().run()
        app.checkbox(key='show_tracks').set_value(True).run()
        app.date_input(key='dates').set_value((date(2026,9,4),date(2026,9,4))).run()
        assert not app.exception and not app.error
        assert app.selectbox(key='track_account').value == 2


def test_credit_review_table_is_visible_for_selected_credit(source):
    with patch('src.load_data.resolve_source', return_value=source):
        app = AppTest.from_file('../dashboard.py', default_timeout=20).run()
        app.multiselect(key='artist_keys').set_value(['A']).run()
        app.radio(key='workspace').set_value('Credit groups').run()
        app.text_input(key='credit_search').set_value('B').run()
        app.multiselect(key='credits_A').set_value(['B']).run()
        assert not app.exception and not app.error
        review = app.dataframe[1].value
        assert review['Added credit'].tolist() == ['B']
        assert review['Plays'].tolist() == [1]
        assert 'New to group so far' in review.columns
        assert 'Top account share' in review.columns
        assert 'First playback day (UTC)' in review.columns
