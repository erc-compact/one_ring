#!/usr/bin/env python3
"""Turn the settings of a run into a list of beams and search jobs (plan.json).

All checks happen here, so a mistake stops the run before any search starts. The settings each
engine accepts are listed in ENGINES; adding an engine means adding an entry there and a module.
"""
import argparse
import csv
import glob
import json
import math
import os
import re
import struct
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import candidates
import records
from sigproc_header import frequency_range, mjd_to_utc, read_header

REQUIRED = object()

# Settings of a run and their defaults. Everything here can be set in the YAML file.
RUN = {
    'beams': REQUIRED, 'dm_plan': REQUIRED, 'searches': REQUIRED,
    'output_dir': 'results', 'database': False, 'database_env': None, 'project': 'COMPACT', 'pipeline_name': 'one_ring_v2',
    'telescope': 'meerkat', 'inject': None, 'clean': {}, 'fold': {},
    'keep_filterbank': False, 'keep_archives': False, 'candyjar': None, 'mounts': [],
    'images': None, 'hardware': None, 'inception': None,      # set by the profile
    'check': False,                        # set by 'one_ring check'
}
INJECT = {'plan': None, 'pulsars': None, 'common': {}, 'copies': 1, 'seed': 1, 'originals': False, 'noise': None,
          'ephem': 'builtin'}
CLEAN = {
    'rfi_filter': 'kadaneF 8 4 zdot', 'time_decimation_factor': 1, 'freq_decimation_factor': 1,
    'nbits': 8, 'mean': 128, 'std': 6, 'extra_args': None,
}
FOLD = {
    'min_snr': 8.5, 'max_candidates': 100, 'select': [], 'avoid': None,
    'remove_duplicates': False, 'period_tolerance': 1e-8, 'dm_tolerance': 100.0,
    'template': 'auto', 'algorithm': 'render', 'nbin_plan': '-b 32 --nbinplan 0.01 64', 'nsubband': 64,
    'subint_length': None, 'clfd_q_value': 2.0, 'rfi_filter': None, 'extra_args': None,
    'heuristics': True, 'pics': False, 'pics_models': None,
}
SEARCH = {'name': REQUIRED, 'engine': REQUIRED, 'segments': [1], 'fold': {}}
ENGINES = {
    'peasoup': {
        'acc_start': None, 'acc_end': None, 'accel_tol': None, 'acc_pulse_width': None, 'keplerian_template_bank': None,
        'dm_pulse_width': None, 'min_snr': 8.0, 'nharmonics': 4, 'total_cands_limit': 1000, 'min_freq': 0.1,
        'max_freq': 1100.0, 'ram_limit_gb': 45.0, 'ngpus': 1, 'fft_size': None, 'birdie_list': None, 'chan_mask': None,
        'extra_args': None,
    },
    'presto': {
        'gpu': False, 'acc_max': None, 'jerk_max': None, 'zmax': None, 'wmax': None, 'numharm': 8, 'min_sigma': 4.0,
        'min_freq': 1.0, 'max_freq': None, 'downsample': 1, 'rednoise': False, 'mask': None, 'zaplist': None, 'nsub': None, 'remove_harmonics': True,
        'total_cands_limit': 1000, 'batch_size': 1, 'processes': None, 'extra_args': None,
    },
    'riptide': {
        'period_min': 0.5, 'period_max': 20.0, 'ranges': None, 'min_snr': 7.0, 'median_width': 5.0,
        'downsample': None, 'mask': None, 'nsub': None, 'remove_harmonics': True, 'total_cands_limit': 1000, 'plots': False,
    },
}
# What 'snr' means differs between engines, and so does the level worth folding.
FOLD_ABOVE = {'presto': 6.0, 'riptide': 8.0}

