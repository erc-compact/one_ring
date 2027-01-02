#!/usr/bin/env bash
# Makes noise with two pulsars in it, cleans, searches and folds it, and fails if a pulsar is not recovered with the
# right period, acceleration and DM. Needs Docker, Nextflow, Python, numpy and the riptide image, but no GPU.
#   search_test.sh [new directory for the results]
set -euo pipefail
V2="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $# -gt 0 ]]; then mkdir "$1"; cd "$1"
else work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT; cd "$work"; fi

python3 "$V2/tests/make_filterbank.py" fake.fil --tobs 600 --nchans 64 \
    --pulsar period=0.01,dm=30,acc=50,width=0.05,amp=0.03 \
    --pulsar period=1.3,dm=30,acc=0,width=0.02,amp=0.06

cat > search.yaml <<'END'
beams: fake.fil
images: {presto: 'vishnubk/presto5:latest'}     # the default image is three times larger, because it is made for GPUs
dm_plan:
  - {start: 26, end: 34, step: 1}
searches:
  - {name: fast, engine: presto, acc_max: 100, max_freq: 200}
  - {name: slow, engine: riptide, period_min: 0.5, period_max: 3}
END
"$V2/one_ring" run search.yaml -profile docker -ansi-log false

python3 - <<'END'
import csv
import glob
import sys

# For each search: what it has to recover, and how far off it may be. 'period', 'acc' and 'dm' are the values from the
# search, and the others are from the fold. Both are checked, because the fold can repair a wrong value from the search.
PULSARS = {'fast': {'period': (0.01, 1e-7), 'acc': (50, 5), 'dm': (30, 0.5),
                    'p0_new': (0.01, 1e-7), 'acc_new': (50, 2), 'dm_new': (30, 0.5)},
           'slow': {'period': (1.3, 1e-4), 'dm': (30, 2), 'p0_new': (1.3, 1e-4), 'acc_new': (0, 20), 'dm_new': (30, 2)}}
missing = False
for search, pulsar in PULSARS.items():
    folds = [row for path in glob.glob(f'results/*/*/*/fold/{search}_full/*/search_fold_merged.csv')
             for row in csv.DictReader(open(path))]
    found = [row for row in folds if float(row['S/N_new']) > 20
             and all(abs(float(row[key]) - value) < tolerance for key, (value, tolerance) in pulsar.items())]
    print(f'\n{search}: {len(folds)} folds,', 'pulsar found' if found else 'PULSAR NOT FOUND')
    for row in found or folds:
        print('   ', ', '.join(f'{key} {float(row[key]):.7g}' for key in (*pulsar, 'S/N_new')))
    missing |= not found
sys.exit(missing)
END
