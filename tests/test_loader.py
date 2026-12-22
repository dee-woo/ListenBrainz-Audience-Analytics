from datetime import date
import json
import pytest
from src.prepare_data import prepare
from src.load_data import resolve_source,load_startup,load_rows,DataError
from src.contracts import LoadRequest
from tests.test_prepare import event

@pytest.fixture
def source(tmp_path):
    raw=tmp_path/'raw'; raw.mkdir()
    (raw/'x.listens').write_text('\n'.join(json.dumps(e) for e in [event(),event(u=2,stamp=1788480000),event(a='B',stamp=1788566400)]))
    prepare(raw,tmp_path/'prepared/v1')
    return resolve_source(tmp_path/'prepared/current')

def test_loader(source):
    assert len(load_startup(source).artists)==2
    rows=load_rows(source,LoadRequest(('A','A'),date(2026,9,3),date(2026,9,4)))
    assert rows.play_count.sum()==2 and set(rows.artist_key)=={'A'}
    assert len(load_rows(source,LoadRequest(('A',),date(2026,9,4),date(2026,9,4))))==1
    empty=load_rows(source,LoadRequest(('B',),date(2026,9,3),date(2026,9,3)))
    assert empty.empty and str(empty.user_id.dtype)=='int64'
    for request in [LoadRequest(('unknown',),date(2026,9,3),date(2026,9,4)),LoadRequest(('A',),date(2026,9,4),date(2026,9,3)),LoadRequest(('A',),date(2020,1,1),date(2026,9,4))]:
        with pytest.raises(DataError): load_rows(source,request)
    small=resolve_source(source.coverage_path.parent,1)
    with pytest.raises(DataError,match='fewer artists'): load_rows(small,LoadRequest(('A',),date(2026,9,3),date(2026,9,4)))

def test_version(source):
    m=json.loads(source.coverage_path.read_text()); m['version']='wrong'; source.coverage_path.write_text(json.dumps(m))
    with pytest.raises(DataError,match='mismatch'): load_startup(source)

@pytest.mark.parametrize('column,value',[('user_id',None),('play_count',0),('artist_key',None)])
def test_corrupt_rows_fail(source,column,value):
    import pyarrow.parquet as pq
    import pyarrow as pa
    file=source.artist_index_path.parent/'counts/part-000.parquet'
    table=pq.read_table(file)
    data=table.to_pydict(); data[column][0]=value
    # Writers may mark columns non-nullable; relax that so the corrupt value can be written.
    schema=pa.schema([f.with_nullable(True) for f in table.schema])
    pq.write_table(pa.Table.from_pydict(data,schema=schema),file)
    # A null artist cannot be selected by a valid key; null user/count are caught.
    if column=='artist_key':
        # Required column schema incompatibility is detected at startup.
        table=pq.read_table(file).drop(['track_label']); pq.write_table(table,file)
        with pytest.raises(DataError,match='columns'): load_startup(source)
    else:
        with pytest.raises(DataError,match='null identities or invalid counts'):
            load_rows(source,LoadRequest(('A',),date(2026,9,3),date(2026,9,4)))