# A value must be of the same kind as its default. These have no default, or a default that says too little.
KINDS = {
    'beams': 'a file name or a list', 'dm_plan': 'a list', 'searches': 'a list', 'database_env': 'text', 'images': 'a block of settings',
    'hardware': 'text', 'name': 'text', 'engine': 'text', 'mean': 'a number', 'std': 'a number',
    'inject': 'a block of settings', 'inception': 'text', 'pulsars': 'a list', 'noise': 'a list', 'plan': 'text',
    'coherent_dm': 'a number', 'start': 'a number', 'end': 'a number', 'step': 'a number',
    'overlap': 'a number', 'start_sample': 'a whole number', 'nsamples': 'a whole number', 'fft_size': 'a whole number',
    'clean': 'a block of settings', 'fold': 'a block of settings', 'subint_length': 'a number',
    'acc_max': 'a number', 'jerk_max': 'a number', 'zmax': 'a whole number', 'wmax': 'a whole number', 'max_freq': 'a number',
    'period_min': 'a number', 'period_max': 'a number', 'bins_min': 'a whole number', 'bins_max': 'a whole number', 'ranges': 'a list',
    'downsample': 'a whole number', 'min_snr': 'a number', 'nsub': 'a whole number', 'processes': 'a whole number',
    'acc_start': 'a number', 'acc_end': 'a number', 'accel_tol': 'a number', 'acc_pulse_width': 'a number', 'dm_pulse_width': 'a number',
}
MAY_BE_ZERO = {'zmax', 'wmax', 'acc_max', 'jerk_max', 'seed', 'start', 'end', 'coherent_dm', 'start_sample', 'overlap', 'period_tolerance', 'dm_tolerance', 'min_snr', 'min_freq', 'mean', 'clfd_q_value'}
MAY_BE_NEGATIVE = {'acc_start', 'acc_end'}


class SettingsError(Exception):
    pass


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


CHECKS = {
    'text': lambda v: isinstance(v, str), 'a list': lambda v: isinstance(v, list) and len(v) > 0,
    'true or false': lambda v: isinstance(v, bool), 'a number': is_number,
    'a whole number': lambda v: is_number(v) and v == int(v), 'a block of settings': lambda v: isinstance(v, dict),
    'a file name or a list': lambda v: isinstance(v, (str, list)) and len(v) > 0,
}


def check_value(name, value, default, where):
    """Raise an error that explains what is wrong with a value, if anything is. cut() checks segments."""
    if value is None or value == default or name == 'segments' or (value is False and name in ('clean', 'fold')):
        return
    by_type = {bool: 'true or false', int: 'a whole number', float: 'a number', list: 'a list', dict: 'a block of settings'}
    kind = KINDS.get(name) or by_type.get(type(default), 'text')
    if not CHECKS[kind](value):
        hint = '. Write it like 1.0e-8 or 1.0e+6' if 'number' in kind and re.fullmatch(r'[\d.]+[eE][+-]?\d+', str(value)) else ''
        raise SettingsError(f'{where}: {name} must be {kind}, not {json.dumps(value)}{hint}')
    if 'number' in kind and name not in MAY_BE_NEGATIVE and (value < 0 or (value == 0 and name not in MAY_BE_ZERO)):
        raise SettingsError(f"{where}: {name} must {'not be negative' if name in MAY_BE_ZERO else 'be above 0'}, not {value}")


def fill(given, allowed, where):
    """Check a block of settings against the allowed ones and fill in the defaults."""
    given = {} if given is None else given
    if not isinstance(given, dict):
        raise SettingsError(f'{where} must be a list of "setting: value" lines')
    unknown = sorted(set(given) - set(allowed))
    if unknown:
        raise SettingsError(f'{where}: unknown setting {", ".join(unknown)}. Allowed: {", ".join(sorted(allowed))}')
    missing = [key for key, default in allowed.items() if default is REQUIRED and given.get(key) is None]
    if missing:
        raise SettingsError(f'{where}: please set {", ".join(missing)}')
    for key, value in given.items():
        check_value(key, value, allowed[key], where)
    return {key: given.get(key, None if default is REQUIRED else default) for key, default in allowed.items()}


def safe(text):
    """Make a string usable as a file name."""
    return re.sub(r'[^\w.+-]', '_', str(text)).strip('_')


