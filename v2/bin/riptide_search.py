#!/usr/bin/env python3
"""Search dedispersed time series for slow pulsars with riptide's FFA, and write candidates.xml."""
import argparse
import csv
import glob
import json
import os
import subprocess

import candidates as candidate_file
from sigproc_header import read_header


def configuration(settings, threads):
    """Return riptide's own configuration. JSON is valid YAML."""
    ranges = [{
        'name': f"{row['period_min']}-{row['period_max']}s",
        'ffa_search': {**row, 'wtsp': 1.5},
        'find_peaks': {'smin': min(6.0, settings['min_snr'])},
        'candidates': {'bins': row['bins_min'], 'subints': 32},
    } for row in settings['ranges']]
    return {
        'processes': threads,
        'data': {'format': 'presto', 'fmin': None, 'fmax': None, 'nchans': None},
        'dmselect': {'min': None, 'max': None, 'dmsinb_max': None},
        'dereddening': {'rmed_width': settings['median_width'], 'rmed_minpts': 101},
        'ranges': ranges,
        'clustering': {'radius': 0.2},
        'harmonic_flagging': {'denom_max': 100, 'phase_distance_max': 1.0, 'dm_distance_max': 3.0, 'snr_distance_max': 3.0},
        'candidate_filters': {'dm_min': None, 'snr_min': settings['min_snr'], 'remove_harmonics': settings['remove_harmonics'],
                              'max_number': settings['total_cands_limit']},
        'plot_candidates': settings['plots'],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--time_series', required=True, help='directory written by dedisperse.py')
    parser.add_argument('--filterbank', required=True)
    parser.add_argument('--settings', required=True, help='JSON file with the search settings')
    parser.add_argument('--coherent_dm', type=float, default=0.0)
    parser.add_argument('--threads', type=int, default=1)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    with open(args.settings) as f:
        settings = json.load(f)
    with open(f'{args.time_series}/piece.json') as f:
        piece = json.load(f)

    with open('riptide.yaml', 'w') as f:
        json.dump(configuration(settings, args.threads), f, indent=2)
    os.makedirs('riptide', exist_ok=True)
    with open('riptide.log', 'w') as log:
        subprocess.run(['rffa', '-c', 'riptide.yaml', '-o', 'riptide', *sorted(glob.glob(f'{args.time_series}/*.inf'))],
                       stdout=log, stderr=log, check=True)

    found = []
    if os.path.exists('riptide/candidates.csv'):        # not written when nothing was found
        with open('riptide/candidates.csv', newline='') as f:
            found = [{key: float(row[key]) for key in ('period', 'dm', 'snr')} for row in csv.DictReader(f)]
    recorded = {k: v for k, v in settings.items() if k not in ('dms', 'name', 'ranges')}
    candidate_file.write(args.output, read_header(args.filterbank),
                         {'infilename': args.filterbank, 'cdm': args.coherent_dm, 'size': piece['length'], **recorded},
                         piece['segment'], settings['dms'], found)
    print(len(found))


if __name__ == '__main__':
    main()
