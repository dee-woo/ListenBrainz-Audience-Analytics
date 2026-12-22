# 06 — Dashboard controls and orchestration

**Owner: Tara**  
**Piece:** Streamlit entry point, default settings, and session state.  
**Basis:** `00-vision.md` and the proposed contracts in `01-design.md`. This specification follows that plan; it does not claim the team has confirmed its outstanding decisions. Function names below are proposed interfaces to reconcile with the other piece files when combining the prompt.

## Job and boundaries

Build the interface a label catalog analyst uses before a campaign-planning meeting. Let the analyst select artists and playback dates, compare their observed ListenBrainz activity, exclude each artist's heaviest contributors, and open its original Top 10 listeners detail.

The dashboard owns controls and coordinates calls. It reads `settings.toml`, obtains startup metadata through Derek's loader, sends validated requests to the loader and Amyle's analysis functions, and passes their result tables to Vishnu's views. It must not read raw dumps or prepared Parquet directly, normalize artist names, group listens, rank listeners, calculate percentages, or recalculate metrics for display. Zimeng owns preparation; metric definitions remain in the analysis piece.

## What this piece receives and returns

| Receives | Use |
|---|---|
| TOML defaults | Title, default artist keys, initial date-window length, exclusion default, fixed `top_n`, and bounded cache settings. |
| Startup metadata from the loader | Prepared-data version, available artist keys and labels, observed UTC playback-date bounds, account display labels as needed, and the coverage manifest. |
| User controls | Selected artist keys, first and last UTC playback dates, exclusion toggle, and optional detail artist. |
| Selected rows from the loader | Pass unchanged to analysis. Rows have the prepared schema and positive `play_count` specified in `01-design.md`. |
| Analysis result tables | Pass unchanged to the matching views, together with labels and coverage information. |

**Produces:** a validated selection request; coordinated loader, analysis, and rendering calls; and session state representing the current screen. It does not create a new dataset or write selections to disk.

## Interface and controls

Use a main comparison area with filters in the sidebar and a listener-detail section below the comparison.

| Control or display | Required behavior |
|---|---|
| Artist multiselect | Offer artists from the startup index. Store stable `artist_key` values and show `artist_label`. If labels collide, show a short key beside the label so users can distinguish them. Support one or more artists. |
| Playback-date range | Label it **Playback dates (UTC)**. Both selected dates are inclusive. Limit the picker to the observed bounds supplied by metadata; these bounds do not imply complete historical coverage. |
| Exclusion toggle | Label it **Exclude each artist's top 10 accounts**. Default off. Help text explains that accounts are ranked separately for each artist using the full selected period, before exclusion. |
| Comparison | Always show original total plays, distinct accounts, and original top-10 share. When exclusion is on, also show the returned remaining plays and accounts. Keep original concentration visible. |
| Detail artist and button | Let the analyst choose one currently selected artist and press **Top 10 listeners**. Keep the resulting detail section open across reruns until the artist is removed or the analyst closes it. |
| Selection summary | Show the selected artists, inclusive UTC dates, and whether exclusion is on beside the results so the comparison can be interpreted correctly. |
| Coverage note | Show the exact source dump/window and explain that results describe observed ListenBrainz accounts, not the whole music market. Explain that submission dumps can include older imported history and the selected playback period may have incomplete coverage. |

When exclusion is on, listener detail still describes the **original top accounts before exclusion**. Label this explicitly. Do not send already-excluded rows into the detail calculation.

## Defaults and session state

Keep shared options in `settings.toml` rather than repeating them in widgets and calculations. Proposed configuration:

```toml
[dashboard]
title = "Artist audience comparison"
default_artist_keys = []
default_window_days = 30
exclude_top_accounts = false
top_n = 10

[cache]
max_entries = 4
ttl_seconds = 900
```

The cache values are provisional starting bounds, not measured performance claims. Tune them after measuring the actual prepared dataset and broad requests. A bounded number of entries alone does not guarantee that a single selection fits in memory.

An empty default artist list means the analyst chooses artists before querying. If valid default keys are configured, select those. Ignore unavailable configured keys with a clear notice. Default the date range to the last 30 calendar days ending at the latest observed playback day, clipped to the dataset's earliest playback day. This is a reproducible initial selection, not a claim that those days are complete. Keep `top_n` fixed at 10 for the current vision; do not add a competing top-N widget.

Keep these values in `st.session_state`: selected artist keys, start date, end date, exclusion flag, detail artist or `None`, whether detail is open, and prepared-data version. Initialize defaults once per session. Do not reset valid selections every time Streamlit reruns. Use stable, distinct widget keys.

If a detail artist is removed from the selection, close its detail view and clear the stale key. If the selected dates change while detail is open, refresh that artist's detail for the new dates. If the prepared-data version changes, invalidate old result references, reconcile artists and dates against the new metadata, and notify the analyst if selections changed. Sessions are independent; no user selections need to persist between visits.

## Call sequence and hand-offs

