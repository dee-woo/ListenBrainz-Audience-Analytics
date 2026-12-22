from dataclasses import dataclass
from datetime import date
from pathlib import Path
import pandas as pd

COLUMNS = ['playback_day_utc', 'artist_key', 'artist_label', 'user_id', 'track_key', 'track_label', 'play_count']
DTYPES = {c: 'string' for c in ['artist_key','artist_label','track_key','track_label']}
DTYPES.update(user_id='int64', play_count='int64')

def typed_rows(rows=None):
    frame = pd.DataFrame(rows, columns=COLUMNS)
    frame['playback_day_utc'] = pd.to_datetime(frame['playback_day_utc']).dt.date
    return frame.astype(DTYPES)

@dataclass(frozen=True)
class PreparedSource:
    rows_path: Path
    artist_index_path: Path
    coverage_path: Path
    version: str
    request_row_limit: int = 500_000

@dataclass(frozen=True)
class LoadRequest:
    artist_keys: tuple[str, ...]
    first_day_utc: date
    last_day_utc: date

@dataclass
class StartupMetadata:
    artists: pd.DataFrame
    manifest: dict

@dataclass
class DisplayContext:
    first_day: date
    last_day: date
    manifest: dict
    selected_artists: dict[str, str]
    excluded: bool = False
