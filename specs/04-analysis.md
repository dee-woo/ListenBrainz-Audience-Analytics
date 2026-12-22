# 04 — Audience analysis and listener metrics

**Owner: Amyle**

**Piece:** pure calculations for artist comparison, account ranking, remaining activity, and listener detail.

**Basis:** the shared design in `01-design.md` and the hand-offs in `02-data.md`, `05-views.md`, and `06-dashboard.md`. This is a specification for the team's one-shot prompt; the analysis functions have not yet been implemented.

## Job and boundaries

Help a label catalog analyst distinguish audience breadth from concentrated listening, then inspect whether frequent listeners replay one track or explore several. Calculate each measure in one place so comparison, exclusion, and detail use the same definitions.

Analysis receives the loader's original selected rows and returns pandas result tables. It does not read files, query DuckDB, clean identities, select dates, draw Streamlit controls, inspect session state, or modify its input. Preparation owns identities and daily counts; the loader owns artist/date filtering; the dashboard coordinates requests and caching; views format the returned values.

## Contract

Use stateless functions because these calculations need explicit inputs rather than persistent object state. Match the dashboard's proposed interfaces:

```python
def compare_artists(rows: pd.DataFrame, top_n: int = 10) -> pd.DataFrame: ...
def remaining_activity(rows: pd.DataFrame, top_n: int = 10) -> pd.DataFrame: ...
def listener_detail(
    rows: pd.DataFrame, artist_key: str, top_n: int = 10
) -> pd.DataFrame: ...
```

All three receive **unexcluded** rows for the same selected artists and inclusive UTC playback-date range. `top_n` is a positive integer, with booleans rejected; the current dashboard fixes it at 10 from TOML. A smaller value may be used in a hand-worked check. Analysis does not read TOML itself.

The input schema follows preparation:

| Column | Required meaning/type |
|---|---|
| `playback_day_utc` | UTC calendar date already filtered by the loader |
| `artist_key`, `artist_label` | Nonempty string identity and consistent display label |
| `user_id` | Positive signed 64-bit account ID |
| `track_key`, `track_label` | Nonempty string identity and consistent display label; track key is scoped to the artist |
| `play_count` | Positive signed 64-bit integer count of reported plays |

Accept the loader's string/category representations for labels and keys and its date/midnight-normalized representation for UTC days. Use the positive integer account IDs fixed by `02-data.md`; reconcile the loader's broader integer-or-string wording to that prepared contract when combining the prompt. Numeric ID order, rather than lexical string order, determines account ties.

One prepared row is one day/artist/account/track combination, not one play. Sum `play_count` across days and tracks; never use the number of prepared rows as a play total. Reject missing required columns, null required values, invalid counts/IDs, or inconsistent labels with a clear contract error. A correctly shaped empty input is valid. Do not silently drop invalid rows or return partial totals. Keep integer sums exact and detect overflow rather than wrapping.

## Metric definitions and shared calculations

Build shared internal helpers for artist/account totals and ranked accounts, reused by the public functions. Rank each artist independently over its full selected period.

| Measure or rule | Definition |
|---|---|
| Total plays | Sum of `play_count` for an artist |
| Distinct accounts | Number of unique `user_id` values contributing positive plays to that artist |
| Account plays | Sum of `play_count` for one artist/account over all selected dates and tracks |
| Account rank | Sort account plays descending, then numeric `user_id` ascending; assign consecutive ranks starting at 1 |
| Original top accounts | First `min(top_n, distinct_accounts)` ranked accounts per artist, before exclusion; ties do not expand the cutoff |
| Top-account plays | Sum of account plays for those original top accounts |
| Top-10 share | Top-account plays divided by total plays; return an unrounded fraction in `[0, 1]` |
| Remaining activity | Remove each artist's original top accounts from that artist's rows, then sum plays and count distinct remaining accounts; never rerank |
| Distinct tracks | Unique `track_key` count for one original top account and artist across the selected period |
| Most-played track | Sum plays by artist/account/track, then choose greatest track plays; break ties by `track_key` ascending using deterministic, case-sensitive string order |
| Most-played-track share | Winning track's plays divided by that account's total plays; return an unrounded fraction in `[0, 1]` |

An account may be excluded for artist A and remain for artist B. Listener detail always describes the original top accounts, including while exclusion is enabled. Views alone convert fractions to percentage labels and round for display; calculations and rankings use exact counts.

## Returned tables

Return columns in the order listed below. Counts, IDs, and ranks are signed 64-bit integers; labels/keys are strings; shares are floating-point fractions. Empty tables keep the same columns and types. Artist-level tables contain one row per artist present in the input, ordered by `artist_key` ascending. Listener detail is ordered by rank.

| Function | Returned columns |
|---|---|
| `compare_artists` | `artist_key`, `artist_label`, `total_plays`, `distinct_accounts`, `top_account_plays`, `top_account_count`, `top_10_share` |
| `remaining_activity` | `artist_key`, `artist_label`, `remaining_plays`, `remaining_accounts`, `excluded_plays`, `excluded_accounts`, `original_top_10_share` |
| `listener_detail` | `artist_key`, `artist_label`, `rank`, `user_id`, `plays`, `distinct_tracks`, `most_played_track_key`, `most_played_track_label`, `most_played_track_plays`, `most_played_track_share` |

