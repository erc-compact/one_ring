#!/usr/bin/env python3
"""Fold the selected candidates of one search with PulsarX (psrfold_fil2)."""
import argparse
import csv
import glob
import json
import os
import re
import shlex
import subprocess
import sys

import candidates as candidate_file

SPEED_OF_LIGHT = 299792458.0


def select(candidates, settings):
    """Return the candidates to fold, strongest first.

    Each block in 'select' is a set of ranges that must all hold; a candidate is kept if any block
    accepts it. 'max_candidates' limits the total.
    """
    def accepted(candidate, block):
        return all(low <= candidate[field] <= high for field, (low, high) in block.items())

    blocks = settings['select'] or [{'snr': [settings['min_snr'], float('inf')]}]
    chosen = [c for c in candidates if any(accepted(c, block) for block in blocks)]
    chosen.sort(key=lambda c: -c['snr'])
    return chosen[:settings['max_candidates']]


def write_candfile(path, chosen):
    """Write PulsarX's candidate list. Frequencies are for the reference epoch of the search."""
    binary = any(c['pb'] > 0 for c in chosen)
    with open(path, 'w') as f:
        f.write('#id DM accel F0 F1 F2 ' + ('PB A1 T0 OM ECC ' if binary else '') + 'S/N\n')
        for i, c in enumerate(chosen):
            f0 = 1 / c['period']
            f2 = -c['jerk'] * f0 / SPEED_OF_LIGHT
            row = [i, c['dm'], c['acc'], repr(f0), 0, repr(f2)]
            if binary:
                row += [c['pb'], c['a1'], repr(c['t0']), c['omega'], c['ecc']]
            f.write(' '.join(map(str, row + [c['snr']])) + '\n')


SHORT = 'psr'      # PulsarX cuts plot names at 90 characters, so files get their full name afterwards


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidates', required=True)
    parser.add_argument('--filterbank', required=True)
    parser.add_argument('--settings', required=True, help='JSON file with the fold settings')
    parser.add_argument('--threads', type=int, default=1)
    parser.add_argument('--beam_name', required=True)
    parser.add_argument('--rootname', required=True)
    parser.add_argument('--coherent_dm', type=float, default=0.0)
    args = parser.parse_args()

    with open(args.settings) as f:
        settings = json.load(f)
    header, search, segment, candidates = candidate_file.read(args.candidates)
    chosen = select(candidates, settings)
    print(f'Folding {len(chosen)} of {len(candidates)} candidates')

    # The database tools expect p1_old-style columns to come from PulsarX, and the rest from here.
    with open('selected_candidates.csv', 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[*candidate_file.FIELDS, 'cand_id_in_file', candidate_file.UUID])
        writer.writeheader()
        writer.writerows(chosen)
    if not chosen:
        return 0
    write_candfile('pulsarx.candfile', chosen)

    total = int(header['nsamples'])
    start = int(segment['segment_start_sample'])
    length = int(segment['segment_nsamples'])
    # PulsarX crashes with 1 s subintegrations.
    subint = settings['subint_length'] or max(2, length * float(header['tsamp']) / 64)
    if 'ifbf' in args.beam_name:
        beam = '--incoherent'
    else:
        digits = re.search(r'\d+$', args.beam_name)     # PulsarX only takes a number
        beam = f'-i {int(digits.group()) if digits else 1}'
    source = re.sub(r'[^\w+-]', '_', header.get('source_name') or 'unknown')

    command = (f"psrfold_fil2 -v --output_width --{settings['algorithm']} -t {args.threads} --cdm {args.coherent_dm} "
               f"--candfile pulsarx.candfile -n {settings['nsubband']} {settings['nbin_plan']} {beam} "
               f"--template {shlex.quote(settings['template'])} --clfd {settings['clfd_q_value']} -L {subint} "
               f"-f {shlex.quote(args.filterbank)} -o {SHORT} --srcname {source} "
               f"--telescope {settings['telescope']} --pepoch {segment['segment_pepoch']} "
               f"--frac {start / total:.8f} {min(1, (start + length) / total):.8f}")
    if settings['rfi_filter']:
        command += f" --rfi {settings['rfi_filter']}"
    if settings['extra_args']:
        command += f" {settings['extra_args']}"
    print(command, flush=True)
    status = subprocess.run(shlex.split(command)).returncode
    if status:
        return status
    for archive in sorted(glob.glob(f'{SHORT}_*.ar')):
        if not os.path.exists(archive[:-3] + '.png'):
            subprocess.run(['dmffdot', '--telescope', settings['telescope'], '-f', archive], check=True)
    for name in glob.glob(f'{SHORT}_*'):
        os.rename(name, args.rootname + name[len(SHORT):])
    return 0


if __name__ == '__main__':
    sys.exit(main())
