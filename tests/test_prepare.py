from datetime import date
import json
import duckdb
import pytest
from src.prepare_data import prepare, normalize
from src.load_data import resolve_source

def event(u=1,a='A',t='a',stamp=1788393600):
    return dict(user_id=u,timestamp=stamp,track_metadata=dict(artist_name=a,track_name=t))

def test_prepare(tmp_path):
    raw=tmp_path/'raw'; raw.mkdir()
    events=[event()]*3+[event(t='b')]+[event(u=2)]*2
    (raw/'x.listens').write_text('\n'.join(map(json.dumps,events)))
    out=tmp_path/'prepared/v1'; m=prepare(raw,out)
    assert m['accepted_events']==6 and m['grouped_rows']==3 and m['distinct_accounts']==2
    assert sorted(x[0] for x in duckdb.sql(f"select play_count from read_parquet('{out}/counts/*.parquet')").fetchall())==[1,2,3]
    assert not (out.parent/'current').is_symlink()
    assert resolve_source(out.parent/'current').coverage_path.parent==out
    with pytest.raises(ValueError): prepare(raw,out)
    prepare(raw,out.parent/'v2'); assert out.exists()
    assert resolve_source(out.parent/'current').version=='v2'

def test_rules():
    assert normalize(event(stamp=1788393599),{})['playback_day_utc']==date(2026,9,2)
    assert normalize(event(stamp=1788393600),{})['playback_day_utc']==date(2026,9,3)
    assert normalize(event(a=' e\u0301 '),{})['artist_key']=='é'
    assert normalize(event(a='B'),{})['track_key']!=normalize(event(),{})['track_key']
    for field,values in [('user_id',[True,0,-1,2**63,'1']),('timestamp',[True,1.5,'1',10**40])]:
        for value in values:
            e=event(); e[field]=value
            with pytest.raises(ValueError): normalize(e,{})
    e=event(); del e['track_metadata']['track_name']
    with pytest.raises(ValueError): normalize(e,{})


def test_equivalent_encoded_artist_names_share_prepared_identity(tmp_path):
    names = ['Mumford & Sons', 'Mumford &amp; Sons',
             'Eric Clapton', '\ufeffEric Clapton']
    raw = tmp_path / 'raw'
    raw.mkdir()
    (raw / 'x.listens').write_text(
        '\n'.join(json.dumps(event(u=i + 1, a=name)) for i, name in enumerate(names)),
        encoding='utf-8',
    )

    prepared = tmp_path / 'prepared' / 'v1'
    prepare(raw, prepared)
    with duckdb.connect() as con:
        counts = con.execute(
            'SELECT artist_key, sum(play_count) FROM read_parquet(?) '
            'GROUP BY artist_key ORDER BY artist_key',
            [str(prepared / 'counts' / '*.parquet')],
        ).fetchall()
        index = con.execute(
            'SELECT artist_key, total_plays FROM read_parquet(?) ORDER BY artist_key',
            [str(prepared / 'artist_index.parquet')],
        ).fetchall()
    assert counts == [('Eric Clapton', 2), ('Mumford & Sons', 2)]
    assert index == counts

def test_rejection(tmp_path):
    (tmp_path/'x.listens').write_text(json.dumps(event())+'\n{bad\n[]\n'+json.dumps(event(u=False)))
    m=prepare(tmp_path,tmp_path/'out/v')
    assert (m['raw_events'],m['accepted_events'],m['rejected_events'])==(4,1,3)


def test_alias_conflict(tmp_path):
    from src.prepare_data import alias_map
    path=tmp_path/'aliases.json'
    path.write_text(json.dumps({'version':'reviewed-v1','aliases':[{'alias':' A ','target':'B'},{'alias':'A','target':'C'}]}))
    with pytest.raises(ValueError,match='Conflicting'): alias_map(path)
    path.write_text(json.dumps({'version':'reviewed-v1','aliases':[{'alias':' A ','target':'B'}]}))
    mapping,version=alias_map(path)
    assert normalize(event(),mapping)['artist_key']=='B' and version=='reviewed-v1'