def read_headers(paths):
    """Return {file: header}. A COMPACT search has tens of thousands of files, so many are read at once."""
    def read(path):
        try:
            return read_header(path)
        except (ValueError, KeyError, OSError, struct.error) as error:
            return error

    paths = list(dict.fromkeys(paths))
    with ThreadPoolExecutor(32) as pool:
        headers = dict(zip(paths, pool.map(read, paths)))
    damaged = [path for path, header in headers.items() if not isinstance(header, dict)]
    if damaged:
        more = f'\n  and {len(damaged) - 20} more' if len(damaged) > 20 else ''
        raise SettingsError(f'beams: {len(damaged)} of {len(paths)} files cannot be read as a SIGPROC filterbank:\n  '
                            + '\n  '.join(damaged[:20]) + more)
    return headers


def list_beams(setting, find):
    """Return one dictionary per beam, from a CSV file or from a list of filterbanks."""
    if isinstance(setting, str) and setting.endswith('.csv'):
        with open(find(setting), newline='') as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            for column in ('target', 'beam_name', 'utc_start', 'filenames'):
                if not row.get(column):
                    raise SettingsError(f'{setting}: every row needs a value in the column {column}')
            row['files'] = []
            for pattern in row['filenames'].split():
                matches = sorted(glob.glob(find(pattern, must_exist=False)))
                if not matches:
                    raise SettingsError(f"beams: {setting}: no file matches {pattern} ({row['beam_name']})")
                row['files'] += matches
            # Files are searched under the subband DM when there is one, as in v1.
            row['coherent_dm'] = float(row.get('subband_dm') or row.get('coherent_dm') or 0)
        return rows

    patterns = [setting] if isinstance(setting, str) else setting
    files = []
    for pattern in patterns:
        matches = sorted(glob.glob(find(pattern, must_exist=False)))
        if not matches:
            raise SettingsError(f'beams: no file matches {pattern}')
        files += matches
    beams = []
    for path, header in read_headers(files).items():
        name = os.path.splitext(os.path.basename(path))[0]
        beams.append({'target': header.get('source_name') or 'unknown', 'beam_name': name, 'filstr': name,
                      'utc_start': mjd_to_utc(header['tstart']), 'files': [path], 'coherent_dm': 0.0})
    return beams


def describe(headers):
    """Return what the search needs to know about one observation, joining its files in time."""
    first = headers[0]
    low, high = frequency_range(first)
    return {'tsamp': first['tsamp'], 'nsamples': sum(h['nsamples'] for h in headers), 'tstart': first['tstart'],
            'nchans': first['nchans'], 'nbits': first['nbits'], 'freq_low': low, 'freq_high': high}


def dm_trials(row):
    """Return the DMs of one dm_plan row, including its end."""
    count = int(round((row['end'] - row['start']) / row['step'], 6)) + 1
    if count < 1 or row['step'] <= 0:
        raise SettingsError(f'dm_plan: end must not be below start, and step must be above 0: {row}')
    return [round(row['start'] + i * row['step'], 6) for i in range(count)]


def cut(segments, nsamples=None):
    """Return the pieces of an observation to search, as (name, first sample, number of samples).

    A number n gives n equal pieces. {name, start_sample, nsamples} gives one exact piece. {nsamples, overlap}
    gives pieces of one length that cover everything; the last one ends where the data end. With nsamples
    None, this only checks the settings.
    """
    pieces = []
    for segment in segments if isinstance(segments, list) else [segments]:
        if isinstance(segment, dict) and 'start_sample' not in segment:
            chunk = fill(segment, {'name': 'chunk', 'nsamples': REQUIRED, 'overlap': 0.0}, 'segments')
            if chunk['overlap'] > 0.95:
                raise SettingsError('segments: overlap is a fraction of the length, from 0 to 0.95')
            if nsamples:
                length = min(int(chunk['nsamples']), nsamples)
                step = max(1, round(length * (1 - chunk['overlap'])))
                starts = [*range(0, nsamples - length, step), nsamples - length]
                pieces += [(f"{safe(chunk['name'])}{i}of{len(starts)}", start, length) for i, start in enumerate(starts, 1)]
        elif isinstance(segment, dict):
            exact = fill(segment, {'name': REQUIRED, 'start_sample': REQUIRED, 'nsamples': REQUIRED}, 'segments')
            if nsamples and exact['start_sample'] >= nsamples:
                raise SettingsError(f"segments: {exact['name']} starts after the end of the data")
            pieces.append((safe(exact['name']), int(exact['start_sample']), int(exact['nsamples'])))
        elif isinstance(segment, int) and not isinstance(segment, bool) and segment > 0:
            length = (nsamples or 0) // segment
            pieces += [('full' if segment == 1 else f'{i + 1}of{segment}', i * length, length) for i in range(segment)]
        else:
            raise SettingsError(f'segments: expected a number of pieces or an exact piece, not {segment!r}')
    if len({name for name, _, _ in pieces}) < len(pieces):
        raise SettingsError('segments: two pieces have the same name. Give each block its own name')
    return pieces


