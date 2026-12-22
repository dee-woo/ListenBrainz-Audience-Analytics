from datetime import date

import pandas as pd
import pytest

from src.analysis import compare_artists, listener_detail
from src.contracts import typed_rows
from src.explore import (account_profiles, combine_credits, credit_candidates,
                         daily_activity, exclusion_sensitivity, period_comparison,
                         repeated_single_song, single_song_summary, track_distribution)

DAY = date(2026, 9, 3)


def audience():
    # 12 accounts; first has 12 plays, last has 1. Original top ten total 75.
    return typed_rows([(DAY, 'A', 'A', u, 'a', 'song', 13-u) for u in range(1, 13)])


def test_remaining_accounts_fixed_original_cutoff_and_reconciliation():
    rows = audience()
    original = listener_detail(rows, 'A')
    remaining = account_profiles(rows, 'A', remaining=True)
    assert remaining.user_id.tolist() == [11, 12]
    assert remaining['rank'].tolist() == [1, 2]
    assert remaining.plays.sum() == 3
    assert not set(original.user_id) & set(remaining.user_id)
    assert remaining.plays.sum() + original.plays.sum() == rows.play_count.sum() == 78
    assert len(remaining) + len(original) == 12
    assert compare_artists(rows).iloc[0].top_account_plays == 75
    pd.testing.assert_frame_equal(remaining, account_profiles(rows.sample(frac=1, random_state=5), 'A', remaining=True))


def test_account_profiles_and_track_distribution(weighted):
    detail = account_profiles(weighted, 'A')
    pd.testing.assert_frame_equal(detail, listener_detail(weighted, 'A'))
    tracks = track_distribution(weighted, 'A', 1)
    assert tracks.track_key.tolist() == ['a', 'b']
    assert tracks.play_count.tolist() == [3, 3]
    assert tracks.share.sum() == 1
    assert tracks.play_count.sum() == detail.iloc[0].plays == 6


def test_sensitivity_starts_from_same_ranking():
    sensitivity = exclusion_sensitivity(audience(), 'A')
    assert sensitivity.remaining_accounts.tolist() == [11, 9, 7, 2]
    assert sensitivity.remaining_plays.tolist() == [66, 45, 28, 3]
    assert sensitivity.majority_removed.tolist() == [False, False, False, True]
    assert sensitivity.iloc[-1].accounts_removed_share == 10/12


def test_singles_partition_and_complete_cohort():
    rows = audience()
    extra = typed_rows([(DAY, 'A', 'A', 1, 'b', 'second song', 1)])
    rows = pd.concat([rows, extra])
    summary = single_song_summary(rows, ['A']).iloc[0]
    assert summary.all_accounts == 12
    assert summary.single_song_accounts == 11
    assert summary.one_play_accounts == 1
    assert summary.repeat_single_song_accounts == 10
    assert summary.single_song_share == 11/12
    cohort = repeated_single_song(rows, 'A')
    assert cohort.user_id.tolist() == list(range(2, 12))
    assert cohort.plays.tolist() == list(range(11, 1, -1))


def test_daily_reconciles_without_claiming_complete_coverage():
    daily = daily_activity(audience(), 'A', DAY, date(2026, 9, 4))
    assert daily.plays.tolist() == [78, 0]
    assert daily.accounts.tolist() == [12, 0]
    assert daily.coverage.tolist() == ['Unknown completeness'] * 2


def test_periods_zero_baseline_and_days():
    rows = audience()
    result = period_comparison(rows.iloc[:0], rows, ['A'], (DAY, DAY), (DAY, date(2026, 9, 4))).iloc[0]
    assert result.period_1_days == 1 and result.period_2_days == 2
    assert result.plays_difference == 78 and result.accounts_difference == 12
    assert pd.isna(result.plays_change) and pd.isna(result.accounts_change)


