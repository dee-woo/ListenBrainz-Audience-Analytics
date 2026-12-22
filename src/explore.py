"""Decision-support measures over the original bounded slice; no I/O or UI."""
import json
import math
import re

import pandas as pd

from src.analysis import DETAIL, compare_artists, ranked, table, validate


def account_profiles(rows, artist_key, remaining=False):
    """All accounts, vectorized; original top ten are fixed before exclusion."""
    validate(rows, 10)
    selected = rows[rows.artist_key == artist_key]
    ranks = ranked(selected)
    if remaining:
        ranks = ranks[ranks['rank'] > 10].copy()
        ranks['rank'] -= 10
    if ranks.empty:
        return table([], DETAIL)
    tracks = selected.groupby(['user_id', 'track_key', 'track_label'], as_index=False).play_count.sum()
    breadth = tracks.groupby('user_id').size().rename('distinct_tracks')
    winners = tracks.sort_values(['play_count', 'track_key'], ascending=[False, True], kind='stable').drop_duplicates('user_id')
    winners = winners.rename(columns={'track_key': 'most_played_track_key', 'track_label': 'most_played_track_label', 'play_count': 'most_played_track_plays'})
    result = ranks.rename(columns={'play_count': 'plays'}).merge(breadth, on='user_id').merge(winners, on='user_id')
    result['artist_label'] = selected.artist_label.iloc[0]
    result['most_played_track_share'] = result.most_played_track_plays / result.plays
    return result[list(DETAIL)].astype(DETAIL).sort_values('rank').reset_index(drop=True)


def track_distribution(rows, artist_key, user_id):
    selected = rows[(rows.artist_key == artist_key) & (rows.user_id == user_id)]
    tracks = selected.groupby(['track_key', 'track_label'], as_index=False).play_count.sum()
    tracks = tracks.sort_values(['play_count', 'track_key'], ascending=[False, True], kind='stable')
    tracks['share'] = tracks.play_count / tracks.play_count.sum() if not tracks.empty else pd.Series(dtype='float64')
    return tracks.reset_index(drop=True)


def wilson_interval(successes, total, z=1.96):
    """95% Wilson score interval for a share; undefined for no accounts."""
    if not total:
        return float('nan'), float('nan')
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def single_song_summary(rows, artist_keys):
    validate(rows, 10)
    accounts = rows.groupby(['artist_key', 'user_id']).agg(plays=('play_count', 'sum'), tracks=('track_key', 'nunique')).reset_index()
    records = []
    for artist in artist_keys:
        selected = accounts[accounts.artist_key == artist]
        singles = selected[selected.tracks == 1]
        records.append({'artist_key': artist, 'all_accounts': len(selected), 'single_song_accounts': len(singles),
                        'one_play_accounts': int((singles.plays == 1).sum()), 'repeat_single_song_accounts': int((singles.plays >= 2).sum()),
                        'single_song_share': len(singles) / len(selected) if len(selected) else float('nan')})
        records[-1]['single_song_share_low'], records[-1]['single_song_share_high'] = wilson_interval(len(singles), len(selected))
    result = pd.DataFrame(records)
    result['repeat_single_song_share'] = result.repeat_single_song_accounts.div(result.all_accounts.replace(0, float('nan')))
    return result


def observation_summary(rows, artist_keys):
    """Descriptive coverage of this selection, never a completeness estimate."""
    records = []
    for artist in artist_keys:
        selected = rows[rows.artist_key == artist]
        daily = selected.groupby('playback_day_utc').play_count.sum().sort_index()
        total = int(daily.sum())
        account_days = selected.groupby(['playback_day_utc', 'user_id']).play_count.sum()
        heavy = account_days[account_days > 960]
        records.append({'artist_key': artist, 'plays': total,
                        'peak_day': daily.idxmax() if total else None,
                        'peak_day_plays': int(daily.max()) if total else 0,
                        'peak_day_share': float(daily.max() / total) if total else float('nan'),
                        'observed_days': len(daily), 'heavy_account_days': len(heavy),
                        'heavy_account_day_plays': int(heavy.sum())})
    return pd.DataFrame(records)


def repeated_single_song(rows, artist_key):
    profiles = account_profiles(rows, artist_key)
    cohort = profiles[(profiles.distinct_tracks == 1) & (profiles.plays >= 2)]
    return cohort[['artist_key', 'user_id', 'most_played_track_label', 'plays']].reset_index(drop=True)


