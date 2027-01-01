#!/usr/bin/env python3
"""Make a small test filterbank: noise plus, optionally, pulsars with constant acceleration or jerk.

    make_filterbank.py test.fil --pulsar period=0.025,dm=10,acc=20,amp=0.3 --pulsar period=1.3,dm=12,amp=0.4
"""
import argparse
import struct

import numpy as np

DISPERSION = 4148.808      # s MHz^2 / (pc cm^-3)
SPEED_OF_LIGHT = 299792458.0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('output')
    parser.add_argument('--pulsar', action='append', default=[], help='period (s, mid-observation), dm, acc, jerk, amp, width')
    parser.add_argument('--tobs', type=float, default=600)
    parser.add_argument('--tsamp', type=float, default=256e-6)
    parser.add_argument('--nchans', type=int, default=128)
    parser.add_argument('--top', type=float, default=1088.0)
    parser.add_argument('--bandwidth', type=float, default=544.0)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()

    foff = -args.bandwidth / args.nchans
    freqs = args.top + foff * (np.arange(args.nchans) + 0.5)
    pulsars = [{k: float(v) for k, v in (item.split('=') for item in text.split(','))} for text in args.pulsar]
    rng = np.random.default_rng(args.seed)

    def text(value):
        return struct.pack('i', len(value)) + value.encode()

    header = text('HEADER_START') + text('source_name') + text('FAKE')
    for key, kind, value in [('telescope_id', 'i', 64), ('machine_id', 'i', 0), ('data_type', 'i', 1),
                             ('nchans', 'i', args.nchans), ('nbits', 'i', 8), ('nifs', 'i', 1), ('nbeams', 'i', 1),
                             ('ibeam', 'i', 1), ('tstart', 'd', 60000.123456789), ('tsamp', 'd', args.tsamp),
                             ('fch1', 'd', freqs[0]), ('foff', 'd', foff), ('src_raj', 'd', 51406.7),
                             ('src_dej', 'd', -400248.9)]:
        header += text(key) + struct.pack(kind, value)

    nsamples = int(args.tobs / args.tsamp)
    with open(args.output, 'wb') as f:
        f.write(header + text('HEADER_END'))
        for start in range(0, nsamples, 65536):
            count = min(65536, nsamples - start)
            block = rng.normal(128, 6, (count, args.nchans)).astype(np.float32)
            middle = (start + np.arange(count) - nsamples / 2) * args.tsamp
            for p in pulsars:
                t = middle[:, None] - DISPERSION * p['dm'] * freqs ** -2.0
                travel = p.get('acc', 0) * t ** 2 / 2 + p.get('jerk', 0) * t ** 3 / 6
                phase = (t - travel / SPEED_OF_LIGHT) / p['period']
                distance = (phase + 0.5) % 1 - 0.5
                block += 6 * p['amp'] * np.exp(-0.5 * (distance / p.get('width', 0.03)) ** 2)
            f.write(np.clip(np.rint(block), 0, 255).astype(np.uint8).tobytes())


if __name__ == '__main__':
    main()
