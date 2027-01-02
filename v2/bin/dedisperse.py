#!/usr/bin/env python3
"""Dedisperse one piece of a filterbank with PRESTO's prepsubband, for the searches that need time series.

As a script, write all DMs to a directory, with details of the piece in piece.json.

Only the standard library is used, because the PRESTO images have little else.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

from sigproc_header import read_header


def run(*command, log):
    with open(log, 'a') as f:
        status = subprocess.run([str(c) for c in command], stdout=f, stderr=subprocess.STDOUT).returncode
        if status:
            f.flush()
            with open(log) as lines:
                sys.stderr.write(''.join(lines.readlines()[-20:]))
            raise RuntimeError(f"{' '.join(map(str, command))} failed (exit status {status})")


def fast_length(n):
    """Return the largest even length up to n with no prime factor above 7, which FFTs handle well."""
    best, sevens = 2, 1
    while sevens <= n:
        fives = sevens
        while fives <= n:
            threes = fives
            while threes <= n:
                twos = threes * 2 ** ((n // threes).bit_length() - 1)
                if twos % 2 == 0:
                    best = max(best, twos)
                threes *= 3
            fives *= 5
        sevens *= 7
    return best


def subbands(nchans, wanted=None):
    """Return the number of subbands: as asked, or the largest divisor of nchans up to 256."""
    if wanted:
        return wanted
    return next(n for n in range(min(nchans, 256), 0, -1) if nchans % n == 0)


class Piece:
    """The samples to search. The end is trimmed by up to about 1% to a length that is quick to transform."""

    def __init__(self, filterbank, header, settings):
        self.filterbank, self.header, self.settings = filterbank, header, settings
        self.start, self.down = settings['start_sample'], settings['downsample']
        self.length = fast_length(min(settings['nsamples'], header['nsamples'] - self.start) // self.down)
        self.duration = self.length * self.down * header['tsamp']

    def segment(self):
        middle = self.header['tstart'] + (self.start * self.header['tsamp'] + self.duration / 2) / 86400
        return {'segment_start_sample': self.start, 'segment_nsamples': self.length * self.down, 'segment_pepoch': repr(middle)}

    def dedisperse(self, directory, threads):
        """Write topocentric time series, a few DMs at a time. Yields those DMs and their file names without .dat."""
        dms, nsub = self.settings['dms'], subbands(self.header['nchans'], self.settings['nsub'])
        step = dms[1] - dms[0] if len(dms) > 1 else 1
        decimals = max(2, *(len(f'{dm:.6f}'.rstrip('0').split('.')[1]) for dm in dms))
        mask = ['-mask', self.settings['mask']] if self.settings['mask'] else []
        shutil.rmtree(directory, ignore_errors=True)
        os.makedirs(directory)
        # With this few DMs per call, the smearing inside each subband stays below that of the DM step.
        chunk = max(1, nsub // 2)
        for first in range(0, len(dms), chunk):
            part = dms[first:first + chunk]
            run('prepsubband', '-nobary', '-ncpus', threads, '-nsub', nsub, '-lodm', part[0], '-dmstep', f'{step:.6f}',
                '-numdms', len(part), '-dmprec', decimals, '-downsamp', self.down, '-offset', self.start,
                '-numout', self.length, *mask, '-o', f'{directory}/s', self.filterbank, log='prepsubband.log')
            yield part, [f'{directory}/s_DM{dm:.{decimals}f}' for dm in part]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--filterbank', required=True)
    parser.add_argument('--settings', required=True, help='JSON file with the search settings')
    parser.add_argument('--threads', type=int, default=1)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    with open(args.settings) as f:
        piece = Piece(args.filterbank, read_header(args.filterbank), json.load(f))
    for part, _ in piece.dedisperse(args.output, args.threads):
        print(f'Dedispersed DM {part[0]} to {part[-1]}')
    with open(f'{args.output}/piece.json', 'w') as f:
        json.dump({'length': piece.length, 'segment': piece.segment()}, f)


if __name__ == '__main__':
    main()