1. **At startup:** read and validate TOML, then call the loader's metadata interface. Initialize session defaults and draw the controls. Loading metadata must not load the full prepared dataset.
2. **Before querying:** require at least one valid artist and two dates with start no later than end. A partially selected date range shows an instruction to finish selecting it. Invalid settings or requests stop downstream calls and show an actionable message.
3. **When artists or dates change:** pass artist keys, inclusive UTC dates, and prepared-data version to the loader. The loader owns the SQL date predicates, including the exclusive midnight after the last day. Do not convert dates using the computer's local timezone.
4. **For comparison:** pass the selected rows and `top_n=10` to analysis for the original comparison and account ranking. If exclusion is on, request the corresponding remaining-activity table from analysis. Exclusion is per artist and does not rerank the remaining accounts.
5. **For listener detail:** when opened, request the chosen artist's original top-account detail using the same unexcluded selected rows and date request. Pass the returned plays, distinct tracks, most-played track, and that track's share to the detail view.
6. **Render:** pass result tables and display context to the views. On any change, results must correspond to the currently displayed selection; clear or replace stale results before presenting a new request as successful.

Proposed interface outline; these are contracts, not application implementation:

```python
# Derek's loader
load_metadata() -> metadata
load_selected_rows(data_version, artist_keys, start_date, end_date) -> rows

# Amyle's analysis: all receive original selected rows
compare_artists(rows, top_n=10) -> comparison_table
remaining_activity(rows, top_n=10) -> remaining_table
listener_detail(rows, artist_key, top_n=10) -> detail_table

# Vishnu's views
render_comparison(comparison_table, remaining_table_or_none, context) -> None
render_listener_detail(detail_table, context) -> None
```

Dashboard validation ensures the detail artist belongs to the selected artist keys. Analysis owns play-count summation, tie rules, ranking, exclusions, and empty-share definitions. Views own table formatting, percentage formatting, and readable metric labels.

## Reruns, caching, and real data size

Streamlit reruns the script on interactions; use caches so rerunning does not repeat expensive work unnecessarily. The selected-row cache key includes prepared-data version, a canonical sorted tuple of artist keys, and both dates. Keep the user's display ordering separate from that canonical cache key. Analysis cache keys also include the relevant analysis options and detail artist when applicable.

Changing only exclusion must reuse selected rows. Opening detail must reuse those rows and request only the required detail calculation. Identical requests can reuse cached results; different dates or data versions cannot reuse incompatible results. Coordinate cache ownership with the loader and analysis pieces so the dashboard does not wrap an already-cached operation in a second cache holding another copy of the same data.

Keep only bounded selected rows and result tables in memory, with no raw dataset in session state. Show a loading indicator while work runs. If a request is too broad for the measured loader limits, show its request-too-large message and ask the analyst to narrow artists or dates. Never silently truncate rows or present partial totals as complete results.

## Empty states and failures

- With no artists selected, show **Choose at least one artist to compare** and make no selected-data or analysis call.
- With no matching rows, show **No observed listens for these artists and UTC dates**. Do not display a zero top-10 share; undefined shares remain N/A. If only some selected artists have no activity, identify them using the selected metadata and returned result keys without calculating replacement metrics.
- With fewer than 10 accounts, display the available accounts; do not manufacture additional rows.
- If exclusion removes all activity, show the returned zero remaining plays/accounts and explain that the original top accounts account for all observed activity. Original metrics and detail remain available.
- If settings, metadata, or prepared data are unavailable or incompatible, show an actionable error and stop dependent calls. Do not report a data-access failure as an empty audience. Do not expose a raw traceback in the main interface.

## How to check this piece

Check orchestration with a tiny fixture or stub loader, analysis functions, and views. Inspect calls and rendered context; metric arithmetic belongs to Amyle's checks.

| Scenario | Expected dashboard behavior |
|---|---|
| First visit with no default artists | Controls and source note appear; no selected-row query occurs. |
| Select two artists and a valid range | Loader receives both keys and the inclusive UTC dates; analysis receives its original rows; views receive returned tables and matching context. |
| Same-day range | Request is accepted as one whole UTC playback day. Verify the boundary contract with Derek's loader checks. |
| Missing, reversed, or unavailable dates/keys | Show a useful validation message; make no downstream call for the invalid request. |
| Toggle exclusion | Selected rows are reused; original concentration stays visible; only the returned remaining activity is added or hidden. |
| Open artist A's detail while exclusion is on | Detail analysis receives unexcluded rows and artist A's key. |
| Remove the open detail artist or change dates | Removed artist's detail closes; retained artist's open detail updates for the new dates. No stale detail remains. |
| No activity, fewer than 10 accounts, or nothing left after exclusion | Appropriate empty/small-result state appears with the original coverage context. |
| Same request, then a changed data version | Repeat request can hit cache; changed version cannot reuse old results. |
| Loader failure or oversized request | Show an actionable error without a misleading empty or partial comparison. |

Finally walk through the four use cases in `01-design.md`: compare artists; exclude their top accounts; inspect original top-listener track behavior; then change artists/dates and confirm every visible result and label updates together.
