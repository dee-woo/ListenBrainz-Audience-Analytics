"""Focused exploration panels and reproducible downloads."""
import math

import pandas as pd
import streamlit as st
from src.display import readable_dataframe

from src.explore import (account_profiles, daily_activity, exclusion_sensitivity,
                         period_comparison, repeated_single_song,
                         single_song_summary, track_distribution)


def percent(value):
    return 'Undefined' if pd.isna(value) else f'{value:.1%}'


def export_table(frame, context, name, scope='Original exact credit'):
    """Every CSV carries the selection and provenance, without truncation."""
    result = frame.copy()
    result['first_day_utc'] = str(context.first_day)
    result['last_day_utc'] = str(context.last_day)
    result['prepared_version'] = context.manifest['version']
    result['source_dump'] = context.manifest['source_dump']
    result['scope'] = scope
    result['selected_artists'] = ' | '.join(context.selected_artists)
    # Public names/track titles are untrusted text in spreadsheet programs.
    for col in result.select_dtypes(include=['object', 'string']).columns:
        result[col] = result[col].map(lambda x: "'" + x if isinstance(x, str) and x.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else x)
    st.download_button('Download '+name.replace('_', ' ')+' CSV', result.to_csv(index=False).encode('utf-8'),
                       file_name=name+'.csv', mime='text/csv', key='download_'+name)


def focus_artist(context, key):
    if st.session_state.get(key) not in context.selected_artists:
        st.session_state[key] = next(iter(context.selected_artists))
    return st.selectbox('Explore artist', list(context.selected_artists), key=key,
                        format_func=lambda x: context.selected_artists[x])


def no_activity_message(context, artist):
    st.info(f'No activity was observed for {context.selected_artists[artist]} '
            f'in the selected data for {context.first_day} through {context.last_day} '
            '(inclusive, UTC).')


def remaining_panel(rows, context):
    st.subheader('Listeners beyond the original top 10')
    st.write('Inspect the retained audience. The original ten are removed once; they are not replaced or excluded again.')
    st.caption('One observed play gives an account a 100% track share automatically. A high share in a small extract does not establish a listening preference.')
    artist = focus_artist(context, 'remaining_artist')
    detail = account_profiles(rows, artist, remaining=True)
    a, b = st.columns(2)
    a.metric('Remaining plays', f'{int(detail.plays.sum()):,}')
    b.metric('Remaining accounts', f'{len(detail):,}')
    if detail.empty:
        if not (rows.artist_key == artist).any():
            no_activity_message(context,artist)
            st.caption('Change the artist or playback dates to inspect other observed activity.')
        else:
            st.info('No accounts remain because the original ten cover every observed account. Open Overview for the original audience or Exclusion sensitivity for a smaller cutoff.')
    else:
        pages = max(1, math.ceil(len(detail)/50))
        if st.session_state.get('remaining_page', 1) > pages:
            st.session_state.remaining_page = 1
        page = st.number_input('Page (50 accounts per page)', 1, pages, key='remaining_page')
        shown = detail.iloc[(page-1)*50:page*50].copy()
        shown['most_played_track_share'] = shown.most_played_track_share.map(percent)
        readable_dataframe(shown.rename(columns={'rank': 'Rank after exclusion', 'user_id': 'Account ID', 'plays': 'Plays', 'distinct_tracks': 'Distinct tracks', 'most_played_track_label': 'Most-played track', 'most_played_track_plays': 'Most-played track plays', 'most_played_track_share': 'Track share'}).drop(columns=['artist_key', 'artist_label', 'most_played_track_key']), hide_index=True, width='stretch')
        st.caption(f'Page {page} of {pages}. Download includes all {len(detail):,} retained accounts.')
    export_table(detail, context, 'remaining_listeners', 'Original top 10 removed once, per artist')