def injection_plan(inject, find):
    """Return the INCEPTION plan of a run, without its seed. File names inside it are made absolute."""
    if (inject['plan'] is None) == (inject['pulsars'] is None):
        raise SettingsError('inject: set either plan, an INCEPTION plan file, or pulsars, a list of them')
    if inject['plan']:
        with open(find(inject['plan'])) as f:
            plan = json.load(f)
    else:
        plan = {'psr_global': inject['common'], 'pulsars': inject['pulsars']}
    if not plan.get('pulsars') or any('ID' not in p or not ('SNR' in p or 'SNR' in plan['psr_global']) for p in plan['pulsars']):
        raise SettingsError('inject: every pulsar needs an ID and an SNR')

    def absolute(value):
        if isinstance(value, dict):
            return {k: absolute(v) for k, v in value.items()}
        if isinstance(value, list):
            return [absolute(v) for v in value]
        is_file = isinstance(value, str) and value.endswith(('.npy', '.par', '.polycos', '.txt'))
        return find(value) if is_file else value

    # The usual choices for data that PulsarX and PRESTO will read. The plan can override them.
    shared = {'DM_const': 'historical', 'DM_smear': 'exact', **plan.get('psr_global', {})}
    pulsars = [{**p, **({} if 'pint_polycos' in p else {'create_parfile': 'pulsarx'})} for p in plan['pulsars']]
    return absolute({'psr_global': shared, 'pulsars': pulsars})


def with_injections(beams, inject, plan):
    """Replace each beam by its injected copies, each with its own random numbers."""
    for beam in beams:
        if not inject or inject['originals']:
            yield {**beam, 'inject': None}
        for copy in range(1, (inject['copies'] if inject else 0) + 1):
            seed = int(records.fingerprint([inject['seed'], beam['files'], copy])[:8], 16)
            shared = {'cDM': beam['coherent_dm'], **plan['psr_global'], 'injection_id': 'injected', 'global_seed': seed}
            yield {**beam, 'copy': copy, 'inject': {
                'plan': {**plan, 'psr_global': shared}, 'noise': inject['noise'], 'ephem': inject['ephem'],
                'inception': inject['inception'], 'program_id': inject['program_id']}}


def complete_peasoup(search, find, tsamp):
    if search['keplerian_template_bank']:
        search['keplerian_template_bank'] = find(search['keplerian_template_bank'])
    elif search['acc_start'] is None or search['acc_end'] is None:
        raise SettingsError(f"search {search['name']}: set acc_start and acc_end, or keplerian_template_bank")
    elif search['acc_start'] > search['acc_end']:
        raise SettingsError(f"search {search['name']}: acc_start is above acc_end")
    if search['min_freq'] >= search['max_freq']:
        raise SettingsError(f"search {search['name']}: min_freq must be below max_freq")
    if not search['fft_size']:
        search['fft_size'] = 2 ** (search['nsamples'] - 1).bit_length()     # next power of two


def split_bank(search, find):
    """Return one search for each part of a template bank, where its file name is a pattern such as bank_ck*.txt."""
    pattern = str(search.get('keplerian_template_bank') or '')
    if not glob.has_magic(pattern):
        return [search]
    parts = sorted(glob.glob(find(pattern, must_exist=False)))
    if not parts:
        raise SettingsError(f"search {search['name']}: no template bank matches {pattern}")
    return [{**search, 'name': f"{search['name']}_{i}of{len(parts)}", 'keplerian_template_bank': part} for i, part in enumerate(parts, 1)]


LIGHT_SPEED = 299792458.0


