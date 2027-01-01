#!/usr/bin/env python3
"""Search one piece of a filterbank with PRESTO, or its GPU version PrestoZL, and write candidates.xml.

Dedisperses, transforms and searches every DM, then keeps the strongest detection of each signal.
Only the standard library is used, because the PRESTO images have little else.
"""
import argparse
import glob
import json
import os
import re
import struct
import sys
from bisect import bisect_left, bisect_right, insort
from concurrent.futures import ThreadPoolExecutor

import candidates as candidate_file
from dedisperse import Piece, run
from sigproc_header import read_header

SPEED_OF_LIGHT = 299792458.0
# PRESTO's fourierprops: r, r_err, z, z_err, w, w_err and 11 more numbers.
CAND_RECORD = struct.Struct('dfdfdf11f')


def read_accelsearch(path, dm, duration):
    """Read an accelsearch result and convert it to the middle of the observation.

    accelsearch reports the average frequency r and drift z over the observation. With a drift that itself
    changes (w), the frequency in the middle is lower than the average by w/24 bins.
    """
    rows = []
    with open(path) as f:
        for line in f.read().splitlines()[3:]:
            if not line.strip():
                break
            rows.append(line.split())
    with open(path + '.cand', 'rb') as f:
        records = f.read()
    if len(records) != len(rows) * CAND_RECORD.size:
        raise RuntimeError(f'{path}.cand does not have the expected layout')

    found = []
    for row, record in zip(rows, CAND_RECORD.iter_unpack(records)):
        r, z, w = record[0], record[2], record[4]
        frequency = (r - w / 24) / duration
        found.append({
            'period': 1 / frequency, 'dm': dm, 'snr': float(row[1]), 'nh': int(row[4]).bit_length() - 1,
            'acc': 0.0 - z * SPEED_OF_LIGHT / (frequency * duration ** 2),
            'jerk': 0.0 - w * SPEED_OF_LIGHT / (frequency * duration ** 3)})
    return found


def sift(found, duration, remove_harmonics=True):
    """Keep the strongest detection of each signal, over all DMs, accelerations and jerks.

    The number of other detections that were merged into it is stored as 'nassoc'.
    """
    ratios = [1.0]
    if remove_harmonics:
        ratios += [float(n) for n in range(2, 17)] + [1 / n for n in range(2, 17)] + [3 / 2, 2 / 3, 5 / 2, 2 / 5, 4 / 3, 3 / 4]
    kept, order = [], []          # order: (frequency in bins, index in kept), sorted
    for candidate in sorted(found, key=lambda c: -c['snr']):
        r = duration / candidate['period']
        drift = candidate['acc'] * r * duration / SPEED_OF_LIGHT
        match = None
        for ratio in ratios:
            # Side lobes at a wrong drift are displaced by up to half the difference in drift.
            reach = 1.1 if ratio != 1 else 60
            for position in range(bisect_left(order, (r / ratio - reach, -1)), bisect_right(order, (r / ratio + reach, len(kept)))):
                other_r, index = order[position]
                tolerance = 1.1
                if ratio == 1:
                    other = kept[index]
                    tolerance += abs(drift - other['acc'] * other_r * duration / SPEED_OF_LIGHT) / 2
                if abs(r / ratio - other_r) <= tolerance:
                    match = index
                    break
            if match is not None:
                break
        if match is None:
            insort(order, (r, len(kept)))
            kept.append({**candidate, 'nassoc': 0})
        else:
            kept[match]['nassoc'] += 1
    return kept


def search_dm(stem, dm, duration, settings):
    """Transform and search one time series, then delete its files."""
    log = f'{stem}.log'
    run('realfft', f'{stem}.dat', log=log)
    os.remove(f'{stem}.dat')
    if settings['rednoise']:
        run('rednoise', f'{stem}.fft', log=log)
        os.replace(f'{stem}_red.fft', f'{stem}.fft')
    options = ['-numharm', settings['numharm'], '-zmax', settings['zmax'], '-sigma', settings['min_sigma'], '-flo', settings['min_freq']]
    if settings['wmax'] or settings['gpu']:      # without -wmax, PrestoZL crashes on short data
        options += ['-wmax', settings['wmax'] or 0]
    if settings['max_freq']:
        options += ['-fhi', settings['max_freq']]
    if settings['zaplist']:
        options += ['-zaplist', settings['zaplist']]
    if not settings['remove_harmonics']:
        options += ['-noharmremove']
    if settings['gpu']:
        options += ['-batchsize', settings['batch_size']]
    options += (settings['extra_args'] or '').split()
    run('accelsearch_cu' if settings['gpu'] else 'accelsearch', *options, f'{stem}.fft', log=log)
    results = [name for name in glob.glob(f'{glob.escape(stem)}_ACCEL_*') if re.search(r'ACCEL_\d+(_JERK_\d+)?$', name)]
    found = read_accelsearch(results[0], dm, duration) if results else []      # no file when nothing was found
    for path in glob.glob(f'{glob.escape(stem)}*'):
        os.remove(path)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--filterbank', required=True)
    parser.add_argument('--settings', required=True, help='JSON file with the search settings')
    parser.add_argument('--coherent_dm', type=float, default=0.0)
    parser.add_argument('--threads', type=int, default=1)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    with open(args.settings) as f:
        settings = json.load(f)

    header = read_header(args.filterbank)
    piece = Piece(args.filterbank, header, settings)
    duration, dms = piece.duration, settings['dms']
    processes = settings['processes'] or (1 if settings['gpu'] else args.threads)

    found = []
    # Search as we go, so that the time series of only a few DMs are on disk at once.
    for part, stems in piece.dedisperse('presto', args.threads):
        with ThreadPoolExecutor(processes) as pool:
            for result in pool.map(lambda stem, dm: search_dm(stem, dm, duration, settings), stems, part):
                found += result
        print(f'Searched DM {part[0]} to {part[-1]}, {len(found)} detections so far', file=sys.stderr, flush=True)

    # accelsearch applies its limit to the highest harmonic, so slower fundamentals get through.
    found = [c for c in found if c['period'] <= 1 / settings['min_freq']]
    kept = sift(found, duration, settings['remove_harmonics'])[:settings['total_cands_limit']]
    recorded = {k: v for k, v in settings.items() if k not in ('dms', 'name')}
    candidate_file.write(args.output, header, {'infilename': args.filterbank, 'cdm': args.coherent_dm, 'size': piece.length, **recorded},
                         piece.segment(), dms, kept)
    print(len(kept))


if __name__ == '__main__':
    main()
