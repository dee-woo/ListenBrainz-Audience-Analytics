"""Independently query committed Parquet with SQL; compare with app functions.

Run from the repository root: uv run python -m scripts.validate_numbers
This records local calculation evidence, not public-app screenshot evidence.
"""
from datetime import date
import json
from pathlib import Path

import duckdb

from src.analysis import compare_artists
from src.contracts import LoadRequest
from src.explore import (account_profiles, combine_credits, daily_activity,
                         exclusion_sensitivity, period_comparison,
                         repeated_single_song, single_song_summary, track_distribution)
from src.load_data import load_rows, resolve_source


def validate_numbers():
    source = resolve_source(Path(__file__).resolve().parents[1] / 'prepared/current')
    first, last = date(2026, 9, 20), date(2026, 10, 19)
    keys = ['Taylor Swift', 'BTS', 'Waxahatchee', 'Mitski', 'Arcade Fire', 'The Arcade Fire', 'Arcade Fire, Owen Pallett', 'Arcade Fire & Owen Pallett']
    rows = load_rows(source, LoadRequest(tuple(keys), first, last))
    checks = []

    def check(name, app, independent, reference=None):
        if app != independent or (reference is not None and independent != reference):
            raise AssertionError(f'{name}: app={app}, independent={independent}, reference={reference}')
        checks.append({'check': name, 'app': app, 'independent_sql': independent, 'passed': True})

    with duckdb.connect() as con:
        con.read_parquet(str(source.rows_path)).create_view('all_counts')
        con.execute('CREATE TEMP TABLE selected AS SELECT * FROM all_counts WHERE playback_day_utc BETWEEN ? AND ?', [first, last])
        sql = "SELECT sum(play_count), count(DISTINCT user_id) FROM selected WHERE artist_key=?"
        c = compare_artists(rows).set_index('artist_key')
        for artist in ['Taylor Swift', 'BTS', 'Waxahatchee', 'Mitski']:
            independent = list(con.execute(sql, [artist]).fetchone())
            check(artist+' original plays/accounts', [int(c.loc[artist, 'total_plays']), int(c.loc[artist, 'distinct_accounts'])], independent)
        top_sql = """WITH a AS (SELECT user_id, sum(play_count) AS n FROM selected WHERE artist_key='Taylor Swift' GROUP BY user_id)
                     SELECT user_id, n FROM a ORDER BY n DESC, user_id LIMIT 10"""
        top = con.execute(top_sql).fetchall()
        check('Taylor Swift concentration numerator/accounts', [int(c.loc['Taylor Swift', 'top_account_plays']), int(c.loc['Taylor Swift', 'top_account_count'])], [sum(n for _, n in top), len(top)], [1557, 10])
        retained = account_profiles(rows, 'Taylor Swift', remaining=True)
        independent = con.execute('SELECT sum(play_count), count(DISTINCT user_id) FROM selected WHERE artist_key=? AND user_id NOT IN (SELECT unnest(?))', ['Taylor Swift', [u for u, _ in top]]).fetchone()
        check('Taylor Swift retained plays/accounts', [int(retained.plays.sum()), len(retained)], list(independent), [1840, 560])
        assert not set(retained.user_id) & {u for u, _ in top}
        singles = con.execute("SELECT user_id, sum(play_count) AS n FROM selected WHERE artist_key='Mitski' GROUP BY user_id HAVING count(DISTINCT track_key)=1 ORDER BY n DESC,user_id").fetchall()
        s = single_song_summary(rows, ['Mitski']).iloc[0]
        check('Mitski single-song / one-play / repeat accounts', [int(s.single_song_accounts), int(s.one_play_accounts), int(s.repeat_single_song_accounts)], [len(singles), sum(n == 1 for _, n in singles), sum(n >= 2 for _, n in singles)], [140, 119, 21])
        cohort = repeated_single_song(rows, 'Mitski')
        check('Mitski complete repeated cohort IDs and plays', [[int(u), int(n)] for u, n in zip(cohort.user_id, cohort.plays)], [[u, n] for u, n in singles if n >= 2])
        daily = daily_activity(rows, 'BTS', first, last)
        check('BTS daily total', int(daily.plays.sum()), con.execute("SELECT sum(play_count) FROM selected WHERE artist_key='BTS'").fetchone()[0], 177913)
        recent = rows[rows.playback_day_utc >= date(2026, 10, 18)]
        check('BTS October 18–19 daily total', int(daily_activity(recent, 'BTS', date(2026, 10, 18), last).plays.sum()), con.execute("SELECT sum(play_count) FROM selected WHERE artist_key='BTS' AND playback_day_utc>=DATE '2026-10-18'").fetchone()[0], 172979)
        tracks = track_distribution(recent, 'BTS', 139798)
        independent = con.execute("SELECT track_key, sum(play_count) AS n FROM selected WHERE artist_key='BTS' AND user_id=139798 AND playback_day_utc>=DATE '2026-10-18' GROUP BY track_key ORDER BY n DESC, track_key").fetchall()
        check('BTS account 139798 tracks/plays/top-track plays', [len(tracks), int(tracks.play_count.sum()), int(tracks.play_count.iloc[0])], [len(independent), sum(n for _, n in independent), independent[0][1]], [37, 6056, 736])
        ranks = con.execute("SELECT sum(play_count) AS n FROM selected WHERE artist_key='Waxahatchee' GROUP BY user_id ORDER BY n DESC, user_id").fetchall()
        sensitivity = exclusion_sensitivity(rows, 'Waxahatchee')
        check('Waxahatchee remaining accounts at 1/3/5/10', sensitivity.remaining_accounts.tolist(), [max(0, len(ranks)-n) for n in [1, 3, 5, 10]], [13, 11, 9, 4])
        check('Waxahatchee remaining plays at 1/3/5/10', sensitivity.remaining_plays.tolist(), [sum(p for (p,) in ranks[n:]) for n in [1, 3, 5, 10]])
        a = rows[rows.playback_day_utc <= date(2026, 10, 4)]
        b = rows[rows.playback_day_utc >= date(2026, 10, 5)]
        periods = period_comparison(a, b, ['Waxahatchee'], (first, date(2026, 10, 4)), (date(2026, 10, 5), last)).iloc[0]
        independent = con.execute("SELECT coalesce(sum(play_count) FILTER (WHERE playback_day_utc<=DATE '2026-10-04'),0), sum(play_count) FILTER (WHERE playback_day_utc>=DATE '2026-10-05'), count(DISTINCT user_id) FILTER (WHERE playback_day_utc<=DATE '2026-10-04'), count(DISTINCT user_id) FILTER (WHERE playback_day_utc>=DATE '2026-10-05') FROM selected WHERE artist_key='Waxahatchee'").fetchone()
        check('Waxahatchee period plays/accounts', [int(periods.period_1_plays), int(periods.period_2_plays), int(periods.period_1_accounts), int(periods.period_2_accounts)], list(independent), [0, 23, 0, 14])
        credits = keys[4:]
        group = compare_artists(combine_credits(rows, 'Arcade Fire', credits)).iloc[0]
        independent = con.execute('SELECT sum(play_count), count(DISTINCT user_id) FROM selected WHERE artist_key IN (SELECT unnest(?))', [credits]).fetchone()
        check('Reviewed Arcade Fire four-credit union', [int(group.total_plays), int(group.distinct_accounts)], list(independent), [243, 110])
    return {'prepared_version': source.version, 'first_day_utc': str(first), 'last_day_utc': str(last),
            'scope': 'Local app functions independently checked against SQL over committed Parquet; no live-app verification claimed', 'checks': checks}


if __name__ == '__main__':
    result = validate_numbers()
    output = Path(__file__).resolve().parents[1] / 'evidence/number-checks.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(f"{len(result['checks'])} independent checks passed; evidence/number-checks.json")
