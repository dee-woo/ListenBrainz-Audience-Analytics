"""Streamlit controls, per-session state, and bounded cache ownership."""
from datetime import date,timedelta
from pathlib import Path
from dataclasses import replace
import tomllib
import streamlit as st
from src.display import readable_dataframe
from src.contracts import DisplayContext,LoadRequest
from src.load_data import resolve_source,load_startup,load_rows
from src.analysis import compare_artists,remaining_activity,listener_detail
from src.views import render_comparison,render_listener_detail,render_coverage,render_observation_context
from src.explore import combine_credits, credit_candidates
from src.explore_views import (daily_panel, export_table, patterns_panel, periods_panel,
                               remaining_panel, sensitivity_panel, track_panel)

WORKSPACES = ['Overview', 'Remaining listeners', 'Credit groups', 'Compare periods',
              'Exclusion sensitivity', 'Daily activity', 'Audience patterns']


def choose_example(keys, dates, workspace='Overview'):
    st.session_state.artist_keys = keys
    st.session_state.dates = dates
    st.session_state.artist_search = ''
    st.session_state.detail_open = False
    st.session_state.workspace = workspace


def remember_credits(artist, widget_key):
    groups = dict(st.session_state.get('reviewed_credit_groups', {}))
    groups[artist] = list(st.session_state.get(widget_key, []))
    st.session_state.reviewed_credit_groups = groups


def valid_dates(dates, first, last):
    return len(dates) == 2 and first <= dates[0] <= dates[1] <= last


def settings():
    with open(Path(__file__).parent/'settings.toml','rb') as f: config=tomllib.load(f)
    d,c=config['dashboard'],config['cache']
    if type(d['top_n']) is not int or d['top_n']!=10: raise ValueError('settings dashboard.top_n must equal 10')
    if type(d['default_window_days']) is not int or d['default_window_days']<=0: raise ValueError('default_window_days must be positive')
    if not isinstance(d['default_artist_keys'],list) or not all(isinstance(x,str) for x in d['default_artist_keys']): raise ValueError('default_artist_keys must be a string list')
    if type(d['exclude_top_accounts']) is not bool: raise ValueError('exclude_top_accounts must be boolean')
    if not isinstance(d['title'],str) or not d['title'].strip(): raise ValueError('Title must be nonempty')
    if any(type(c[k]) is not int or c[k]<=0 for k in ['max_entries','ttl_seconds']): raise ValueError('Cache bounds must be positive integers')
    if not isinstance(config['data']['prepared_dir'],str): raise ValueError('Missing prepared directory')
    return config


