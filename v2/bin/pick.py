#!/usr/bin/env python3
"""Keep one of each group of similar candidates that one search found at several DMs or in several files.

Follows the rule of CandyPicker (erc-compact/CandyPicker), which v1 uses: going from the strongest candidate
down, a candidate with at least two weaker relatives hides all of them. Relatives have the same period, or a
multiple of it, once the difference in acceleration is allowed for. Unlike CandyPicker, this keeps every
field of the candidates at full precision, and dm_tolerance has an effect.
"""
import argparse
import sys
import xml.etree.ElementTree as ET

import numpy as np

import candidates as candidate_file

SPEED_OF_LIGHT = 299792458.0


def hidden(found, period_tolerance, dm_tolerance, duration):
    """Return the positions of the candidates to leave out. 'found' is sorted by falling S/N."""
    period, dm, acc = (np.array([c[field] for c in found], float) for field in ('period', 'dm', 'acc'))
    leave_out = np.zeros(len(found), bool)
    for i in range(len(found) - 1):
        others = slice(i + 1, None)
        corrected = period[others] / (1 - (acc[others] - acc[i]) * duration / SPEED_OF_LIGHT)
        low, high = np.minimum(period[i], corrected), np.maximum(period[i], corrected)
        related = (np.abs(dm[others] - dm[i]) <= dm_tolerance) & (
            (np.fmod(high, low) <= period_tolerance) | (high - low <= period_tolerance))
        if related.sum() > 1:
            leave_out[others] |= related
    return set(np.flatnonzero(leave_out))


def split(source, picked, rejected, rejected_ids):
    """Copy a candidate file twice: without the rejected candidates, and with only those. Return how many were picked."""
    counts = []
    for destination, keep in ((picked, lambda c: c not in rejected_ids), (rejected, lambda c: c in rejected_ids)):
        tree = ET.parse(source)
        parent = tree.getroot().find('candidates')
        for element in parent.findall('candidate'):
            if not keep(element.findtext(candidate_file.UUID)):
                parent.remove(element)
        tree.write(destination, encoding='utf-8', xml_declaration=True)
        counts.append(len(parent.findall('candidate')))
    return counts[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', help='candidates.xml files of one search and segment')
    parser.add_argument('--names', nargs='+', required=True, help='a name for the output of each file')
    parser.add_argument('--period_tolerance', type=float, required=True, help='s')
    parser.add_argument('--dm_tolerance', type=float, required=True)
    args = parser.parse_args()
    found, durations = [], set()
    for path in args.files:
        header, search, segment, candidates = candidate_file.read(path)
        durations.add((max(int(search['size']), int(segment['segment_nsamples'])), float(header['tsamp'])))
        found += candidates
    if len(durations) > 1:
        raise SystemExit(f'Cannot compare candidates of data with different lengths: {sorted(durations)}')
    size, tsamp = durations.pop()
    found.sort(key=lambda c: -c['snr'])
    rejected_ids = {found[i][candidate_file.UUID] for i in hidden(found, args.period_tolerance, args.dm_tolerance, size * tsamp)}
    kept = []       # how many are left in each file
    for path, name in zip(args.files, args.names):
        kept.append(split(path, f'{name}_picked.xml', f'{name}_rejected.xml', rejected_ids))
    print(f'Kept {len(found) - len(rejected_ids)} of {len(found)} candidates', file=sys.stderr)
    print(*kept)


if __name__ == '__main__':
    main()