def patterns_panel(rows, context):
    st.subheader('Single-song listening across the audience')
    st.write('Original activity across all observed accounts, including when exclusion is on. A single observed track does not establish a listener’s preferences.')
    summary = single_song_summary(rows, context.selected_artists)
    for artist in summary.loc[summary.all_accounts == 0, 'artist_key']:
        no_activity_message(context, artist)
    summary = summary[summary.all_accounts > 0].copy()
    if not summary.empty:
        display = summary.copy()
        display['single_song_share'] = display.single_song_share.map(percent)
        display['repeat_single_song_share'] = display.repeat_single_song_share.map(percent)
        display['single_song_share_range'] = [('Undefined' if pd.isna(low) else f'{low:.1%} to {high:.1%}')
                                              for low, high in zip(summary.single_song_share_low, summary.single_song_share_high)]
        display = display.drop(columns=['single_song_share_low', 'single_song_share_high'])
        readable_dataframe(display.rename(columns={'artist_key': 'Artist', 'all_accounts': 'All accounts', 'single_song_accounts': 'Single-song accounts', 'one_play_accounts': 'One-play accounts', 'repeat_single_song_accounts': 'Repeat single-song accounts', 'repeat_single_song_share': 'Repeat single-song share of all accounts', 'single_song_share': 'Single-song share', 'single_song_share_range': 'Single-song share range (95%)'}), hide_index=True, width='stretch')
        st.caption('Single-song share range (95%): an illustrative Wilson calculation assuming independent accounts, shown to expose small counts. '
                   'One account with one observed track gives 100% and about 21%–100%; one account with multiple tracks gives 0% and about 0%–79%. '
                   'This is not uncertainty about the music market: these are not a random audience sample, and the range does not measure missing submission coverage.')
        export_table(summary, context, 'audience_patterns')
    artist = focus_artist(context, 'cohort_artist')
    if artist not in summary.artist_key.values:
        return
    cohort = repeated_single_song(rows, artist)
    st.markdown('**Repeated single-song accounts**')
    st.caption('Exactly one observed track and at least two plays. Complete cohort; ordered by plays descending, then numeric account ID. These IDs do not imply contactability.')
    readable_dataframe(cohort.rename(columns={'artist_key': 'Artist', 'user_id': 'Account ID', 'most_played_track_label': 'Track', 'plays': 'Plays'}), hide_index=True, width='stretch')
    export_table(cohort, context, 'repeat_single_song_accounts')


def daily_panel(rows, context):
    st.subheader('Observed activity by playback day')
    artist = focus_artist(context, 'daily_artist')
    st.warning('Coverage completeness and comparability are unknown for every playback day. A zero means no events observed in this dump, not no listening. A spike may reflect which histories were submitted.')
    daily = daily_activity(rows, artist, context.first_day, context.last_day)
    if not daily.plays.sum():
        no_activity_message(context,artist)
        st.caption('Change the artist or playback dates to inspect other observed activity.')
    a, b = st.columns(2)
    a.metric('Observed plays', f'{int(daily.plays.sum()):,}')
    b.metric('Days with observed activity', f'{int((daily.plays > 0).sum()):,} / {len(daily):,}')
    st.line_chart(daily.set_index('playback_day_utc')[['plays']], x_label='Playback day (UTC)', y_label='Observed plays')
    st.caption('Daily accounts count each account once per day; adding daily account counts does not give distinct accounts for the whole period.')
    readable_dataframe(daily.rename(columns={'playback_day_utc': 'Playback day (UTC)', 'plays': 'Observed plays', 'accounts': 'Observed accounts', 'coverage': 'Coverage'}), hide_index=True, width='stretch')
    daily['artist_key'] = artist
    export_table(daily, context, 'daily_activity')


