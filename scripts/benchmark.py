"""Run each measured request in a separate process for meaningful RSS."""
from datetime import date
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.load_data import resolve_source,load_startup,load_rows
from src.contracts import LoadRequest
from src.analysis import compare_artists,remaining_activity,listener_detail
from src.process_memory import peak_rss_mb

if __name__=='__main__':
    source=resolve_source(sys.argv[1],int(sys.argv[3]) if len(sys.argv)>3 else 500_000)
    start=time.perf_counter(); meta=load_startup(source); startup=time.perf_counter()-start
    mode=sys.argv[2]
    order=meta.artists.sort_values('total_plays',ascending=False)
    first=date.fromisoformat(meta.manifest['first_day_utc']); last=date.fromisoformat(meta.manifest['last_day_utc'])
    keys=tuple(order.artist_key.head(1 if mode=='narrow' else 100 if mode=='broad' else len(order)))
    start=time.perf_counter()
    try:
        rows=load_rows(source,LoadRequest(keys,first,last)); load_time=time.perf_counter()-start
        start_analysis=time.perf_counter(); comparison=compare_artists(rows); remaining_activity(rows); listener_detail(rows,keys[0]); analysis_time=time.perf_counter()-start_analysis
        result=dict(mode=mode,startup_seconds=startup,artists=len(keys),returned_rows=len(rows),summed_plays=int(rows.play_count.sum()),load_seconds=load_time,analysis_seconds=analysis_time,total_seconds=time.perf_counter()-start,frame_mb=rows.memory_usage(deep=True).sum()/1e6)
    except Exception as e:
        result=dict(mode=mode,startup_seconds=startup,artists=len(keys),error=str(e),total_seconds=time.perf_counter()-start)
    result['peak_rss_mb']=peak_rss_mb()
    print(json.dumps(result,indent=2))
