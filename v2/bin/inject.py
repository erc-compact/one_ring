#!/usr/bin/env python3
"""Add synthetic pulsars to one observation with INCEPTION, and note what a search should find.

Writes the injected filterbank, INCEPTION's own report, and injected.json: each pulsar's topocentric
spin, acceleration and orbit, referred to the middle of the observation.
"""
import argparse
import glob
import json
import os
import subprocess
import sys

from sigproc_header import read_header

# INCEPTION's candfile columns -> ours. Frequencies are topocentric, at the middle of the observation.
CANDFILE = {'DM': 'dm', 'accel': 'acc', 'F0': 'f0', 'F2': 'f2', 'S/N': 'snr', 'Pb': 'pb', 'A1': 'a1', 'T0': 't0',
            'OM': 'omega', 'ECC': 'ecc'}


def read_candfile(path):
    with open(path) as f:
        names, values = (line.split() for line in f.read().splitlines()[:2])
    return {CANDFILE[name]: float(value) for name, value in zip(names, values) if name in CANDFILE}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inception', required=True, help='directory with the INCEPTION code')
    parser.add_argument('--plan', required=True, help='INCEPTION injection plan')
    parser.add_argument('--files', nargs='+', required=True, help='filterbanks of the observation, in time order')
    parser.add_argument('--output', required=True)
    parser.add_argument('--ephem', default='builtin')
    parser.add_argument('--noise', help='mean,std: replace the data with Gaussian noise')
    parser.add_argument('--threads', default='1')
    args = parser.parse_args()

    source = args.files[0]
    if len(args.files) > 1:
        sys.path.insert(0, args.inception)
        from injector.io_tools import merge_filterbanks
        source = 'joined.fil'
        merge_filterbanks(args.files, source)

    os.makedirs('inception', exist_ok=True)
    os.makedirs('cache', exist_ok=True)
    command = [sys.executable, f'{args.inception}/injector/SCRIPT_inject_pulsars.py', '--signal', args.plan, '--fb', source,
               '--output', 'inception', '--ephem', args.ephem, '--ncpu', args.threads, '--offline', '--cache', 'cache']
    if args.noise:
        command += ['--generate_fb', args.noise]
    subprocess.run(command, check=True)

    os.replace(glob.glob('inception/*.fil')[0], args.output)
    if source == 'joined.fil':
        os.remove(source)
    report = glob.glob('inception/report_*.json')[0]
    os.replace(report, 'inception_report.json')

    header = read_header(args.output)
    middle = header['tstart'] + 0.5 * header['nsamples'] * header['tsamp'] / 86400
    pulsars = []
    for path in sorted(glob.glob('inception/*.candfile')):
        name = os.path.splitext(os.path.basename(path))[0]
        pulsars.append({'id': name, 'epoch': middle, **read_candfile(path)})
    with open('injected.json', 'w') as f:
        json.dump(pulsars, f, indent=2)


if __name__ == '__main__':
    main()