def fourier_bins(search, tsamp):
    """Turn acc_max and jerk_max into PRESTO's zmax and wmax for the length of this segment."""
    seconds = search['nsamples'] * tsamp
    # PRESTO's limits, and the steps in which it searches.
    for physical, unit, bins, power, limit, step in (('acc_max', 'm/s2', 'zmax', 2, 1200, 2), ('jerk_max', 'm/s3', 'wmax', 3, 4000, 20)):
        where = f"search {search['name']}, segment of {seconds / 60:.1f} min"
        if search[physical] is not None:
            if search[bins] is not None:
                raise SettingsError(f"search {search['name']}: set {physical} or {bins}, not both")
            if not search['max_freq']:
                raise SettingsError(f"search {search['name']}: {physical} needs max_freq, the highest frequency to search in Hz, harmonics included")
            per_unit = search['max_freq'] * seconds ** power / LIGHT_SPEED
            search[bins] = step * math.ceil(round(search[physical] * per_unit / step, 6))
            if search[bins] > limit:
                raise SettingsError(f"{where}: {physical} {search[physical]:g} {unit} at {search['max_freq']:g} Hz needs {bins} {search[bins]}, and "
                                    f'PRESTO stops at {limit}. The most it can do here is {limit / per_unit:.3g} {unit}. '
                                    f'Use shorter segments, or lower {physical} or max_freq')
        elif search[bins] is not None and search[bins] > limit:
            raise SettingsError(f"search {search['name']}: {bins} must not be above {limit}, PRESTO's limit")
    if search['zmax'] is None:
        search['zmax'] = 200


def describe_presto(search):
    parts = [f"{search[physical]:g} {unit} ({bins} {search[bins]})" if search[physical] is not None else f'{bins} {search[bins]}'
             for physical, unit, bins in (('acc_max', 'm/s2', 'zmax'), ('jerk_max', 'm/s3', 'wmax')) if search[bins] is not None]
    return 'up to ' + ', '.join(parts) + (', GPU' if search['gpu'] else '')


def complete_presto(search, find, tsamp):
    if search['numharm'] not in (1, 2, 4, 8, 16, 32):
        raise SettingsError(f"search {search['name']}: numharm must be 1, 2, 4, 8, 16 or 32")
    if search['max_freq'] and search['min_freq'] >= search['max_freq']:
        raise SettingsError(f"search {search['name']}: min_freq must be below max_freq")
    fourier_bins(search, tsamp)
    for name in ('mask', 'zaplist'):
        if search[name]:
            search[name] = find(search[name])


def complete_riptide(search, find, tsamp):
    if search['mask']:
        search['mask'] = find(search['mask'])
    if not search['ranges']:
        # An FFA needs several pulses. More phase bins for longer periods, as in riptide's example configuration.
        longest = min(search['period_max'], search['nsamples'] * tsamp / 8)
        if search['period_min'] >= longest:
            raise SettingsError(f"search {search['name']}: period_min must be below period_max and below 1/8 of the segment length")
        search['ranges'] = []
        for low, high, bins in ((0, 0.5, 240), (0.5, 2, 480), (2, float('inf'), 960)):
            low, high = max(low, search['period_min']), min(high, longest)
            if low < high:
                bins = min(bins, int(low / tsamp / 1.09))
                search['ranges'].append({'period_min': low, 'period_max': round(high, 6), 'bins_min': bins, 'bins_max': int(bins * 1.085)})
    keys = dict.fromkeys(('period_min', 'period_max', 'bins_min', 'bins_max'), REQUIRED)
    search['ranges'] = [fill(row, keys, f"search {search['name']}, ranges") for row in search['ranges']]
    if any(row['period_min'] >= row['period_max'] or row['bins_min'] > row['bins_max'] for row in search['ranges']):
        raise SettingsError(f"search {search['name']}, ranges: every minimum must be below its maximum")
    finest = min(row['period_min'] / row['bins_max'] for row in search['ranges'])
    if search['ranges'][0]['bins_min'] < 16 or finest < tsamp:
        raise SettingsError(f"search {search['name']}: the data are sampled too slowly for the shortest period")
    if not search['downsample']:
        search['downsample'] = min(128, int(finest / tsamp))        # keeps the time series small