def sensitivity_panel(rows, context):
    st.subheader('How much does the exclusion cutoff matter?')
    artist = focus_artist(context, 'sensitivity_artist')
    if not (rows.artist_key == artist).any():
        no_activity_message(context, artist)
        return
    sensitivity = exclusion_sensitivity(rows, artist)
    if sensitivity.majority_removed.any():
        st.warning('At least one cutoff removes a majority of observed accounts. Interpret the remaining audience alongside the original counts.')
    display = sensitivity.copy()
    display['accounts_removed_share'] = display.accounts_removed_share.map(percent)
    readable_dataframe(display.rename(columns={'cutoff': 'Top accounts removed', 'removed_accounts': 'Actual accounts removed', 'remaining_accounts': 'Remaining accounts', 'remaining_plays': 'Remaining plays', 'accounts_removed_share': 'Share of accounts removed', 'majority_removed': 'Majority removed'}), hide_index=True, width='stretch')
    st.caption('Each cutoff starts with the same original ranking. This sensitivity view never changes the original top-10 concentration.')
    sensitivity['artist_key'] = artist
    export_table(sensitivity, context, 'exclusion_sensitivity')


def periods_panel(first_rows, second_rows, context, second_dates):
    st.subheader('Two playback periods, side by side')
    st.write(f'Period 1: {context.first_day} through {context.last_day}. Period 2: {second_dates[0]} through {second_dates[1]}. Both endpoints inclusive, UTC.')
    st.warning('Differences describe observed events in this one submission dump. Coverage may differ between periods; these are not estimates of audience growth or campaign impact. Percentage change is undefined when the first value is zero or the periods have different lengths.')
    from dataclasses import replace
    from src.views import render_observation_context
    render_observation_context(second_rows,replace(context,first_day=second_dates[0],last_day=second_dates[1]),'Period 2')
    if second_dates[0] <= context.last_day and second_dates[1] >= context.first_day:
        st.info('The periods overlap: some listening activity contributes to both columns.')
    comparison = period_comparison(first_rows, second_rows, context.selected_artists,
                                   (context.first_day, context.last_day), second_dates)
    if ((comparison.period_1_accounts <= 10) | (comparison.period_2_accounts <= 10)).any():
        st.warning('At least one period has ten or fewer observed accounts. A percentage difference may be driven by very few accounts or a missing observation day; inspect both counts before interpreting it.')
    shown = comparison.copy()
    for col in ['plays_change', 'accounts_change']:
        shown[col] = shown[col].map(percent)
    readable_dataframe(shown.rename(columns={'artist_key': 'Artist', 'period_1_days': 'Days: period 1', 'period_2_days': 'Days: period 2', 'period_1_plays': 'Plays: period 1', 'period_2_plays': 'Plays: period 2', 'plays_difference': 'Plays: difference', 'plays_change': 'Plays: % change', 'period_1_accounts': 'Accounts: period 1', 'period_2_accounts': 'Accounts: period 2', 'accounts_difference': 'Accounts: difference', 'accounts_change': 'Accounts: % change'}), hide_index=True, width='stretch')
    comparison['period_2_first_day_utc'] = str(second_dates[0])
    comparison['period_2_last_day_utc'] = str(second_dates[1])
    export_table(comparison, context, 'period_comparison', 'Original exact credit; period 1 and period 2 as labelled')


def track_panel(rows, artist, context):
    if st.checkbox('Inspect one original top account’s tracks', key='show_tracks'):
        original = account_profiles(rows, artist).head(10)
        if original.empty:
            st.info('No observed tracks for this artist and period.')
            return
        if st.session_state.get('track_account') not in original.user_id.tolist():
            st.session_state.track_account = int(original.user_id.iloc[0])
        user = st.selectbox('Original top account ID', original.user_id.tolist(), key='track_account')
        tracks = track_distribution(rows, artist, user)
        st.caption(f'Account {user}: {len(tracks):,} tracks, {int(tracks.play_count.sum()):,} plays. Shares use this account’s original plays for this artist.')
        shown = tracks.copy()
        shown['share'] = shown.share.map(percent)
        readable_dataframe(shown[['track_label', 'play_count', 'share']].rename(columns={'track_label': 'Track', 'play_count': 'Plays', 'share': 'Share of account plays'}), hide_index=True, width='stretch')
        tracks['artist_key'] = artist
        tracks['user_id'] = user
        export_table(tracks, context, 'account_tracks')
