#!/usr/bin/env python3
"""List, for each injected pulsar, the strongest candidate of one search that matches it.

A candidate matches when its spin frequency at the reference epoch agrees with the pulsar's, or with a
simple harmonic of it, and its DM is close enough to detect the pulsar.
"""
import argparse
import csv
import json

import numpy as np

import candidates as candidate_file
from sigproc_header import frequency_range

SPEED_OF_LIGHT = 299792458.0
DISPERSION = 4148.808      # s MHz^2 / (pc cm^-3)
# candidate frequency / pulsar frequency, the most likely first
HARMONICS = [(1, 1)] + [(n, 1) for n in range(2, 17)] + [(1, n) for n in range(2, 9)] + [(3, 2), (2, 3), (4, 3), (3, 4)]
COLUMNS = ['beam', 'search', 'segment', 'dm_range', 'pulsar', 'injected_snr', 'period_ms', 'dm', 'acc', 'jerk', 'found',
           'found_snr', 'harmonic', 'found_period_ms', 'found_dm', 'found_acc', 'found_jerk', 'cand_id_in_file']


def orbital_delay(pulsar, mjd):
    """Return the light travel time across the orbit, in s. T0 and pb are in days, omega in radians."""
    if not pulsar.get('pb'):
        return 0.0
    mean = 2 * np.pi * (mjd - pulsar['t0']) / pulsar['pb']
    ecc, eccentric = pulsar['ecc'], mean
    for _ in range(50):
        eccentric = eccentric - (eccentric - ecc * np.sin(eccentric) - mean) / (1 - ecc * np.cos(eccentric))
    return pulsar['a1'] * (np.sin(pulsar['omega']) * (np.cos(eccentric) - ecc)
                           + np.sqrt(1 - ecc ** 2) * np.cos(pulsar['omega']) * np.sin(eccentric))


def apparent(pulsar, epoch, length):
    """Return the frequency, acceleration and jerk that best describe a pulsar over one segment."""
    offset = np.linspace(-0.5, 0.5, 200) * length
    mjd = epoch + offset / 86400
    t = (epoch - pulsar['epoch']) * 86400 + offset - orbital_delay(pulsar, mjd)
    f0 = pulsar['f0']
    turns = f0 * t - pulsar['acc'] * f0 / SPEED_OF_LIGHT * t ** 2 / 2 + pulsar['f2'] * t ** 3 / 6
    cubic = np.append(np.polynomial.Polynomial.fit(offset, turns, 3).convert().coef, [0, 0, 0])     # numpy drops zeros at the end
    frequency = cubic[1]
    return frequency, -2 * cubic[2] * SPEED_OF_LIGHT / frequency, -6 * cubic[3] * SPEED_OF_LIGHT / frequency


def find(frequency, acc, dm, candidates, length, dm_tolerance):
    """Return (candidate, harmonic) for the strongest match, or None."""
    for candidate in sorted(candidates, key=lambda c: -c['snr']):
        measured = 1 / candidate['period']
        if abs(candidate['dm'] - dm) > dm_tolerance(candidate['period']):
            continue
        # A wrong acceleration spreads the signal over many Fourier bins, so allow for that.
        drift = abs(candidate['acc'] - acc) * measured * length ** 2 / SPEED_OF_LIGHT
        tolerance = (2 + min(drift / 2, 20)) / length
        if candidate.get('pb'):
            # A slightly wrong orbit shifts the frequency, by less than the orbital velocity.
            tolerance = 2 / length + measured * 2 * np.pi * candidate['a1'] / (candidate['pb'] * 86400)
        for up, down in HARMONICS:
            if abs(measured - frequency * up / down) <= tolerance:
                return candidate, f'{up}/{down}'
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidates', required=True)
    parser.add_argument('--injected', required=True)
    parser.add_argument('--job', required=True, help='JSON file with the search job')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    with open(args.injected) as f:
        pulsars = json.load(f)
    with open(args.job) as f:
        job = json.load(f)

    header, _, segment, candidates = candidate_file.read(args.candidates)
    length = int(segment['segment_nsamples']) * float(header['tsamp'])
    dms = job['search']['dms']
    low, high = frequency_range({'fch1': float(header['fch1']), 'foff': float(header['foff']), 'nchans': int(header['nchans'])})
    smearing = DISPERSION * (low ** -2 - high ** -2)      # s per unit of DM error
    steps = 2 * (dms[1] - dms[0]) if len(dms) > 1 else 0.1

    with open(args.output, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator='\n')
        writer.writeheader()
        for pulsar in pulsars:
            if not dms[0] - steps <= pulsar['dm'] <= dms[-1] + steps:
                continue        # another dm_plan row covers it
            if job['search'].get('keplerian_template_bank'):
                frequency, acc, jerk = pulsar['f0'], 0, 0       # a template bank reports the pulsar's own period
            else:
                frequency, acc, jerk = apparent(pulsar, float(segment['segment_pepoch']), length)
            match = find(frequency, acc, pulsar['dm'], candidates, length, lambda period: max(steps, 0.5 * period / smearing))
            row = {'beam': job['beam_key'], 'search': job['search']['name'], 'segment': job['segment'],
                   'dm_range': f'{dms[0]:g}-{dms[-1]:g}', 'pulsar': pulsar['id'], 'injected_snr': pulsar['snr'],
                   'period_ms': f'{1000 / frequency:.8f}', 'dm': f"{pulsar['dm']:.4f}", 'acc': f'{acc:.4f}',
                   'jerk': f'{jerk:.6f}', 'found': 'yes' if match else 'no'}
            if match:
                found, harmonic = match
                row.update(found_snr=round(found['snr'], 2), harmonic=harmonic, found_dm=found['dm'], found_acc=found['acc'],
                           found_period_ms=f"{1000 * found['period']:.8f}", found_jerk=found['jerk'],
                           cand_id_in_file=found['cand_id_in_file'])
            writer.writerow(row)


if __name__ == '__main__':
    main()