COMPLETE = {'peasoup': complete_peasoup, 'presto': complete_presto, 'riptide': complete_riptide}
# How 'one_ring check' describes the range of a search.
RANGES = {
    'peasoup': lambda s: 'template bank' if s['keplerian_template_bank'] else f"{s['acc_start']:g} to {s['acc_end']:g} m/s2",
    'presto': describe_presto,
    'riptide': lambda s: f"periods {s['ranges'][0]['period_min']:g} to {s['ranges'][-1]['period_max']:g} s",
}


def make_plan(settings, output_dir, launch_dir, repo_dir, commit=''):
    run = fill(settings, RUN, 'Settings')

    def find(path, must_exist=True):
        path = os.path.join(launch_dir, os.path.expanduser(str(path)))
        if must_exist and not os.path.exists(path):
            raise SettingsError(f'No such file: {path}. If it exists, add its directory to "mounts"')
        return os.path.realpath(path)

    # Check every setting first, then look at the data.
    clean = None if run['clean'] is False else dict(fill(run['clean'], CLEAN, 'clean'), telescope=run['telescope'])
    inject = injection = None
    if run['inject']:
        inject = fill(run['inject'], INJECT, 'inject')
        if not run['inception']:
            raise SettingsError('inject needs "inception", the directory with a copy of github.com/erc-compact/inception')
        inject['inception'] = find(run['inception'])
        injection = injection_plan(inject, find)
    fill({} if run['fold'] is False else run['fold'], FOLD, 'fold')
    searches = []
    for number, given in enumerate(run['searches'], 1):
        if not isinstance(given, dict):
            raise SettingsError(f'searches, number {number}: expected settings such as {{name: ..., engine: ...}}, not {json.dumps(given)}')
        where = f"searches, {given.get('name') or f'number {number}'}"
        if given.get('engine') not in ENGINES:
            raise SettingsError(f"{where}: engine must be one of {', '.join(ENGINES)}, not {given.get('engine')}")
        search = fill(given, {**SEARCH, **ENGINES[given['engine']]}, where)
        if False in (run['fold'], search['fold']):
            search['fold'] = None
        else:
            allowed = {**FOLD, 'min_snr': FOLD_ABOVE.get(search['engine'], FOLD['min_snr'])}
            search['fold'] = fill({**(run['fold'] or {}), **(search['fold'] or {})}, allowed, f'{where}, fold')
        search['name'] = safe(search['name'])
        searches += split_bank(search, find)
    if len({s['name'] for s in searches}) < len(searches):
        raise SettingsError('searches: every search needs its own name')
    dm_plan = [fill(row, {'coherent_dm': None, 'start': REQUIRED, 'end': REQUIRED, 'step': REQUIRED}, 'dm_plan')
               for row in run['dm_plan']]
    for row in dm_plan:
        dm_trials(row)
    for search in searches:
        cut(search['segments'])
        if search['fold']:
            check_fold(search['fold'], f"searches, {search['name']}, fold")

    if run['database']:
        if not run['database_env']:
            raise SettingsError('database: true needs database_env, a file with DB_HOST, DB_PORT, DB_USERNAME, DB_PASSWORD and DB_NAME')
        find(run['database_env'])
    if run['candyjar']:
        find(run['candyjar'])
    book = records.open_book(run, find)
    plan = {'pipeline_id': book.pipeline(run['pipeline_name'], repo_dir, commit), 'beams': [], 'jobs': []}
    if clean:
        clean['program_id'] = book.program('filtool', clean, 'pulsarx')
    if inject:
        inject['program_id'] = book.program('inception', {
            'plan': injection, 'seed': inject['seed'], 'noise': inject['noise'], 'ephem': inject['ephem']}, 'inception')

    beams = list_beams(run['beams'], find)
    headers = read_headers(path for beam in beams for path in beam['files'])
    for beam in with_injections(beams, inject, injection):
        data = describe([headers[path] for path in beam['files']])
        name = safe(beam.get('filstr') or f"{beam['beam_name']}_cdm{beam['coherent_dm']:g}")
        if beam['inject']:
            if not all(path.endswith('.fil') for path in beam['files']):
                raise SettingsError(f'{name}: INCEPTION can only inject into SIGPROC filterbanks (.fil)')
            name += f"_inj{beam['copy']}"
        key = safe(f"{beam['target']}_{name}")
        if any(b['key'] == key for b in plan['beams']):
            raise SettingsError(f'beams: two beams would both be called {key}. Give them different filstr values')
        if not clean and not beam['inject'] and len(beam['files']) > 1:
            raise SettingsError(f'{key}: "clean: false" needs one file per beam, because cleaning joins the files')
        ids = book.beam(beam, data)
        plan['beams'].append({
            'key': key, 'target': safe(beam['target']), 'beam_name': beam['beam_name'], 'utc_start': beam['utc_start'],
            'coherent_dm': beam['coherent_dm'], 'files': beam['files'], 'inject': beam['inject'], 'clean': clean,
            'copy': f"inj{beam['copy']}" if beam['inject'] else 'original',
            'dir': os.path.join(output_dir, safe(beam['target']), beam['utc_start'], name),
            'pipeline_id': plan['pipeline_id'], **ids})

        # What the data look like once cleaned.
        if clean:
            data['nsamples'] //= clean['time_decimation_factor']
            data['tsamp'] *= clean['time_decimation_factor']
        rows = [row for row in dm_plan if row['coherent_dm'] is None or float(row['coherent_dm']) == beam['coherent_dm']]
        if not rows:
            raise SettingsError(f"dm_plan: no row for {key}, which has coherent DM {beam['coherent_dm']:g}")
        for row in rows:
            for search in searches:
                for segment, start, length in cut(search['segments'], data['nsamples']):
                    plan['jobs'].append(make_job(plan['beams'][-1], data, row, search, segment, start, length,
                                                 run, find, repo_dir, book))
    # Duplicates are looked for among all jobs of one beam, search and segment, whatever their DMs.
    groups = Counter(job['group'] for job in plan['jobs'])
    for job in plan['jobs']:
        job['group_size'] = groups[job['group']]
    book.finish(output_dir, searches, find)
    return plan


