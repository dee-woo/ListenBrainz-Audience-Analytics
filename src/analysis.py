"""Pure weighted audience metrics over a bounded, unexcluded slice."""
from datetime import date
from numbers import Integral
import pandas as pd
from src.contracts import COLUMNS

COMPARE={'artist_key':'string','artist_label':'string','total_plays':'int64','distinct_accounts':'int64','top_account_plays':'int64','top_account_count':'int64','top_10_share':'float64','equal_listening_top_10_share':'float64'}
REMAIN={'artist_key':'string','artist_label':'string','remaining_plays':'int64','remaining_accounts':'int64','excluded_plays':'int64','excluded_accounts':'int64','original_top_10_share':'float64'}
DETAIL={'artist_key':'string','artist_label':'string','rank':'int64','user_id':'int64','plays':'int64','distinct_tracks':'int64','most_played_track_key':'string','most_played_track_label':'string','most_played_track_plays':'int64','most_played_track_share':'float64'}

def table(records,schema): return pd.DataFrame(records,columns=list(schema)).astype(schema)

def validate(rows,top_n):
    if type(top_n) is not int or top_n<=0: raise ValueError('top_n must be a positive integer')
    if not isinstance(rows,pd.DataFrame) or any(c not in rows for c in COLUMNS): raise ValueError('Missing prepared columns')
    if rows.empty: return
    if rows[COLUMNS].isna().any().any(): raise ValueError('Null required values')
    for c in ['artist_key','artist_label','track_key','track_label']:
        if not rows[c].map(lambda x:isinstance(x,str) and bool(x.strip())).all(): raise ValueError('Invalid name/key')
    if not rows.playback_day_utc.map(lambda x:isinstance(x,date)).all(): raise ValueError('Invalid playback date')
    for c in ['user_id','play_count']:
        if not rows[c].map(lambda x:isinstance(x,Integral) and not isinstance(x,bool) and 0<int(x)<=2**63-1).all(): raise ValueError('Invalid ID/count')
    if sum(map(int,rows.play_count))>2**63-1: raise OverflowError('Play counts exceed int64')
    for key,col in [('artist_key','artist_label'),('track_key','track_label')]:
        if (rows.groupby(key)[col].nunique()>1).any(): raise ValueError('Inconsistent labels')
    if (rows.groupby('track_key').artist_key.nunique()>1).any(): raise ValueError('Track keys must be artist scoped')

def ranked(rows):
    counts=rows.groupby(['artist_key','user_id'],sort=False,as_index=False).play_count.sum()
    counts=counts.sort_values(['artist_key','play_count','user_id'],ascending=[True,False,True],kind='stable')
    counts['rank']=counts.groupby('artist_key').cumcount()+1
    return counts

def compare_artists(rows,top_n=10):
    validate(rows,top_n)
    result=[]; accounts=ranked(rows)
    for artist,group in rows.groupby('artist_key',sort=True):
        ac=accounts[accounts.artist_key==artist]; top=ac.head(top_n)
        total=int(group.play_count.sum()); heavy=int(top.play_count.sum())
        # Share the top accounts would hold if every account played equally: the arithmetic floor for this audience size.
        result.append([artist,group.artist_label.iloc[0],total,len(ac),heavy,len(top),heavy/total,len(top)/len(ac)])
    return table(result,COMPARE)

def remaining_activity(rows,top_n=10):
    comparison=compare_artists(rows,top_n)
    return table([[r.artist_key,r.artist_label,r.total_plays-r.top_account_plays,r.distinct_accounts-r.top_account_count,r.top_account_plays,r.top_account_count,r.top_10_share] for r in comparison.itertuples()],REMAIN)


def comparison_for_selection(comparison, remaining, selected_artists):
    """The same complete, unformatted comparison feeds the screen and CSV."""
    selected = pd.DataFrame([{'artist_key': key, 'selected_label': label}
                             for key, label in selected_artists.items()])
    result = selected.merge(comparison, on='artist_key', how='left')
    result['artist_label'] = result.artist_label.fillna(result.selected_label)
    for col in ['total_plays', 'distinct_accounts', 'top_account_plays', 'top_account_count']:
        result[col] = result[col].fillna(0).astype('int64')
    result['original_plays_per_account'] = result.total_plays.div(result.distinct_accounts.replace(0, float('nan')))
    result['observation'] = result.total_plays.map(lambda n: 'Observed activity' if n else 'No observed activity in selected dates.')
    result['top_ten_exclusion_applied'] = remaining is not None
    if remaining is not None:
        result = result.merge(remaining[['artist_key', 'remaining_plays', 'remaining_accounts']], on='artist_key', how='left')
        for col in ['remaining_plays', 'remaining_accounts']:
            result[col] = result[col].fillna(0).astype('int64')
    return result.drop(columns='selected_label')

def listener_detail(rows,artist_key,top_n=10):
    validate(rows,top_n)
    if not isinstance(artist_key,str) or not artist_key: raise ValueError('Detail artist key is required')
    artist_rows=rows[rows.artist_key==artist_key]
    accounts=ranked(artist_rows).head(top_n); result=[]
    for a in accounts.itertuples():
        group=artist_rows[artist_rows.user_id==a.user_id]
        tracks=group.groupby(['track_key','track_label'],as_index=False).play_count.sum().sort_values(['play_count','track_key'],ascending=[False,True],kind='stable')
        track=tracks.iloc[0]
        result.append([artist_key,group.artist_label.iloc[0],int(a.rank),int(a.user_id),int(a.play_count),len(tracks),track.track_key,track.track_label,int(track.play_count),int(track.play_count)/int(a.play_count)])
    return table(result,DETAIL)