`top_account_count` reports the actual number available up to the cutoff. `excluded_plays` and `excluded_accounts` describe the original top group; `original_top_10_share` equals the comparison's `top_10_share`. The share column names follow the fixed top-10 product language; if `top_n` changes in a future product version, update the names and display contract together.

Account display names are optional metadata, not identities or calculation inputs. The dashboard supplies a `user_id`-to-label lookup to views, which display the supplied label or the ID when unavailable. Preserve `user_id` in detail so matching remains unambiguous.

## Empty cases and failures

- With no input rows, return typed empty tables. The dashboard shows the no-match state rather than fabricating a zero share.
- An artist selected in the interface but absent from the returned rows is absent from the analysis tables. The dashboard identifies it from selected metadata and shows no observed activity; its concentration is N/A, not `0%`.
- Fewer than 10 accounts means all available accounts are the top group. With positive activity, their share is `1.0`; exclusion returns zero remaining plays/accounts while retaining the original share.
- For a valid detail artist with no input rows, return an empty detail table. The dashboard validates that the requested artist belongs to its current selection.
- Exclusion never removes the artist's result row or changes its original comparison/detail. No division by zero is needed for absent artists; any future explicit zero-total representation must use a missing share.
- Invalid input is an error, distinct from a valid empty audience. Let the dashboard report the failure without presenting partial or stale results.

## Run timing, memory, and caching

Use pandas grouping and deterministic sorting on the loader's bounded selection. Compute artist/account totals first; listener detail groups track counts only for the requested artist's original top accounts. Reuse shared intermediate calculations within an analysis request where practical. Avoid copying the complete selection separately for every calculation, and do not retain raw rows in global variables.

Recalculate when artists, playback dates, prepared-data version, or relevant options change. Exclusion and detail reuse the original loaded selection. The dashboard owns the bounded result cache described in `06-dashboard.md`; analysis stays independent of Streamlit. Cache identity includes data version, canonical artist/date selection, function/options, and detail artist when applicable. Do not add a second cache retaining duplicate DataFrames. Measure time and peak memory on narrow and broad accepted selections after implementation; no speed claim is established by this specification.

## Done-when checks

Start with this invented prepared-data fixture. All rows have the same valid UTC day; labels equal keys. Counts greater than 1 deliberately verify weighted aggregation.

| Artist | Account ID | Track | `play_count` |
|---|---:|---|---:|
| A | 1 | a | 3 |
| A | 1 | b | 3 |
| A | 2 | a | 4 |
| A | 3 | c | 4 |
| B | 1 | d | 1 |
| B | 2 | e | 5 |

| Check | Expected result |
|---|---|
| Comparison with `top_n=2` | A: 14 plays, 3 accounts, 10 top-account plays, 2 top accounts, share `10/14`. B: 6 plays, 2 accounts, share `1.0`. |
| Account tie at the cutoff | A ranks IDs 1, 2, 3; IDs 2 and 3 both have 4 plays, so numeric ID 2 wins the second slot. |
| Per-artist exclusion with `top_n=1` | A excludes ID 1 and retains 8 plays/2 accounts. B excludes ID 2 and retains ID 1 with 1 play/1 account. Original shares stay `6/14` and `5/6`. |
| A detail with `top_n=2` | ID 1: rank 1, 6 plays, 2 tracks, winning track a, 3 winning-track plays, share `0.5`. ID 2: rank 2, 4 plays, 1 track, track a, share `1.0`. |
| Default `top_n=10` | A returns all 3 accounts; B all 2. Both original shares are `1.0`; both remaining rows report zero plays/accounts. |
| Cross-day aggregation | Split A/ID 1/track a's count 3 into counts 1 and 2 on two selected days; all results above stay the same. |
| Empty input or absent detail artist | Typed empty result, no exception for valid input, no invented share. |
| Input row order shuffled | Identical sorted outputs, including account and track ties. |
| Input remains unchanged | Compare the original DataFrame before/after each call, including column values, dtypes, and ordering. |
| Invalid input/options | Missing columns, null IDs, nonpositive/fractional counts, inconsistent labels, and `top_n` of 0 or `True` produce clear errors. |

For every nonempty artist verify `total_plays = excluded_plays + remaining_plays` and `distinct_accounts = excluded_accounts + remaining_accounts`. Check that detail plays match the original account totals and that all shares fall within `[0, 1]`. Independently reconcile a small prepared fixture with a direct weighted sum, rather than comparing two calls to the same helper.

Finally walk through the four team use cases with loader and dashboard integration: compare artists; exclude original top accounts; open original listener detail while exclusion is on; change dates/artists and confirm fresh results. These checks validate the specification when the application is built; they are not claims of completed implementation or production findings.