def check_fold(fold, where):
    for block in fold['select']:
        for field, limits in block.items() if isinstance(block, dict) else [(block, None)]:
            if field == 'max_candidates':
                check_value(field, limits, 0, f'{where}, select')
                continue
            if field not in candidates.FIELDS or not isinstance(limits, list) or len(limits) != 2 or not all(map(is_number, limits)):
                raise SettingsError(f'{where}: each line of select needs ranges such as {{period: [0.001, 0.02], snr: [8, 1000]}}. '
                                    f'It can use max_candidates and {", ".join(candidates.FIELDS)}')
    if fold['pics'] and not fold['pics_models']:
        raise SettingsError(f'{where}: pics needs pics_models, the directory with the trained models')


def check_avoid(path):
    """Check the list of periods not to fold."""
    columns = ('period_ms', 'period_tolerance_ms', 'dm', 'dm_tolerance')
    with open(path, newline='') as f:
        for line, row in enumerate(csv.DictReader(f), 2):
            row = {(k or '').strip(): v for k, v in row.items()}
            try:
                [float(row[column]) for column in columns]
            except (KeyError, TypeError, ValueError):
                raise SettingsError(f'fold, avoid: {path}, line {line}: expected numbers in the columns {", ".join(columns)}')


def summary(plan):
    """Describe the jobs of a run in a few lines."""
    lines = [f"{len(plan['beams'])} beam{'s' * (len(plan['beams']) != 1)}, {len(plan['jobs'])} search job{'s' * (len(plan['jobs']) != 1)}"]
    lines += [f"  {beam['key']}  {len(beam['files'])} file{'s' * (len(beam['files']) != 1)}" for beam in plan['beams'][:20]]
    if len(plan['beams']) > 20:
        lines.append(f"  ... and {len(plan['beams']) - 20} more")
    groups = {}
    for job in plan['jobs']:
        s = job['search']
        row = groups.setdefault((s['name'], job['segment']), {'jobs': 0, 'dms': 0, 'search': s, 'seconds': job['seconds'], 'fold': job['fold']})
        row['jobs'] += 1
        row['dms'] += len(s['dms'])
    width = max(14, *(len(name) + 2 for name, _ in groups))
    lines.append(f"\n  {'search':<{width}}{'engine':<10}{'segment':<10}{'length':>10}{'jobs':>7}{'DM trials':>11}  range")
    for (name, segment), row in groups.items():
        s = row['search']
        lines.append(f"  {name:<{width}}{s['engine']:<10}{segment:<10}{row['seconds'] / 60:>6.1f} min{row['jobs']:>7}{row['dms']:>11}"
                     f"  {RANGES[s['engine']](s)}{'' if row['fold'] else ', no folding'}")
    return '\n'.join(lines)


