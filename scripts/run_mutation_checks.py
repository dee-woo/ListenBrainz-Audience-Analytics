"""Demonstrate focused tests rejecting wrong calculations in disposable copies.

Run: uv run python -m scripts.run_mutation_checks
No application file in the working tree is modified. Each mutant is created in a
fresh temporary directory from one source snapshot, then deleted automatically.
The result records real pytest stdout/stderr, return codes, and substitutions.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TEST = 'tests/test_adversarial_review.py'
MUTATIONS = [
    ('weighted_plays','src/analysis.py','total=int(group.play_count.sum())','total=len(group)','test_weighted_plays_accounts_and_top_share'),
    ('distinct_accounts','src/analysis.py','total,len(ac),heavy','total,len(group),heavy','test_weighted_plays_accounts_and_top_share'),
    ('top_account_share','src/analysis.py','heavy/total','heavy/(total+1)','test_weighted_plays_accounts_and_top_share'),
    ('remaining_plays','src/analysis.py','r.total_plays-r.top_account_plays','r.total_plays','test_fixed_exclusion_and_sensitivity_use_original_ranking'),
    ('single_song_distinct_tracks','src/explore.py',"tracks=('track_key', 'nunique')","tracks=('track_key', 'count')",'test_single_song_uses_distinct_tracks_not_prepared_row_count'),
    ('daily_distinct_accounts','src/explore.py',"accounts=('user_id', 'nunique')","accounts=('user_id', 'count')",'test_daily_accounts_are_distinct_across_tracks'),
    ('track_share_denominator','src/explore.py','tracks.play_count / tracks.play_count.sum()','tracks.play_count / (tracks.play_count.sum()+1)','test_track_detail_reconciles_cross_day_weighted_plays'),
    ('reviewed_credit_union','src/explore.py','included = list(dict.fromkeys([artist_key, *credits]))','included = [artist_key]','test_reviewed_credit_accounts_are_union_not_sum'),
    ('period_difference_direction','src/explore.py',"'plays_difference': p2-p1","'plays_difference': p1-p2",'test_period_difference_uses_selected_period_counts'),
    ('exclusion_sensitivity_accounts','src/explore.py',"'remaining_accounts': max(count-n, 0)","'remaining_accounts': count",'test_fixed_exclusion_and_sensitivity_use_original_ranking'),
    ('credit_new_account_overlap','src/explore.py',"'new_accounts': len(set(selected.user_id) - seen_accounts)","'new_accounts': len(set(selected.user_id))",'test_credit_review_reports_overlap_and_contributing_records'),
    ('peak_day_weighted_plays','src/explore.py',"'peak_day_plays': int(daily.max()) if total else 0","'peak_day_plays': int(daily.min()) if total else 0",'test_peak_day_uses_weighted_events_not_rows'),
    ('plays_per_account_denominator','src/analysis.py','result.total_plays.div(result.distinct_accounts.replace(0, float(\'nan\')))','result.total_plays.div((result.distinct_accounts+1).replace(0, float(\'nan\')))','test_comparison_export_selection_zero_and_remaining_scope'),
    ('repeat_single_song_share','src/explore.py','result.repeat_single_song_accounts.div(result.all_accounts.replace(0, float(\'nan\')))','result.single_song_accounts.div(result.all_accounts.replace(0, float(\'nan\')))','test_single_song_uses_distinct_tracks_not_prepared_row_count'),
]


def run_checks():
    results=[]
    with tempfile.TemporaryDirectory(prefix='listenbrainz-mutations-') as temp:
        base=Path(temp)/'baseline';base.mkdir()
        shutil.copytree(ROOT/'src',base/'src',ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT/'tests',base/'tests',ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy2(ROOT/'pyproject.toml',base/'pyproject.toml')
        # No prepared data is needed for hand-worked fixtures. The separate actual-
        # data check remains in the normal full suite, not in these isolated copies.
        command=[sys.executable,'-m','pytest','-q',TEST,'-k','not runtime_parquet and not open_listener_detail and not reviewed_scope_survives']
        baseline=subprocess.run(command,cwd=base,capture_output=True,text=True,timeout=90)
        if baseline.returncode:
            raise RuntimeError('Mutation baseline must pass:\n'+baseline.stdout+baseline.stderr)
        source_hashes={str(p.relative_to(base)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (base/'src').glob('*.py')}
        for name,rel,old,new,test_name in MUTATIONS:
            work=Path(temp)/name;shutil.copytree(base,work,ignore=shutil.ignore_patterns('__pycache__','.pytest_cache'))
            path=work/rel;source=path.read_text()
            if source.count(old)!=1:
                raise RuntimeError(f'{name}: expected exactly one mutation target, found {source.count(old)}')
            path.write_text(source.replace(old,new,1))
            command=[sys.executable,'-m','pytest','-q',f'{TEST}::{test_name}']
            run=subprocess.run(command,cwd=work,capture_output=True,text=True,timeout=90)
            # Return code1 means assertions failed, as intended. Collection/config
            # errors (2+) do not prove a test detects a wrong calculation.
            caught=run.returncode==1 and 'FAILED' in run.stdout and 'AssertionError' in run.stdout
            results.append({'mutation':name,'source_file':rel,'replace':old,'with':new,'test':test_name,'command':'python -m pytest -q '+f'{TEST}::{test_name}','returncode':run.returncode,'caught':caught,'stdout':run.stdout,'stderr':run.stderr})
            print(('CAUGHT' if caught else 'NOT CAUGHT')+' '+name,flush=True)
        report={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'method':'Intentional calculation errors in isolated disposable source copies. No working-tree app files edited. Assertions must fail (pytest exit1); collection errors do not count.','source_snapshot_sha256':source_hashes,'baseline_command':'python -m pytest -q '+TEST+' -k "not runtime_parquet and not open_listener_detail and not reviewed_scope_survives"','baseline_stdout':baseline.stdout,'baseline_returncode':baseline.returncode,'mutations':results,'all_caught':all(r['caught'] for r in results),'scope':'Hand-worked fixtures protect the listed implemented main-result families. This is not independent validation from the original publisher data and does not prove that every possible defect is caught.'}
        (ROOT/'evidence').mkdir(exist_ok=True)
        (ROOT/'evidence/mutation-checks.json').write_text(json.dumps(report,indent=2)+'\n')
        return report


if __name__=='__main__':
    report=run_checks()
    print(f"{sum(r['caught'] for r in report['mutations'])}/{len(report['mutations'])} mutations caught; evidence/mutation-checks.json")
    raise SystemExit(0 if report['all_caught'] else 1)
