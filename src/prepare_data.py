"""Bounded raw validation and immutable prepared-version publication."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import shutil
import time
import unicodedata
import uuid
import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
if __package__:
    from .process_memory import peak_rss_mb
else:
    from process_memory import peak_rss_mb

SCHEMA = pa.schema([('playback_day_utc',pa.date32()), *[(x,pa.string()) for x in ['artist_key','artist_label']], ('user_id',pa.int64()), *[(x,pa.string()) for x in ['track_key','track_label']], ('play_count',pa.int64())])
COVERAGE = 'Observed ListenBrainz accounts, not the whole music market. A submission dump may include imported history; observed playback bounds do not imply complete date coverage. Artist and track names are client-supplied text. Repeated listens are retained.'

def label(value):
    if not isinstance(value,str) or not value.strip():
        raise ValueError('missing_name')
    return unicodedata.normalize('NFC',value.strip())


# These characters change neither the visible artist credit nor its pronunciation.
# Keep joiners (U+200C/U+200D): they can change words and emoji in real names.
ARTIST_FORMAT_NOISE = {'\u00ad', '\u200b', '\u200e', '\u202e', '\u2063', '\ufeff', '\U000e0020'}


def artist_label(value):
    name = label(value)
    for _ in range(5):
        decoded = html.unescape(name)
        if decoded == name:
            break
        name = decoded
    cleaned = ''.join(char for char in name if char not in ARTIST_FORMAT_NOISE).strip()
    # Do not turn an all-format credit into an empty key or silently discard its plays.
    return label(cleaned if cleaned else name)

def normalize(event, aliases):
    if not isinstance(event,dict): raise ValueError('not_object')
    uid = event.get('user_id')
    if type(uid) is not int or not 0 < uid <= 2**63-1: raise ValueError('invalid_user_id')
    stamp = event.get('timestamp')
    if type(stamp) is not int: raise ValueError('invalid_timestamp')
    try: day = datetime.fromtimestamp(stamp,timezone.utc).date()
    except (ValueError,OverflowError,OSError): raise ValueError('invalid_timestamp')
    tm = event.get('track_metadata')
    if not isinstance(tm,dict): raise ValueError('missing_name')
    artist,track = artist_label(tm.get('artist_name')),label(tm.get('track_name'))
    artist = aliases.get(artist,artist)
    return dict(playback_day_utc=day,artist_key=artist,artist_label=artist,user_id=uid,track_key=json.dumps([artist,track],ensure_ascii=False,separators=(',',':')),track_label=track,play_count=1)

def alias_map(path):
    if path is None: return {},'identity-v1'
    obj=json.loads(Path(path).read_text())
    if not isinstance(obj.get('version'),str): raise ValueError('Alias map requires version')
    result={}
    for item in obj['aliases']:
        a,b=artist_label(item['alias']),artist_label(item['target'])
        if a in result and result[a]!=b: raise ValueError('Conflicting alias targets')
        result[a]=b
    if any(b in result and result[b]!=b for b in result.values()): raise ValueError('Alias chains are ambiguous')
    return result,obj['version']

def prepare(source,output,aliases_path=None):
    started=time.perf_counter(); source=Path(source); output=Path(output)
    if output.exists() or output.is_symlink(): raise ValueError('Output version already exists')
    files=sorted(source.rglob('*.listens'))
    if not files: raise ValueError('No .listens files in explicit source')
    aliases,mapping_version=alias_map(aliases_path)
    output.parent.mkdir(parents=True,exist_ok=True)
    stage=output.parent / ('.staging-'+uuid.uuid4().hex); stage.mkdir()
    (stage/'batches').mkdir(); (stage/'counts').mkdir(); (stage/'spill').mkdir()
    reasons=Counter(); total=accepted=0; batch=[]; checksums={}
    def flush():
        if batch:
            pq.write_table(pa.Table.from_pylist(batch,schema=SCHEMA),stage/'batches'/f'{uuid.uuid4().hex}.parquet',compression='zstd'); batch.clear()
    try:
        for file in files:
            digest=hashlib.sha256()
            with file.open('rb') as stream:
                for raw in stream:
                    digest.update(raw); total+=1
                    try:
                        try: event=json.loads(raw,parse_constant=lambda _: (_ for _ in ()).throw(json.JSONDecodeError('Invalid constant','',0)))
                        except (json.JSONDecodeError,UnicodeDecodeError): raise ValueError('malformed_json')
                        row=normalize(event,aliases)
                    except ValueError as e: reasons[str(e)]+=1; continue
                    batch.append(row); accepted+=1
                    if len(batch)>=25000: flush()
            checksums[str(file.relative_to(source))]=digest.hexdigest()
        flush()
        if not accepted: raise ValueError('No accepted events')
        con=duckdb.connect(); con.execute("SET memory_limit='1GB'"); con.execute('SET threads=2'); con.execute('SET temp_directory=?',[str(stage/'spill')])
        con.read_parquet(str(stage/'batches/*.parquet')).create_view('raw')
        con.execute('COPY (SELECT playback_day_utc,artist_key,artist_label,user_id,track_key,track_label,SUM(play_count)::BIGINT play_count FROM raw GROUP BY ALL ORDER BY artist_key,playback_day_utc) TO ? (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 32768)',[str(stage/'counts/part-000.parquet')])
        con.read_parquet(str(stage/'counts/*.parquet')).create_view('counts')
        con.execute('COPY (SELECT artist_key, min(artist_label) artist_label,min(playback_day_utc) first_day_utc,max(playback_day_utc) last_day_utc,sum(play_count)::BIGINT total_plays FROM counts GROUP BY artist_key ORDER BY artist_key) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)',[str(stage/'artist_index.parquet')])
        con.execute('COPY (SELECT DISTINCT user_id FROM raw ORDER BY user_id) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)',[str(stage/'account_index.parquet')])
        n,plays,users,first,last=con.execute('SELECT count(*),sum(play_count),count(distinct user_id),min(playback_day_utc),max(playback_day_utc) FROM counts').fetchone()
        invalid=con.execute('SELECT count(*) FROM counts WHERE playback_day_utc IS NULL OR artist_key IS NULL OR artist_label IS NULL OR user_id IS NULL OR track_key IS NULL OR track_label IS NULL OR play_count IS NULL OR play_count<=0 OR user_id<=0').fetchone()[0]
        unique=con.execute('SELECT count(*) FROM (SELECT playback_day_utc,artist_key,user_id,track_key FROM counts GROUP BY ALL)').fetchone()[0]
        index_diff=con.execute('SELECT count(*) FROM ((SELECT artist_key,min(artist_label),min(playback_day_utc),max(playback_day_utc),sum(play_count)::BIGINT FROM counts GROUP BY artist_key) EXCEPT SELECT * FROM read_parquet(?))',[str(stage/'artist_index.parquet')]).fetchone()[0]
        account_n=con.execute('SELECT count(*) FROM read_parquet(?)',[str(stage/'account_index.parquet')]).fetchone()[0]
        if not (total==accepted+sum(reasons.values()) and plays==accepted and invalid==0 and unique==n and index_diff==0 and account_n==users):
            raise ValueError('Preparation acceptance checks failed')
        con.close(); shutil.rmtree(stage/'batches'); shutil.rmtree(stage/'spill')
        report=dict(raw_events=total,accepted_events=accepted,rejected_events=sum(reasons.values()),rejection_reasons=dict(reasons),grouped_rows=n,distinct_accounts=users,validation_passed=True,elapsed_seconds=time.perf_counter()-started,peak_rss_mb=peak_rss_mb())
        manifest=dict(version=output.name,schema_version=1,preparation_version=1,mapping_version=mapping_version,account_names='Not included. Accounts are listed by numeric ID only.',source_dump=source.name,source_files=checksums,raw_bytes=sum(p.stat().st_size for p in files),submission_window='See exact source dump name; archive TIMESTAMP is retained in raw source.',first_day_utc=str(first),last_day_utc=str(last),coverage=COVERAGE,**report)
        bounds=[]
        for name in ['START_TIMESTAMP','END_TIMESTAMP']:
            paths=list(source.rglob(name))
            if paths: bounds.append(paths[0].read_text().strip())
        if bounds: manifest['submission_window']=' through '.join(bounds)
        manifest['prepared_bytes']=sum(p.stat().st_size for p in stage.rglob('*.parquet'))
        (stage/'validation.json').write_text(json.dumps(report,indent=2)); (stage/'manifest.json').write_text(json.dumps(manifest,indent=2))
        stage.rename(output)
        pointer=output.parent/('.current-'+uuid.uuid4().hex)
        pointer.write_text(output.name+'\n',encoding='utf-8')
        os.replace(pointer,output.parent/'current')
        return manifest
    except BaseException:
        shutil.rmtree(stage,ignore_errors=True); raise

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--source',required=True); p.add_argument('--output',required=True); p.add_argument('--alias-map'); a=p.parse_args()
    print(json.dumps(prepare(a.source,a.output,a.alias_map),indent=2))