def make_job(beam, data, row, search, segment, start, length, run, find, repo_dir, book):
    settings = {k: v for k, v in search.items() if k not in ('segments', 'fold')}
    settings.update(start_sample=start, nsamples=min(length, data['nsamples'] - start), dms=dm_trials(row))
    COMPLETE[search['engine']](settings, find, data['tsamp'])
    label = os.path.join(f"{search['name']}_{segment}", f"dm_{row['start']:g}_{row['end']:g}")
    job = {'beam_key': beam['key'], 'key': safe(f"{beam['key']}_{label.replace('/', '_')}"), 'engine': search['engine'],
           'group': '/'.join([beam['target'], beam['utc_start'], beam['beam_name'], beam['copy'], search['name'], segment]),
           'segment': segment, 'seconds': round(settings['nsamples'] * data['tsamp'], 1), 'search': settings, 'fold': None,
           'search_dir': os.path.join(beam['dir'], 'search', label), 'fold_dir': os.path.join(beam['dir'], 'fold', label)}
    recorded = {k: v for k, v in settings.items() if k not in ('name', 'engine', 'dms')}
    recorded.update(dm_start=row['start'], dm_end=row['end'], dm_step=row['step'], coherent_dm=beam['coherent_dm'])
    image = 'prestozl' if search.get('gpu') else search['engine']
    job['program_id'] = book.program(search['engine'], recorded, image)

    if search['fold']:
        fold = dict(search['fold'], telescope=run['telescope'])
        if fold['template'] == 'auto':
            band = 'lband' if data['freq_low'] + data['freq_high'] > 2000 else 'UHF'
            fold['template'] = os.path.realpath(f'{repo_dir}/include/fold_templates/meerkat_fold_{band}.template')
        else:
            fold['template'] = find(fold['template'])
        if fold['pics']:
            fold['pics_models'] = find(fold['pics_models'])
            if not any(name.endswith('.pkl') for name in os.listdir(fold['pics_models'])):
                raise SettingsError(f"fold: no .pkl model files in pics_models, {fold['pics_models']}")
        if fold['avoid']:
            fold['avoid'] = find(fold['avoid'])
            check_avoid(fold['avoid'])
        # The usual PulsarX image only approximates an orbit, which smears the folds of a template bank.
        fold['image'] = 'pulsarx_bank' if search.get('keplerian_template_bank') else 'pulsarx'
        fold['program_id'] = book.program('pulsarx', {
            **({'avoid_folding_file': fold['avoid']} if fold['avoid'] else {}),
            'nsubband': fold['nsubband'], 'subint_length': fold['subint_length'], 'clfd_q_value': fold['clfd_q_value'],
            'rfi_filter': fold['rfi_filter'], 'extra_args': fold['extra_args'], 'folding_algorithm': fold['algorithm'],
            'custom_nbin_plan': fold['nbin_plan'], 'template_file': os.path.basename(fold['template']),
            'template_path': os.path.dirname(fold['template']), 'start_frac': round(start / data['nsamples'], 8),
            'end_frac': round(min(1, (start + length) / data['nsamples']), 8)}, fold['image'])
        job['fold'] = fold
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--settings', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--output_dir', required=True)
    parser.add_argument('--launch_dir', required=True)
    parser.add_argument('--repo_dir', required=True)
    parser.add_argument('--commit', default='')
    args = parser.parse_args()
    try:
        with open(args.settings) as f:
            plan = make_plan(json.load(f), args.output_dir, args.launch_dir, args.repo_dir, args.commit)
    except (SettingsError, records.RecordsError) as error:
        sys.exit(f'\nPlease check your settings.\n  {error}\n')
    with open(args.output, 'w') as f:
        json.dump(plan, f, indent=2)
    print(summary(plan))


if __name__ == '__main__':
    main()
