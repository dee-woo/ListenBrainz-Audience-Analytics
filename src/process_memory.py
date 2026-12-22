"""Process peak resident memory in MiB on macOS, Windows, and Linux."""
import sys

if sys.platform == 'win32':
    import psutil
else:
    import resource


def peak_rss_mb():
    if sys.platform == 'win32':
        return psutil.Process().memory_info().peak_wset / (1024 * 1024)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024 if sys.platform == 'darwin' else 1024)
