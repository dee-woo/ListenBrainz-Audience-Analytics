"""The sole application-time prepared-data access boundary."""
from datetime import date
import json
from pathlib import Path
import duckdb
import pandas as pd
from src.contracts import COLUMNS, PreparedSource, LoadRequest, StartupMetadata, typed_rows

class DataError(ValueError): pass

def resolve_source(directory, request_row_limit=500_000):
    root=Path(directory).resolve(strict=True)
    if root.is_file():
        # Publication uses a UTF-8 sibling-version pointer, also safe in Windows clones.
        version=root.read_text(encoding='utf-8').strip()
        if not version or version in {'.','..'} or '/' in version or '\\' in version or ':' in version:
            raise DataError('Invalid prepared version pointer')
        root=(root.parent/version).resolve(strict=True)
    if not all((root/p).exists() for p in ['manifest.json','validation.json','artist_index.parquet','account_index.parquet','counts']):
        raise DataError('Prepared version is incomplete. Run preparation first.')
    return PreparedSource(root/'counts/*.parquet',root/'artist_index.parquet',root/'manifest.json',root.name,request_row_limit)

def connection():
    con=duckdb.connect(); con.execute("SET memory_limit='1GB'"); con.execute('SET threads=2')
    return con

def _manifest(source):
    m=json.loads(source.coverage_path.read_text())
    if m.get('version')!=source.version or m.get('schema_version')!=1 or not m.get('validation_passed'):
        raise DataError('Prepared schema/version/validation mismatch')
    if m['accepted_events']<=0 or m['raw_events']!=m['accepted_events']+m['rejected_events']:
        raise DataError('Manifest counts are invalid')
    return m

def load_startup(source):
    try:
        m=_manifest(source)
        with connection() as con:
            artists=con.execute('SELECT * FROM read_parquet(?) ORDER BY artist_key',[str(source.artist_index_path)]).df()
            schema=con.execute('DESCRIBE SELECT * FROM read_parquet(?)',[str(source.rows_path)]).fetchall()
        expected=['DATE','VARCHAR','VARCHAR','BIGINT','VARCHAR','VARCHAR','BIGINT']
        if [r[0] for r in schema]!=COLUMNS or [r[1] for r in schema]!=expected: raise DataError('Invalid prepared columns/types')
        if artists.empty or artists.isna().any().any() or artists.artist_key.duplicated().any() or (artists.total_plays<=0).any():
            raise DataError('Invalid artist index')
        if sum(map(int,artists.total_plays))!=m['accepted_events'] or str(artists.first_day_utc.min().date())!=m['first_day_utc'] or str(artists.last_day_utc.max().date())!=m['last_day_utc']:
            raise DataError('Artist index and manifest disagree')
        return StartupMetadata(artists,m)
    except DataError: raise
    except Exception as e: raise DataError(f'Cannot open prepared metadata: {e}') from e

PREDICATE='FROM read_parquet(?) WHERE artist_key IN (SELECT unnest(?)) AND playback_day_utc >= ? AND playback_day_utc < ? + INTERVAL 1 DAY'

def load_rows(source,request):
    try:
        meta=load_startup(source)
        keys=list(dict.fromkeys(request.artist_keys))
        available_keys=set(meta.artists.artist_key)
        if not keys or any(not isinstance(k,str) or k not in available_keys for k in keys): raise DataError('Choose at least one exact available artist key')
        first,last=request.first_day_utc,request.last_day_utc
        if type(first) is not date or type(last) is not date or first>last: raise DataError('Playback dates must be complete and ordered')
        if first<date.fromisoformat(meta.manifest['first_day_utc']) or last>date.fromisoformat(meta.manifest['last_day_utc']): raise DataError('Playback dates are outside observed bounds')
        params=[str(source.rows_path),keys,first,last]
        with connection() as con:
            count=con.execute('SELECT count(*) '+PREDICATE,params).fetchone()[0]
            if count>source.request_row_limit: raise DataError(f'Request has {count:,} prepared rows (limit {source.request_row_limit:,}). Select fewer artists or a shorter date range.')
            rows=con.execute('SELECT '+', '.join(COLUMNS)+' '+PREDICATE+' ORDER BY playback_day_utc,artist_key,user_id,track_key',params).df()
        if rows.isna().any().any() or (rows.user_id<=0).any() or (rows.play_count<=0).any(): raise DataError('Selected prepared rows contain null identities or invalid counts')
        for key,col in [('artist_key','artist_label'),('track_key','track_label')]:
            if (rows.groupby(key)[col].nunique()>1).any(): raise DataError('Prepared rows contain inconsistent labels')
        return typed_rows(rows)
    except DataError: raise
    except Exception as e: raise DataError(f'Cannot load selected prepared rows: {e}') from e
