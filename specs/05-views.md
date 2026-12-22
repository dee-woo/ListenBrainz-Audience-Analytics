# 05 - Views

**Proposed owner:** Vishnu

## Purpose and boundary

This piece renders the analysis results for a catalog analyst comparing an
artist's observed ListenBrainz audience before a campaign-planning meeting. It
supports the four use cases in `00-vision.md` / `01-design.md`: artist-period
comparison, top-account exclusion, top-listener detail, and comparison under
the same definitions after a changed request.

It renders tables, labels, coverage limits, and empty states. It does **not**
open raw or prepared data files, query DuckDB, inspect Streamlit session state,
own the artist/date/exclusion controls, or calculate/rerank any metric. The
dashboard supplies display settings and result tables; analysis owns metric
definitions and calculations.

## Contract

Each render function receives already computed tables and display settings,
then writes a readable display to the container provided by the dashboard. It
returns no data and creates no filter or state change. The dashboard remains
responsible for user controls and for requesting fresh results.

| Rendered view | Receives from analysis/dashboard | Displays | Must not calculate or change |
|---|---|---|---|
| **Artist comparison** | One comparison row per selected artist: artist label, total plays, distinct accounts, and top-10 share; selected UTC date range; coverage note | A comparable table with one row per artist and clear units for plays, accounts, and percentage share | Counts, distinctness, top-10 membership, share, artist selection, or dates |
| **Remaining activity** | One remaining-activity row per selected artist after the analysis piece applies its per-artist top-account exclusion; original top-10 share; exclusion label | Remaining plays and accounts beside the original concentration, with language that says the original top accounts were identified before exclusion | The excluded accounts, reranking, or the original concentration |
| **Top 10 listeners** | Ordered listener-detail rows for the requested artist: rank, account display label, plays, distinct tracks, most-played track, and that track's share of the account's plays | A titled detail table that lets the analyst see whether heavy listeners explore several tracks or concentrate on one | Listener ranking, track ranking, tie handling, or track-share calculation |
| **Coverage and empty states** | Source dump/window, observed playback-date bounds, and the relevant empty-case signal | The coverage limitation on every result view; an instructional or no-match state instead of invented zero values | Completeness claims, missing-data assumptions, or a numeric share when there are no plays |

## Display behavior

1. Before the dashboard has a valid artist/date request, render an instructional
   state rather than a metric table.
2. With matching rows, show the comparison table first. Each selected artist
   has its own row so an analyst can compare total plays, reach (distinct
   accounts), and concentration (top-10 share) without changing definitions.
3. When the dashboard requests exclusion, show remaining plays/accounts while
   retaining the original top-10 share. The view must make clear that the top
   accounts were selected before exclusion and were not reranked.
4. When the dashboard requests listener detail for an artist, show that
   artist's original top accounts in the analysis-provided order, with their
   track-exploration fields.
5. If fewer than 10 accounts exist, label the detail as all available accounts.
   If exclusion leaves no plays, show zero remaining activity with an
   explanation. If no rows match, show a no-match state, not a zero share.
6. On every results view, show the selected playback-date range, exact source
   dump/window, and a concise coverage note: ListenBrainz is not the entire
   music market, and a submission dump can contain older historical imports.
   Do not suggest the selected date range is complete coverage unless the
   supplied manifest establishes it.

## Displayed definitions

Views repeat these labels exactly; `04-analysis.md` owns their definitions and
values.

| Label | Meaning shown to the analyst |
|---|---|
| Total plays | Sum of `play_count` for the artist and selected UTC playback-date range |
| Distinct accounts | Unique non-missing accounts with positive plays in that artist-period |
| Top-10 share | Percentage of all selected plays for an artist that came from its up-to-10 highest-play accounts before exclusion; N/A when there are no plays |
| Remaining activity | Plays and distinct accounts after removing the original top accounts for that artist; those accounts are not reranked |
| Distinct tracks | Number of unique tracks played by the displayed account for the selected artist-period |
| Most-played-track share | Percentage of that account's plays for the selected artist-period attributable to its most-played track |

## Why these representations

The comparison table puts the three measures needed for the campaign decision
side by side: total activity, audience breadth, and concentration. The
remaining-activity view preserves the original concentration so excluding
heavy listeners cannot hide why the analyst used the view. The listener-detail
table connects concentration to the next question: whether heavy accounts
replay one track or explore the catalog. Tables fit these exact comparisons and
avoid duplicating analysis logic in chart code.

## Done-when checks

| Check | Expected result |
|---|---|
| Give the comparison renderer a two-row result table with known values and a coverage note. | It shows both artists, the supplied plays/accounts/shares with clear labels and units, and the same coverage note; it does not change any value. |
| Give the remaining-activity renderer a row whose remaining plays are `0` and whose original top-10 share is nonzero. | It visibly reports zero remaining activity, retains the original share, and explains that the original top accounts were excluded without reranking. |
| Give the listener-detail renderer fewer than 10 already ordered rows, including an analysis-supplied tied track result. | It shows all supplied rows in that order, labels them as all available accounts, and does not recompute or reorder the tie. |
| Give each renderer an empty/no-match signal. | It shows an explicit empty state and never displays a fabricated `0%` concentration or track share. |
| Walk through the four vision use cases in the running dashboard. | Every displayed measure matches the returned analysis table; artist/date controls and session state stay in `06-dashboard.md`; file access and metric logic stay outside this piece. |

## Sample-grounded validation

`dataset_listenbrainz/sample/listens_20260904.csv` contains the source fields
needed to prepare these results: `user_id`/`user_name`, `timestamp` and
`listened_at_utc`, `artist_name`, and `track_name`. Its 21,276 rows are a
random sample, so use it to verify schema, rendering, and an end-to-end
calculation on a selected fixture - never to display a market-level finding or
to set a production default. The production coverage label must identify the
actual downloaded dump and must warn that a dump is organized by submission
date, while the views filter and label results by playback date.

## Dependencies to confirm with the team

- `04-analysis.md` must fix the returned column names/types and provide the
  comparison, remaining-activity, and listener-detail tables described above.
- `06-dashboard.md` must pass the selected UTC date label, coverage text, empty
  signals, and the requested detail artist; it owns controls and loading state.
- The team must confirm whether the proposed design's views and ownership are
  final, and choose the concrete Streamlit table/chart components and formatting
  conventions without changing the metrics or contracts above.
