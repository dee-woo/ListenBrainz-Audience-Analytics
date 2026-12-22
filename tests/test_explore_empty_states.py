from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from tests.test_loader import source


DASHBOARD = Path(__file__).resolve().parents[1] / 'dashboard.py'
DAY = date(2026, 9, 3)


def activity_messages(app):
    return [item.value for item in app.info if 'No activity was observed' in item.value]


@pytest.mark.parametrize('workspace', ['Audience patterns', 'Exclusion sensitivity'])
def test_inactive_artist_replaces_tables_and_downloads_with_message(source, workspace):
    with patch('src.load_data.resolve_source', return_value=source):
        app = AppTest.from_file(str(DASHBOARD), default_timeout=20).run()
        app.multiselect(key='artist_keys').set_value(['B']).run()
        app.date_input(key='dates').set_value((DAY, DAY)).run()
        app.radio(key='workspace').set_value(workspace).run()

        assert not app.exception and not app.error
        messages = activity_messages(app)
        assert len(messages) == 1
        assert 'B' in messages[0] and 'selected data' in messages[0]
        assert '2026-09-03' in messages[0] and 'UTC' in messages[0]
        assert len(app.dataframe) == 0
        assert len(app.get('download_button')) == 0

        # An active date must restore results without a stale no-activity message.
        app.date_input(key='dates').set_value((date(2026, 9, 5),) * 2).run()
        assert not app.exception and not app.error
        assert not activity_messages(app)
        assert len(app.dataframe) > 0
        assert len(app.get('download_button')) > 0


def test_patterns_keeps_active_artist_when_focused_artist_is_inactive(source):
    with patch('src.load_data.resolve_source', return_value=source):
        app = AppTest.from_file(str(DASHBOARD), default_timeout=20).run()
        app.multiselect(key='artist_keys').set_value(['A', 'B']).run()
        app.date_input(key='dates').set_value((DAY, DAY)).run()
        app.radio(key='workspace').set_value('Audience patterns').run()
        app.selectbox(key='cohort_artist').set_value('B').run()

        assert not app.exception and not app.error
        assert len(activity_messages(app)) == 1
        assert 'B' in activity_messages(app)[0]
        assert len(app.dataframe) == 1
        summary = app.dataframe[0].value
        assert summary.Artist.tolist() == ['A']
        assert summary['All accounts'].tolist() == [1]
        assert summary['Single-song share'].tolist() == ['100.0%']
        assert len(app.get('download_button')) == 1

        # A has plays but no repeated single-song accounts: it is still active.
        app.selectbox(key='cohort_artist').set_value('A').run()
        assert not app.exception and not app.error
        assert len(activity_messages(app)) == 1
        assert 'B' in activity_messages(app)[0]
        assert len(app.dataframe) == 2
        assert app.dataframe[1].value.empty
        assert len(app.get('download_button')) == 2


def test_sensitivity_checks_focused_artist_in_mixed_selection(source):
    with patch('src.load_data.resolve_source', return_value=source):
        app = AppTest.from_file(str(DASHBOARD), default_timeout=20).run()
        app.multiselect(key='artist_keys').set_value(['A', 'B']).run()
        app.date_input(key='dates').set_value((DAY, DAY)).run()
        app.radio(key='workspace').set_value('Exclusion sensitivity').run()
        app.selectbox(key='sensitivity_artist').set_value('B').run()
        assert not app.exception and not app.error
        assert len(activity_messages(app)) == 1
        assert len(app.dataframe) == 0
        assert len(app.get('download_button')) == 0

        app.selectbox(key='sensitivity_artist').set_value('A').run()
        assert not app.exception and not app.error
        assert not activity_messages(app)
        assert app.dataframe[0].value['Actual accounts removed'].tolist() == [1] * 4
        assert app.dataframe[0].value['Share of accounts removed'].tolist() == ['100.0%'] * 4