def exclusion_sensitivity(rows, artist_key):
    selected = rows[rows.artist_key == artist_key]
    ranks = ranked(selected)
    total = int(ranks.play_count.sum())
    count = len(ranks)
    return pd.DataFrame([
        {'cutoff': n, 'removed_accounts': min(n, count), 'remaining_accounts': max(count-n, 0),
         'remaining_plays': total-int(ranks.head(n).play_count.sum()),
         'accounts_removed_share': min(n, count)/count if count else float('nan'),
         'majority_removed': bool(count and min(n, count)/count > .5)}
        for n in [1, 3, 5, 10]
    ])


def daily_activity(rows, artist_key, first, last):
    """Zero = no observed events, never a completeness claim."""
    selected = rows[rows.artist_key == artist_key]
    daily = selected.groupby('playback_day_utc').agg(plays=('play_count', 'sum'), accounts=('user_id', 'nunique'))
    days = pd.date_range(first, last, freq='D').date
    daily = daily.reindex(days, fill_value=0).rename_axis('playback_day_utc').reset_index()
    daily['coverage'] = 'Unknown completeness'
    return daily


def period_comparison(first_rows, second_rows, artist_keys, first_dates, second_dates):
    first = compare_artists(first_rows).set_index('artist_key')
    second = compare_artists(second_rows).set_index('artist_key')
    records = []
    equal_lengths = (first_dates[1]-first_dates[0]) == (second_dates[1]-second_dates[0])
    for artist in artist_keys:
        a = first.loc[artist] if artist in first.index else None
        b = second.loc[artist] if artist in second.index else None
        p1, p2 = int(a.total_plays) if a is not None else 0, int(b.total_plays) if b is not None else 0
        u1, u2 = int(a.distinct_accounts) if a is not None else 0, int(b.distinct_accounts) if b is not None else 0
        records.append({'artist_key': artist, 'period_1_days': (first_dates[1]-first_dates[0]).days+1,
                        'period_2_days': (second_dates[1]-second_dates[0]).days+1,
                        'period_1_plays': p1, 'period_2_plays': p2, 'plays_difference': p2-p1,
                        'plays_change': (p2-p1)/p1 if p1 and equal_lengths else float('nan'),
                        'period_1_accounts': u1, 'period_2_accounts': u2, 'accounts_difference': u2-u1,
                        'accounts_change': (u2-u1)/u1 if u1 and equal_lengths else float('nan')})
    return pd.DataFrame(records)


def credit_candidates(artists, artist_key, search=''):
    """Suggestions require human review. Token matching is not identity resolution."""
    base = re.sub(r'^the\s+', '', artist_key.strip(), flags=re.I)
    pattern = r'(?<!\w)' + re.escape(base) + r'(?!\w)'
    if search.strip():
        matches = artists.artist_key.str.contains(search.strip(), case=False, regex=False)
    else:
        matches = artists.artist_key.str.contains(pattern, case=False, regex=True)
    return artists[matches].sort_values(['total_plays', 'artist_key'], ascending=[False, True])


def combine_credits(rows, artist_key, credits):
    """Union accounts; retain reported plays; exact track labels share a track key."""
    included = list(dict.fromkeys([artist_key, *credits]))
    selected = rows[rows.artist_key.isin(included)].copy()
    selected['artist_key'] = artist_key
    selected['artist_label'] = artist_key
    selected['track_key'] = selected.track_label.map(lambda t: json.dumps([artist_key, t], ensure_ascii=False))
    return selected


def credit_review(rows, artist_key, credits):
    """Describe added credits in order, relative to the earlier credits."""
    original_accounts = set(rows.loc[rows.artist_key == artist_key, 'user_id'])
    seen_accounts = set(original_accounts)
    result = []
    for credit in dict.fromkeys(credits):
        if credit == artist_key:
            continue
        selected = rows[rows.artist_key == credit]
        plays = int(selected.play_count.sum())
        account_plays = selected.groupby('user_id').play_count.sum()
        top = int(account_plays.max()) if not account_plays.empty else 0
        result.append({
            'credit': credit, 'plays': plays,
            'accounts': int(selected.user_id.nunique()),
            'new_accounts': len(set(selected.user_id) - seen_accounts),
            'top_account_plays': top,
            'top_account_share': top / plays if plays else float('nan'),
            'first_playback_day': selected.playback_day_utc.min() if plays else None,
            'last_playback_day': selected.playback_day_utc.max() if plays else None,
        })
        seen_accounts.update(selected.user_id)
    return pd.DataFrame(result, columns=['credit', 'plays', 'accounts', 'new_accounts', 'top_account_plays', 'top_account_share', 'first_playback_day', 'last_playback_day'])
