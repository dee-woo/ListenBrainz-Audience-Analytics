from datetime import timedelta
import pandas as pd
import pytest
from src.analysis import compare_artists,remaining_activity,listener_detail

def test_weighted(weighted):
    original=weighted.copy(deep=True)
    c=compare_artists(weighted,2).set_index('artist_key')
    assert tuple(c.loc['A',['total_plays','distinct_accounts','top_account_plays']])==(14,3,10)
    assert c.loc['A','top_10_share']==10/14 and c.loc['B','top_10_share']==1
    r=remaining_activity(weighted,1).set_index('artist_key')
    assert tuple(r.loc['A',['remaining_plays','remaining_accounts']])==(8,2)
    assert tuple(r.loc['B',['remaining_plays','remaining_accounts']])==(1,1)
    d=listener_detail(weighted,'A',2)
    assert d.user_id.tolist()==[1,2] and d.plays.tolist()==[6,4]
    assert d.distinct_tracks.tolist()==[2,1] and d.most_played_track_label.tolist()==['a','a']
    assert d.most_played_track_share.tolist()==[.5,1]
    pd.testing.assert_frame_equal(original,weighted)
    pd.testing.assert_frame_equal(d,listener_detail(weighted.sample(frac=1,random_state=1),'A',2))
    for n in [1,2,10]:
        c=compare_artists(weighted,n); r=remaining_activity(weighted,n)
        assert (c.total_plays==r.excluded_plays+r.remaining_plays).all()
        assert (c.distinct_accounts==r.excluded_accounts+r.remaining_accounts).all()

def test_empty_and_cross_day(weighted):
    for fn in [compare_artists,remaining_activity]: assert fn(weighted.iloc[:0]).empty
    assert listener_detail(weighted.iloc[:0],'A').empty
    next_day=weighted.copy(); next_day.playback_day_utc=next_day.playback_day_utc+timedelta(days=1)
    assert compare_artists(pd.concat([weighted,next_day])).total_plays.tolist()==[28,12]
    assert remaining_activity(weighted).remaining_plays.tolist()==[0,0]

@pytest.mark.parametrize('n',[True,False,0,-1,1.5,'2'])
def test_invalid_option(weighted,n):
    with pytest.raises(ValueError): compare_artists(weighted,n)

def test_invalid_rows(weighted):
    for column,value in [('user_id',0),('play_count',-1),('artist_label',None),('track_key','')]:
        bad=weighted.copy(); bad.loc[0,column]=value
        with pytest.raises(ValueError): compare_artists(bad)
    with pytest.raises(ValueError): compare_artists(weighted.drop(columns=['play_count']))
    bad=weighted.copy(); bad.loc[0,'artist_label']='other'
    with pytest.raises(ValueError): compare_artists(bad)
    bad=weighted.copy(); bad.loc[0,'play_count']=2**63-1
    with pytest.raises(OverflowError): compare_artists(bad)


def test_bool_counts_and_ids(weighted):
    for column in ['user_id','play_count']:
        bad=weighted.copy(); bad[column]=bad[column].astype('object'); bad.loc[0,column]=True
        with pytest.raises(ValueError): compare_artists(bad)
