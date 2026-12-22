from datetime import date
from pathlib import Path
import json
import math

from src.analysis import compare_artists, remaining_activity, listener_detail
from src.contracts import typed_rows

def test_numeric_id_tie_at_top_ten_cutoff():
    rows = typed_rows([
        (date(2026, 9, 3), 'A', 'A', user, 'a', 'a', plays)
        for user, plays in [(10, 4), (2, 4)]
        + [(user, 5) for user in range(20, 29)]
    ])
    detail = listener_detail(rows, 'A')
    comparison = compare_artists(rows).iloc[0]
    remaining = remaining_activity(rows).iloc[0]
    assert detail.user_id.tolist() == list(range(20, 29)) + [2]
    assert detail['rank'].tolist() == list(range(1, 11))
    assert comparison.top_account_count == 10
    assert comparison.total_plays == 53
    assert comparison.top_account_plays == 49
    assert math.isclose(comparison.top_10_share, 49 / 53)
    assert remaining.remaining_plays == 4
    assert remaining.remaining_accounts == 1


def test_detail_combines_track_plays_across_days():
    rows = typed_rows([
        (date(2026, 9, 3), 'A', 'A', 1, 'a', 'a', 3),
        (date(2026, 9, 4), 'A', 'A', 1, 'a', 'a', 3),
        (date(2026, 9, 3), 'A', 'A', 1, 'b', 'b', 5),
        (date(2026, 9, 3), 'A', 'A', 2, 'a', 'a', 8),
    ])
    detail = listener_detail(rows, 'A')
    assert detail.user_id.tolist() == [1, 2]
    first = detail.iloc[0]
    assert first.plays == 11
    assert first.distinct_tracks == 2
    assert first.most_played_track_key == 'a'
    assert first.most_played_track_plays == 6
    assert math.isclose(first.most_played_track_share, 6 / 11)
    second = detail.iloc[1]
    assert second.plays == 8
    assert second.most_played_track_plays == 8
    assert second.most_played_track_share == 1


def test_real_prepared_counts_match_manifest_and_index():
    import duckdb

    prepared = Path(__file__).resolve().parents[1] / 'prepared'
    version = (prepared / 'current').read_text().strip()
    root = prepared / version
    manifest = json.loads((root / 'manifest.json').read_text())
    with duckdb.connect() as con:
        totals = con.execute(
            'SELECT count(*), sum(play_count), count(DISTINCT user_id) '
            'FROM read_parquet(?)',
            [str(root / 'counts' / '*.parquet')],
        ).fetchone()
        actual = dict(con.execute(
            'SELECT artist_key, sum(play_count) '
            'FROM read_parquet(?) GROUP BY artist_key',
            [str(root / 'counts' / '*.parquet')],
        ).fetchall())
        index_rows = con.execute(
            'SELECT artist_key, total_plays FROM read_parquet(?)',
            [str(root / 'artist_index.parquet')],
        ).fetchall()
    assert totals[0] == manifest['grouped_rows']
    assert totals[1] == manifest['accepted_events']
    assert totals[2] == manifest['distinct_accounts']
    assert len(index_rows) == len(dict(index_rows))
    assert actual == dict(index_rows)
