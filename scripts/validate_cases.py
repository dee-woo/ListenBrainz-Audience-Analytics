"""Reproduce additional worked-case values with independent DuckDB SQL.

Run: uv run python -m scripts.validate_cases
This supplements validate_numbers; it does not establish complete source coverage.
"""
from datetime import date
import json
from pathlib import Path
import duckdb
from src.analysis import compare_artists
from src.contracts import LoadRequest
from src.explore import combine_credits
from src.load_data import load_rows, resolve_source

ROOT = Path(__file__).resolve().parents[1]
GAGA = ['Lady Gaga', 'Lady Gaga, Bruno Mars', 'Lady Gaga / Bradley Cooper',
        'Lady Gaga & Bruno Mars', 'Lady Gaga & Bradley Cooper', 'Lady Gaga, Bradley Cooper']
ARCADE = ['Arcade Fire', 'The Arcade Fire', 'Arcade Fire, Owen Pallett', 'Arcade Fire & Owen Pallett']

def validate_cases():
    source = resolve_source(ROOT / 'prepared/current')
    checks = []
    def check(label, actual, expected):
        if actual != expected:
            raise AssertionError(f'{label}: {actual} != {expected}')
        checks.append({'check': label, 'actual': actual, 'expected': expected, 'passed': True})
    with duckdb.connect() as db:
        db.read_parquet(str(source.rows_path)).create_view('r')
        def totals(keys, first, last):
            return list(db.execute('SELECT coalesce(sum(play_count),0), count(DISTINCT user_id) FROM r WHERE artist_key IN (SELECT unnest(?)) AND playback_day_utc BETWEEN ? AND ?', [keys, first, last]).fetchone())
        first, last = date(2026,9,20), date(2026,10,19)
        exact = totals(GAGA[:1], first, last); group = totals(GAGA, first, last)
        check('Elena exact Lady Gaga SQL plays/accounts', exact, [1105,441])
        expected_group = [1173,479] if source.version == '20261019-v2' else [1172,478]
        check('Elena six-credit SQL union plays/accounts', group, expected_group)
        rows = load_rows(source, LoadRequest(tuple(GAGA),first,last))
        app = compare_artists(combine_credits(rows, GAGA[0], GAGA[1:])).iloc[0]
        check('Elena app group equals independent SQL', [int(app.total_plays),int(app.distinct_accounts)], group)
        check('Elena added scope plays/new accounts', [group[0]-exact[0],group[1]-exact[1]], [expected_group[0]-1105,expected_group[1]-441])
        check('Nora first period SQL plays/accounts', totals(['Waxahatchee'],first,date(2026,10,4)), [0,0])
        check('Nora second period SQL plays/accounts', totals(['Waxahatchee'],date(2026,10,5),last), [23,14])
        daily=db.execute("SELECT strftime(playback_day_utc,'%Y-%m-%d'),count(*),sum(play_count),count(DISTINCT user_id) FROM r WHERE artist_key='Waxahatchee' AND playback_day_utc BETWEEN ? AND ? GROUP BY 1 ORDER BY 1",[first,last]).fetchall()
        check('Nora nonempty days: date/prepared rows/plays/accounts', [list(x) for x in daily], [['2026-10-17',1,1,1],['2026-10-18',19,22,14]])
        check('Theo all-observed exact plays/accounts',totals(ARCADE[:1],date(2005,2,13),last),[1657,121])
        check('Theo all-observed four-credit union',totals(ARCADE,date(2005,2,13),last),[2014,127])
        extra=db.execute("SELECT sum(play_count),count(DISTINCT user_id),count(DISTINCT user_id) FILTER(WHERE user_id NOT IN (SELECT user_id FROM r WHERE artist_key='Arcade Fire')),strftime(min(playback_day_utc),'%Y-%m-%d'),strftime(max(playback_day_utc),'%Y-%m-%d') FROM r WHERE artist_key='The Arcade Fire'").fetchone()
        check('Theo added credit: plays/accounts/new/first/last',list(extra),[352,4,3,'2007-01-09','2026-10-18'])
        heavy=db.execute("SELECT sum(play_count),strftime(min(playback_day_utc),'%Y-%m-%d'),strftime(max(playback_day_utc),'%Y-%m-%d') FROM r WHERE artist_key='The Arcade Fire' AND user_id=217698").fetchone()
        check('Theo historical top-account plays and bounds',list(heavy),[326,'2007-01-09','2012-05-20'])
        check('Lena single-song screenshot arithmetic',round(140/195*100,1),71.8)
        check('Lena repeated single-song arithmetic',round(21/195*100,1),10.8)
        check('Maya plays per observed account', [round(3397/570,2),round(177913/727,2)],[5.96,244.72])
    return {'checked_on':'2026-11-08','prepared_version':source.version,'method':'Independent SQL over committed prepared Parquet plus explicitly labelled arithmetic; app comparison for Elena. Completeness and target-population fit are not established.','gaga_reviewed_credits':GAGA,'checks':checks}

if __name__ == '__main__':
    result=validate_cases()
    (ROOT/'evidence').mkdir(exist_ok=True)
    (ROOT/'evidence/case-checks.json').write_text(json.dumps(result,indent=2)+'\n')
    print(f"{len(result['checks'])} supplementary case checks passed; evidence/case-checks.json")