def test_credit_group_union_counts_and_track_identity():
    rows = typed_rows([(DAY, 'A', 'A', 1, 'a', 'song', 2),
                       (DAY, 'A & B', 'A & B', 1, 'ab', 'song', 3),
                       (DAY, 'A & B', 'A & B', 2, 'ab', 'song', 1)])
    original = rows.copy(deep=True)
    combined = combine_credits(rows, 'A', ['A & B', 'A & B'])
    comparison = compare_artists(combined).iloc[0]
    assert comparison.total_plays == 6 and comparison.distinct_accounts == 2
    assert account_profiles(combined, 'A').distinct_tracks.tolist() == [1, 1]
    assert repeated_single_song(combined, 'A').iloc[0].plays == 5
    pd.testing.assert_frame_equal(rows, original)
    assert compare_artists(rows[rows.artist_key == 'A']).iloc[0].total_plays == 2


def test_credit_suggestions_are_literal_and_token_bounded():
    artists = pd.DataFrame({'artist_key': ['Spoon', 'Spoonful', 'The Spoon', 'A & Spoon', '[band]'], 'total_plays': [5, 4, 3, 2, 1]})
    assert credit_candidates(artists, 'Spoon').artist_key.tolist() == ['Spoon', 'The Spoon', 'A & Spoon']
    assert credit_candidates(artists, 'Spoon', '[band]').artist_key.tolist() == ['[band]']


def test_empty_small_and_unknown_artist_states():
    empty = audience().iloc[:0]
    assert account_profiles(empty, 'A', remaining=True).empty
    assert repeated_single_song(empty, 'A').empty
    assert track_distribution(empty, 'A', 1).empty
    summary = single_song_summary(empty, ['A']).iloc[0]
    assert summary.all_accounts == 0 and pd.isna(summary.single_song_share)
    sensitivity = exclusion_sensitivity(empty, 'A')
    assert sensitivity.remaining_plays.tolist() == [0]*4
    assert sensitivity.accounts_removed_share.isna().all()
    assert not sensitivity.majority_removed.any()
    assert account_profiles(audience().head(3), 'A', remaining=True).empty


def test_credit_review_reports_unique_accounts_concentration_and_dates():
    from src.explore import credit_review
    rows = pd.DataFrame([
        {'artist_key': 'A', 'user_id': 1, 'play_count': 2, 'playback_day_utc': date(2020, 1, 1)},
        {'artist_key': 'B', 'user_id': 1, 'play_count': 3, 'playback_day_utc': date(2020, 1, 2)},
        {'artist_key': 'B', 'user_id': 2, 'play_count': 7, 'playback_day_utc': date(2020, 1, 3)},
        {'artist_key': 'C', 'user_id': 2, 'play_count': 4, 'playback_day_utc': date(2020, 1, 4)},
        {'artist_key': 'C', 'user_id': 3, 'play_count': 1, 'playback_day_utc': date(2020, 1, 5)},
    ])
    review = credit_review(rows, 'A', ['B', 'C', 'D']).set_index('credit')
    assert review.loc['B', 'plays'] == 10
    assert review.loc['B', 'new_accounts'] == 1
    assert review.loc['C', 'new_accounts'] == 1
    assert review.loc['B', 'top_account_plays'] == 7
    assert review.loc['B', 'top_account_share'] == .7
    assert review.loc['B', 'first_playback_day'] == date(2020, 1, 2)
    assert review.loc['B', 'last_playback_day'] == date(2020, 1, 3)
    assert review.loc['D', 'plays'] == 0
    assert pd.isna(review.loc['D', 'top_account_share'])


def test_credit_review_counts_new_accounts_once_in_selected_order():
    from src.explore import credit_review
    rows = pd.DataFrame([
        {'artist_key': 'A', 'user_id': 1, 'play_count': 1, 'playback_day_utc': date(2020, 1, 1)},
        {'artist_key': 'B', 'user_id': 2, 'play_count': 1, 'playback_day_utc': date(2020, 1, 1)},
        {'artist_key': 'C', 'user_id': 2, 'play_count': 1, 'playback_day_utc': date(2020, 1, 1)},
        {'artist_key': 'C', 'user_id': 3, 'play_count': 1, 'playback_day_utc': date(2020, 1, 1)},
    ])
    review = credit_review(rows, 'A', ['B', 'C']).set_index('credit')
    assert review.loc['B', 'new_accounts'] == 1
    assert review.loc['C', 'new_accounts'] == 1
    reverse = credit_review(rows, 'A', ['C', 'B']).set_index('credit')
    assert reverse.loc['C', 'new_accounts'] == 2
    assert reverse.loc['B', 'new_accounts'] == 0
