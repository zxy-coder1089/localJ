"""Measure one cold directory read while retaining all evidence checks."""
import cProfile
import io
import json
from pathlib import Path
import pstats
import sys
import time

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.lab.catalog import catalog

HERE = Path(__file__).resolve().parent
profile = cProfile.Profile()
started = time.perf_counter()
profile.enable()
data = catalog()
profile.disable()
elapsed = time.perf_counter() - started
assert data['counts']['total'] == 2944
assert data['counts']['historical'] == 100
assert data['counts']['independent_package_ready'] == 72
assert data['counts']['protocol_ready'] == 20
profile.dump_stats(str(HERE / 'catalog-after.prof'))
stream = io.StringIO()
pstats.Stats(profile, stream=stream).sort_stats('cumulative').print_stats(20)
report = {'cold_profiled_seconds': elapsed, 'before_cold_profiled_seconds': 6.282,
          'counts': data['counts'], 'scope': 'one_profiled_local_read_not_a_latency_SLA'}
(HERE / 'catalog-performance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
print(json.dumps(report, ensure_ascii=False))
print(stream.getvalue())
