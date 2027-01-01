#!/usr/bin/env python3
"""Read a SIGPROC filterbank header. As a script, print it as shell variables."""
import datetime
import os
import struct
import sys

INTS = {'machine_id', 'telescope_id', 'data_type', 'nchans', 'nbits', 'nifs', 'scan_number', 'barycentric',
        'pulsarcentric', 'nbeams', 'ibeam', 'nsamples', 'nbins'}
DOUBLES = {'tstart', 'tsamp', 'fch1', 'foff', 'refdm', 'az_start', 'za_start', 'src_raj', 'src_dej', 'period'}
STRINGS = {'source_name', 'rawdatafile'}


def read_header(path):
    """Return the header as a dictionary, with nsamples worked out from the file size."""
    with open(path, 'rb') as f:
        def string():
            length = struct.unpack('i', f.read(4))[0]
            if not 0 < length < 256:
                raise ValueError(f'{path} is not a SIGPROC filterbank')
            return f.read(length).decode()

        if string() != 'HEADER_START':
            raise ValueError(f'{path} is not a SIGPROC filterbank')
        header = {}
        while (key := string()) != 'HEADER_END':
            if key in INTS:
                header[key] = struct.unpack('i', f.read(4))[0]
            elif key in DOUBLES:
                header[key] = struct.unpack('d', f.read(8))[0]
            elif key in STRINGS:
                header[key] = string()
            elif key == 'signed':
                header[key] = struct.unpack('b', f.read(1))[0]
            else:
                raise ValueError(f'{path}: unknown header keyword {key!r}')
        data_start = f.tell()

    bits_per_sample = header['nchans'] * header['nbits'] * header.get('nifs', 1)
    header['nsamples'] = (os.path.getsize(path) - data_start) * 8 // bits_per_sample
    return header


def frequency_range(header):
    """Return the lowest and highest frequency of the band in MHz, channel edges included."""
    edge = header['fch1'] - 0.5 * header['foff']
    other = edge + header['foff'] * header['nchans']
    return min(edge, other), max(edge, other)


def mjd_to_utc(mjd):
    """Return an MJD as YYYY-MM-DD-hh:mm:ss, dropping the fraction of a second as v1 does."""
    utc = datetime.datetime(1858, 11, 17) + datetime.timedelta(days=mjd)
    return utc.strftime('%Y-%m-%d-%H:%M:%S')


if __name__ == '__main__':
    header = read_header(sys.argv[1])
    low, high = frequency_range(header)
    print(f"tsamp={header['tsamp']!r}\ntobs={header['tsamp'] * header['nsamples']!r}\n"
          f"nsamples={header['nsamples']}\nfreq_start_mhz={low}\nfreq_end_mhz={high}\n"
          f"tstart={header['tstart']!r}\ntstart_utc={mjd_to_utc(header['tstart'])}\n"
          f"nchans={header['nchans']}\nnbits={header['nbits']}")