def main():
    st.set_page_config(page_title='Artist audience comparison',layout='wide')
    try: config=settings()
    except Exception as e:
        st.error(f'Cannot read compatible settings: {e}'); return
    d=config['dashboard']; st.title(d['title'])
    st.caption('LISTENBRAINZ / CATALOG PLANNING')
    st.write('Choose what to investigate before your next campaign: audience reach, heavy-listener concentration, or catalog exploration.')
    st.info('These are observed ListenBrainz accounts, not the whole music market. Use this evidence alongside your label’s audience reports. It cannot establish bot activity, campaign impact, or who to contact.')
    try:
        source=resolve_source(Path(__file__).parent/config['data']['prepared_dir'])
        identity=(source.coverage_path.stat().st_mtime_ns,source.coverage_path.stat().st_size,source.artist_index_path.stat().st_mtime_ns)
        cache=config['cache']
        @st.cache_data(max_entries=cache['max_entries'],ttl=cache['ttl_seconds'],show_spinner=False)
        def startup_cached(source,identity): return load_startup(source)
        @st.cache_data(max_entries=cache['max_entries'],ttl=cache['ttl_seconds'],show_spinner=False)
        def rows_cached(source,keys,first,last): return load_rows(source,LoadRequest(keys,first,last))
        metadata=startup_cached(source,identity)
    except Exception as e:
        st.error(f'Prepared data unavailable: {e}'); st.info('Prepare an explicit dump with src/prepare_data.py; see README.'); return
    artists=dict(zip(metadata.artists.artist_key,metadata.artists.artist_label))
    first=date.fromisoformat(metadata.manifest['first_day_utc']); last=date.fromisoformat(metadata.manifest['last_day_utc'])
    default_dates=(max(first,last-timedelta(days=d['default_window_days']-1)),last)
    state=st.session_state
    if 'data_version' not in state:
        valid=[k for k in d['default_artist_keys'] if k in artists]
        if len(valid)!=len(d['default_artist_keys']): st.warning('Unavailable default artists were discarded.')
        state.update(data_version=source.version,artist_keys=valid,dates=default_dates,exclusion=d['exclude_top_accounts'],detail_artist=None,detail_open=False)
    elif state.data_version!=source.version:
        state.artist_keys=[k for k in state.artist_keys if k in artists]
        dates=state.dates
        state.dates=tuple(max(first,min(last,x)) for x in dates) if len(dates)==2 else default_dates
        state.detail_open=False; state.detail_artist=None; state.data_version=source.version
        st.warning('Prepared version changed. Results were invalidated and selections reconciled with new coverage.')
    with st.sidebar:
        st.header('Compare activity')
        search=st.text_input('Search artists',key='artist_search',placeholder='Type an artist name')
        matches=metadata.artists
        query=search.strip()
        if query:
            matches=matches[matches.artist_label.str.contains(query,case=False,regex=False)|matches.artist_key.str.contains(query,case=False,regex=False)]
        match_count=len(matches)
        matches=matches.sort_values(['total_plays','artist_key'],ascending=[False,True]).head(50)
        # Only bounded matches and existing selections go to the browser widget.
        options=list(dict.fromkeys([*state.artist_keys,*matches.artist_key.tolist()]))
        collisions=metadata.artists.artist_label.value_counts()
        st.caption('Select up to 10 artists. “Select all” keeps at most 10 shown options, not every search match.')
        keys=st.multiselect('Artists',options=options,format_func=lambda k:artists[k]+(f' [{k}]' if collisions[artists[k]]>1 else ''),key='artist_keys',max_selections=10)
        if len(keys)==10 and len(options)>10:
            st.warning(f'Only 10 of the {len(options):,} shown options are selected. Other matches are not included. Remove an artist to choose another.')
        if match_count>50:
            st.caption('Showing the 50 most-played matches. Refine your search to find more artists. Selected artists stay available.')
        elif not match_count:
            st.caption('No matching artists. Try another search. Selected artists stay available.')
        dates=st.date_input('Playback dates (UTC)',min_value=first,max_value=last,key='dates')
        exclude=st.toggle("Exclude each artist's top 10 accounts",key='exclusion')
        st.caption('Rank accounts separately for each artist before exclusion. Original concentration and listener detail stay visible.')
        workspace=st.radio('Workspace', WORKSPACES, key='workspace')
        st.caption('Other workspaces use original exact-credit activity unless labelled otherwise. Exclusion adds remaining counts in Overview.')
    context=DisplayContext(dates[0] if dates else default_dates[0],dates[-1] if dates else default_dates[1],metadata.manifest,{k:artists[k] for k in keys},exclude)
    if state.detail_artist not in keys: state.detail_open=False; state.detail_artist=None
    if not keys:
        st.info('Choose at least one artist to compare')
        st.markdown('### Start with a decision')
        st.write('Search for a catalog artist in the sidebar, or try one of these real-data examples. Then open a workspace to inspect the evidence.')
        examples=[('Compare concentration', ['Taylor Swift','BTS'], 'Overview'), ('Inspect a small audience', ['Waxahatchee'], 'Exclusion sensitivity'), ('Explore single-song listening', ['Mitski'], 'Audience patterns')]
        for col,(label,example,target) in zip(st.columns(3),examples):
            available=[k for k in example if k in artists]
            if available:
                col.button(label,on_click=choose_example,args=(available,default_dates,target),width='stretch')
        render_coverage(context)
        return
    if len(dates)!=2 or dates[0]>dates[1] or dates[0]<first or dates[1]>last:
        st.warning('Choose a complete, ordered playback-date range within observed bounds.'); render_coverage(context); return
    second_dates=None
    extra_credits=[]
    group_artist=None
    preview_credit=None
    if workspace=='Compare periods':
        second_dates=st.date_input('Period 2 playback dates (UTC)', value=default_dates, min_value=first, max_value=last, key='second_dates')
        if not valid_dates(second_dates,first,last):
            st.warning('Choose a complete, ordered second period within observed playback bounds.')
            return
    if workspace=='Credit groups':
        st.subheader('Review an artist’s credit variants')
        st.write('Keep the exact-credit result and optionally compare it with a reviewed group. Suggestions are text matches, not verified artist identities. Co-credits may include other artists.')
        if state.get('group_artist') not in keys:
            state.group_artist=keys[0]
        group_artist=st.selectbox('Artist to group', keys, key='group_artist')
        credit_search=st.text_input('Search credit variants (optional)', key='credit_search', placeholder='Leave blank for suggested variants')
        candidates=credit_candidates(metadata.artists,group_artist,credit_search)
        credit_key='credits_'+group_artist
        stored=state.get('reviewed_credit_groups',{}).get(group_artist, state.get(credit_key,[]))
        previous=[k for k in stored if k in artists and k!=group_artist]
        if state.get(credit_key,[])!=previous:
            state[credit_key]=previous
        credit_options=list(dict.fromkeys([*previous,*candidates.artist_key.head(50).tolist()]))
        credit_options=[k for k in credit_options if k!=group_artist and k in artists]
        extra_credits=st.multiselect('Include these reviewed credits', credit_options, key=credit_key, max_selections=20,
                                    on_change=remember_credits,args=(group_artist,credit_key))
        st.caption(f'Showing up to 50 matching credits. Always included: {group_artist}. Review names before adding them; exact track titles are combined within the reviewed group. No global identity mapping is changed.')
        if st.checkbox('Inspect a candidate before including it',key='preview_credit_enabled'):
            preview_options=[credit for credit in credit_options if credit not in extra_credits]
            if preview_options:
                if state.get('preview_credit_key') not in preview_options:
                    state.preview_credit_key=preview_options[0]
                preview_credit=st.selectbox('Candidate credit to inspect',preview_options,key='preview_credit_key')
            else:
                st.info('No unselected candidate is shown. Search for another credit to inspect it.')
    try:
        with st.spinner('Loading selected activity and calculating audience measures…'):
            loaded=rows_cached(source,tuple(sorted(set([*keys,*extra_credits,*([preview_credit] if preview_credit else [])]))),dates[0],dates[1])
            rows=loaded[loaded.artist_key.isin(keys)]
            comparison=compare_artists(rows)
            remaining=remaining_activity(rows) if exclude else None
        if workspace!='Overview':
            render_coverage(context)
        if workspace!='Credit groups':
            render_observation_context(rows,context)
        if workspace=='Remaining listeners':
            remaining_panel(rows,context)
            return
        if workspace=='Daily activity':
            daily_panel(rows,context)
            return
        if workspace=='Audience patterns':
            patterns_panel(rows,context)
            return
        if workspace=='Exclusion sensitivity':
            sensitivity_panel(rows,context)
            return
        if workspace=='Compare periods':
            second_source=replace(source,request_row_limit=max(0,source.request_row_limit-len(rows)))
            second=rows_cached(second_source,tuple(sorted(set(keys))),second_dates[0],second_dates[1])
            periods_panel(rows,second,context,second_dates)
            return
        if workspace=='Credit groups':
            exact=compare_artists(rows[rows.artist_key==group_artist])
            group_rows=combine_credits(loaded,group_artist,extra_credits)
            group_context=replace(context,selected_artists={group_artist:artists[group_artist]})
            render_observation_context(group_rows,group_context,'Reviewed group, selected dates')
            if group_rows.empty:
                st.info(f'No activity was observed for {group_artist} or the reviewed credits in these dates. Change the playback dates or reviewed credits to inspect other activity.')
            grouped=compare_artists(group_rows)
            import pandas as pd
            records=[]
            for label,result in [('Exact credit',exact),('Reviewed credit group',grouped)]:
                records.append({'Scope':label, 'Artist':group_artist, 'Plays':int(result.total_plays.iloc[0]) if len(result) else 0,
                                'Distinct accounts':int(result.distinct_accounts.iloc[0]) if len(result) else 0})
            readable_dataframe(pd.DataFrame(records),hide_index=True,width='stretch')
            if extra_credits:
                from src.explore import credit_review
                review = credit_review(loaded, group_artist, extra_credits)
                shown = review.copy()
                shown['top_account_share'] = shown.top_account_share.map(lambda value: 'Undefined' if pd.isna(value) else f'{value:.1%}')
                st.subheader('Review each added credit')
                st.caption('New accounts are absent from the exact credit and all preceding credits in this table, in the selected dates. Changing the order can change each credit’s new-account count. Top-account share is that account’s share of the credit’s plays. Dates are observed playback dates, not complete listening history.')
                readable_dataframe(shown.rename(columns={'credit': 'Added credit', 'plays': 'Plays', 'accounts': 'Accounts', 'new_accounts': 'New to group so far', 'top_account_plays': 'Top account plays', 'top_account_share': 'Top account share', 'first_playback_day': 'First playback day (UTC)', 'last_playback_day': 'Last playback day (UTC)'}), hide_index=True, width='stretch')
                export_table(review, context, 'credit_review', 'Added credits in order; new accounts relative to exact credit and preceding credits')
            if preview_credit:
                from src.explore import credit_review
                preview=credit_review(loaded,group_artist,[*extra_credits,preview_credit]).tail(1).copy()
                st.subheader('Candidate preview — not included in the group')
                st.caption('New accounts are absent from the exact credit and every credit already selected. The candidate changes neither total above. Check identity and campaign rights before including it.')
                shown_preview=preview.copy()
                shown_preview['top_account_share']=shown_preview.top_account_share.map(lambda value:'N/A' if pd.isna(value) else f'{value:.1%}')
                readable_dataframe(shown_preview.rename(columns={'credit':'Candidate credit','plays':'Candidate plays','accounts':'Candidate accounts','new_accounts':'Accounts new to current group','top_account_plays':'Top account plays','top_account_share':'Top account share','first_playback_day':'First playback day (UTC)','last_playback_day':'Last playback day (UTC)'}),hide_index=True,width='stretch')
            st.write('Included credits (one per line):')
            st.code('\n'.join([group_artist,*extra_credits]),language=None)
            st.caption('Accounts are counted once across included credits. Reported plays are summed; repeated events are retained. Track titles that differ remain distinct; identical titles may still refer to different recordings.')
            output=pd.DataFrame(records)
            output['credit_count']=[1,1+len(extra_credits)]
            output['added_scope_plays']=[0,records[1]['Plays']-records[0]['Plays']]
            output['added_scope_accounts']=[0,records[1]['Distinct accounts']-records[0]['Distinct accounts']]
            st.info(f"Added reporting scope: +{output.added_scope_plays.iloc[1]:,} plays and +{output.added_scope_accounts.iloc[1]:,} distinct accounts across {1+len(extra_credits)} selected credits. This is not audience growth or newly acquired fans.")
            output['included_credits']=[group_artist,' | '.join([group_artist,*extra_credits])]
            export_table(output,context,'reviewed_credit_group','Exact credit and user-reviewed group; scope column identifies each row')
            return
        displayed_comparison=render_comparison(comparison,remaining,context)
        export_table(displayed_comparison,context,'audience_comparison',
                     'Original exact credits with selected zero rows; remaining columns apply only when top_ten_exclusion_applied is true')
        st.divider()
        if state.get('detail_selector') not in keys:
            state.detail_selector=keys[0]
        detail=st.selectbox('Listener detail artist',options=keys,key='detail_selector',format_func=lambda k:artists[k])
        if state.detail_open:
            state.detail_artist=detail
        if st.button('Top 10 listeners',key='open_detail'):
            state.detail_artist=detail; state.detail_open=True
        if state.detail_open:
            if st.button('Close listener detail',key='close_detail'): state.detail_open=False
            else:
                detail_rows=listener_detail(rows,state.detail_artist)
                render_listener_detail(detail_rows,context)
                export_table(detail_rows,context,'original_top_accounts')
                track_panel(rows,state.detail_artist,context)
    except Exception as e:
        st.error(f'Could not load or analyze selected activity: {e}')

if __name__=='__main__': main()
