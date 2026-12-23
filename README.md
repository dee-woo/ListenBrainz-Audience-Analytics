# ListenBrainz Audience Analytics

A dashboard that helps a music catalog analyst look behind an artist's play count. It measures **artist reach** (how many accounts listen), **listener concentration** (how much comes from a few heavy accounts) and **fan engagement** (whether accounts replay one song or explore more).

Built with Python, Streamlit, DuckDB, pandas and Parquet from 3.98 million public [ListenBrainz](https://listenbrainz.org/) listening events, grouped into 2.97 million rows.

![Overview comparing Taylor Swift and BTS](docs/screenshots/overview.png)

**[Try the live app](https://listenbrainz-audience-analytics-dee-woo.streamlit.app/)** (it may take a moment to wake up)

**[Watch the five-minute demo](docs/demo.mp4)** (AI-narrated)

## Why play counts are not enough

In our data, BTS has about 52 times as many plays as Taylor Swift, but only 1.3 times as many accounts:

| Artist | Plays | Accounts | Plays per account | Share from top 10 accounts |
|---|---:|---:|---:|---:|
| Taylor Swift | 3,397 | 570 | 5.96 | 45.8% |
| BTS | 177,913 | 727 | 244.72 | 10.8% |

*Playback dates September 20 to October 19, 2026. These describe accounts in one ListenBrainz data file, not the whole music market.*

A ranking by plays would suggest a far larger audience. The account counts show that most of the gap comes from more plays per account.

## What the app does

| Workspace | Question it answers |
|---|---|
| Overview | How many plays and accounts does each artist have, and how concentrated are they? |
| Remaining listeners | What is left after removing each artist's top 10 accounts? |
| Credit groups | What changes when collaborations are added, counting each account only once? |
| Compare periods | How do two date ranges differ? |
| Exclusion sensitivity | Does the result depend on removing 1, 3, 5 or 10 accounts? |
| Daily activity | Does the result come from one unusual day? |
| Audience patterns | How many accounts played only one song, once or repeatedly? |

### Example: which credits belong in the report?

"Lady Gaga" and "Lady Gaga, Bruno Mars" are separate artist credits in the data. Adding their account totals by hand would count some accounts twice. The app counts each account once and keeps the original result beside the wider one.

| Scope | Plays | Accounts |
|---|---:|---:|
| Lady Gaga only | 1,105 | 441 |
| With five reviewed collaboration credits | 1,173 | 479 |

![Credit groups for Lady Gaga](docs/screenshots/credit-groups.png)

<details>
<summary>More screenshots</summary>

**Audience patterns: Mitski**

![Audience patterns](docs/screenshots/audience-patterns.png)

**Compare periods: Waxahatchee**

![Compare periods](docs/screenshots/compare-periods.png)

**Credit variants: Arcade Fire**

![Arcade Fire credit variants](docs/screenshots/arcade-fire-credits.png)

</details>

## How it works

```text
ListenBrainz daily file (JSON lines)
  -> src/prepare_data.py    stream and validate each JSON record in Python,
                            drop usernames, aggregate in DuckDB, write Parquet
  -> src/load_data.py       query the chosen artists and dates with parameterized DuckDB SQL
  -> src/analysis.py, src/explore.py    calculate the measures with pandas
  -> dashboard.py, src/views.py, src/explore_views.py    show results in Streamlit
```

- **Small data files:** 3,982,075 events become 2,967,569 rows in about 57 MB, so the app does not need the raw download.
- **Clear limits:** a request that is too large is refused with a message. It never returns a partial result.
- **Small audiences:** shares based on few accounts are shown with context, because 100% of one account means very little.

## Built from specifications

We designed this repository for agentic development. Before any app code existed, the team wrote specifications for the metrics, data contracts and edge cases. They are in [`specs/`](specs/README.md).

1. **Specify:** each member wrote one piece, and we combined them into [one build prompt](specs/one-shot-prompt.md).
2. **Build:** a coding agent built the first working version from that prompt in one session, with 22 automated tests.
3. **Check and extend:** we audited the result, recalculated its numbers in SQL, fixed errors and added features. The suite now has 73 tests.
4. **Deploy:** we published the app on Streamlit Community Cloud.

## Run it

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```sh
git clone https://github.com/dee-woo/ListenBrainz-Audience-Analytics.git
cd ListenBrainz-Audience-Analytics
uv sync --locked
uv run streamlit run dashboard.py
```

## Testing

```sh
uv run pytest -q                              # 73 automated tests
uv run python -m scripts.validate_numbers     # 15 results recalculated in SQL
uv run python -m scripts.validate_cases       # 14 checks on the worked examples
uv run python -m scripts.run_mutation_checks  # adds 14 deliberate errors; tests must catch each
```

## Known limits

- **Mostly one day of data.** The source file covers submissions from October 18 to 19, 2026. Earlier dates have far fewer records, so a rise between periods may only reflect missing data. October 19 contains only the first few seconds of submissions.
- **Not checked against the original file.** The numbers were recalculated from our prepared data, but the original download was not kept. An error made during preparation could therefore go unnoticed.
- **Not a market sample.** ListenBrainz accounts are volunteers. The results do not show total fans, campaign impact or bot activity.
- **Artist spellings are separate.** "System of a Down" with different capital letters appears as separate artists.
- **Period 2 dates reset** when you leave Compare periods and come back.

## Privacy

ListenBrainz publishes its listening data under CC0. This repository contains numeric account IDs but no usernames. The IDs are ListenBrainz's own, so someone with the public source data could still match them to accounts.

## Team

A team project for DSO 576 at the University of Southern California, Fall 2026. The team wrote the specification, and a coding agent generated the first version from it as part of the course. The team then audited, extended, tested and deployed the app using AI coding agents, with guidance from Professor Peng Shi.

| Member | Design area | Worked example |
|---|---|---|
| Derek Wu ([@dee-woo](https://github.com/dee-woo)) | Data loader | Arcade Fire credit variants |
| Vishnu Kharva ([@vkharva02](https://github.com/vkharva02)) | Views | Taylor Swift and BTS |
| Zimeng Yang ([@Zimeng-Yang](https://github.com/Zimeng-Yang)) | Data preparation | Waxahatchee |
| Amyle Duong | Analysis | Mitski |
| Tara Afshari ([@taraafshari](https://github.com/taraafshari)) | Dashboard controls | Lady Gaga collaborations |

Derek also added the context shown beside shares from small audiences. Vishnu added the breakdown of what each collaboration credit contributes.

This is a cleaned copy of the team's final project, published by Derek Wu. Class files and usernames were removed.
