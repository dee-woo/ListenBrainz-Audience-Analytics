"""Formatting and rendering only; metrics arrive from analysis."""
import pandas as pd
import streamlit as st
from src.display import readable_dataframe
from src.contracts import DisplayContext
from src.analysis import comparison_for_selection
from src.explore import observation_summary


def render_coverage(context):
    m=context.manifest
    st.caption(f"Playback dates (UTC): {context.first_day} through {context.last_day}, inclusive · Data version: {m['version']}")
    st.caption('Playback-date completeness is unknown. No observed activity does not mean no listening.')
    with st.expander('Data source and coverage'):
        st.write(f"Source: {m['source_dump']}")
        st.write(f"Submission window: {m['submission_window']}")
        st.write(f"Observed playback bounds: {m['first_day_utc']} through {m['last_day_utc']}")
        st.write(m['coverage'])
        st.write('This version retains all accepted events in the selected incremental dump as weighted counts. It does not contain a full historical ListenBrainz snapshot.')


def render_observation_context(rows, context, label='Selected dates'):
    st.warning('One incremental submission extract, not a complete listening period. '
               'A long playback-date range can contain almost all its plays on one day. '
               'The selected results below show that day explicitly; missing days do not mean no listening.')
    for record in observation_summary(rows, context.selected_artists).itertuples():
        if not record.plays:
            continue
        artist = context.selected_artists[record.artist_key]
        st.caption(f'{label} — {artist}: {record.peak_day_plays:,} of {record.plays:,} plays '
                   f'({record.peak_day_share:.1%}) are dated {record.peak_day}. '
                   f'Activity is observed on {record.observed_days:,} playback days; completeness is unknown.')
        if record.heavy_account_days:
            st.caption(f'{artist}: {record.heavy_account_days:,} account-days with more than 960 reported plays '
                       f'contribute {record.heavy_account_day_plays:,} plays. These submissions remain counted; '
                       'this does not establish continuous listening, intent or bots.')


def render_comparison(comparison_table,remaining_table_or_none,context):
    st.subheader('Audience comparison')
    st.write('Selected artists: '+', '.join(context.selected_artists.values()))
    st.caption('Top-account exclusion: '+('on' if context.excluded else 'off')+'. Accounts are ranked separately for each artist using original activity.')
    render_coverage(context)
    result=comparison_for_selection(comparison_table,remaining_table_or_none,context.selected_artists)
    display=result.copy()
    inactive=display.total_plays.eq(0)
    display['Observation']=display.observation
    columns=['artist_label','total_plays','distinct_accounts','original_plays_per_account','top_account_plays','top_account_count','top_10_share','equal_listening_top_10_share']
    if remaining_table_or_none is not None:
        columns+=['remaining_plays','remaining_accounts']
        if ((display.total_plays>0)&(display.remaining_plays==0)).any():
            st.info('For artists with zero remaining activity, original top accounts accounted for all observed activity.')
    columns+=['Observation']
    display['top_10_share']=display.top_10_share.map(lambda x:'N/A' if pd.isna(x) else f'{x:.1%}')
    display['equal_listening_top_10_share']=display.equal_listening_top_10_share.map(lambda x:'N/A' if pd.isna(x) else f'{x:.1%}')
    display['original_plays_per_account']=display.original_plays_per_account.map(lambda x:'N/A' if pd.isna(x) else f'{x:,.2f}')
    readable_dataframe(display[columns].rename(columns={'artist_label':'Artist','total_plays':'Total plays','distinct_accounts':'Distinct accounts','original_plays_per_account':'Original plays per observed account','top_account_plays':'Top-account plays','top_account_count':'Top-account count','top_10_share':'Original top-10 share','equal_listening_top_10_share':'Equal-listening top-10 share','remaining_plays':'Remaining plays','remaining_accounts':'Remaining accounts'}),hide_index=True,width='stretch')
    st.caption('Equal-listening top-10 share: the top-10 share this artist would show if every account played the same amount (10 divided by the accounts, at most 100%). '
               'It is the lowest the top-10 share can be for this audience size. The closer the two shares are, the more the top-10 share is set by the small audience, not by heavy listeners; with 10 or fewer accounts both are always 100%.')
    with st.expander('How concentration is calculated'):
        st.write('Rank accounts by plays, with numeric account ID breaking ties. Take up to 10 accounts. Their plays divided by all original plays is the original top-10 share. Exclusion never changes that denominator or the original ranking.')
        for row in display.itertuples():
            if row.total_plays:
                st.write(f'{row.artist_label}: {row.top_account_plays:,} / {row.total_plays:,} plays = {row.top_10_share}, from {row.top_account_count:,} of {row.distinct_accounts:,} accounts.')
    for name in display.loc[inactive,'artist_label']:
        st.markdown(f'**{name}: No observed activity in selected dates.**')
    return result


def render_listener_detail(detail_table,context):
    st.subheader('Original Top 10 listeners')
    render_coverage(context)
    if detail_table.empty:
        st.info('No observed activity in selected dates.'); return
    st.write(str(detail_table.artist_label.iloc[0]))
    if len(detail_table)<10: st.info(f'All {len(detail_table)} available accounts are shown (fewer than 10).')
    display=detail_table.copy()
    display['Account ID']=display.user_id.astype(str)
    display['most_played_track_share']=display.most_played_track_share.map(lambda x:f'{x:.1%}')
    readable_dataframe(display[['rank','Account ID','plays','distinct_tracks','most_played_track_label','most_played_track_share']].rename(columns={'rank':'Rank','plays':'Plays','distinct_tracks':'Distinct tracks','most_played_track_label':'Most-played track','most_played_track_share':'Track share'}),hide_index=True,width='stretch')
    st.caption('Original accounts remain in this table when exclusion is enabled. Track share is the most-played track’s share of that account’s plays for this artist.')
