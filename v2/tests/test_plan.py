#!/usr/bin/env python3
"""Checks of the planning, candidate and fold-selection code.  Run: python3 -m unittest discover v2/tests"""
import os
import subprocess
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(HERE, '..', 'bin'))
import candidates       # noqa: E402
import dedisperse       # noqa: E402
import fold             # noqa: E402
import plan             # noqa: E402
import presto_search    # noqa: E402
import pick             # noqa: E402
import recover          # noqa: E402

NSAMPLES = 10000


class Case(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.dir = os.path.realpath(self.temporary.name)
        subprocess.run([sys.executable, f'{HERE}/make_filterbank.py', f'{self.dir}/cfbf00001.fil', '--tobs', '2.56',
                        '--nchans', '16'], check=True)

    def plan(self, search=None, **changes):
        settings = {'beams': '*.fil', 'dm_plan': [{'start': 9, 'end': 10, 'step': 0.5}],
                    'searches': [{'name': 'acc', 'engine': 'peasoup', 'acc_start': -5, 'acc_end': 5, **(search or {})}], **changes}
        return plan.make_plan(settings, '/out', self.dir, REPO)

    def refuses(self, message, *args, **kwargs):
        with self.assertRaisesRegex(plan.SettingsError, message):
            self.plan(*args, **kwargs)


class Plan(Case):
    def test_damaged_files(self):
        for name in ('zeros', 'empty'):
            with open(f'{self.dir}/{name}.fil', 'wb') as f:
                f.write(bytes(1000) if name == 'zeros' else b'')
        self.refuses(r'2 of 3 files cannot be read(.|\n)*empty.fil(.|\n)*zeros.fil')

    def test_jobs(self):
        result = self.plan({'segments': [1, 2]})
        self.assertEqual([j['segment'] for j in result['jobs']], ['full', '1of2', '2of2'])
        self.assertEqual([(j['search']['start_sample'], j['search']['nsamples']) for j in result['jobs']],
                         [(0, NSAMPLES), (0, NSAMPLES // 2), (NSAMPLES // 2, NSAMPLES // 2)])
        self.assertEqual(result['jobs'][0]['search']['dms'], [9, 9.5, 10])
        self.assertEqual(result['jobs'][0]['search']['fft_size'], 16384)
        self.assertEqual(len({j['key'] for j in result['jobs']}), 3)

    def test_a_bank_in_parts_gives_one_search_each(self):
        for part in ('ck001', 'ck000'):
            open(f'{self.dir}/bank_{part}.txt', 'w').close()
        bank = {'acc_start': None, 'acc_end': None, 'keplerian_template_bank': 'bank_ck*.txt'}
        jobs = self.plan(bank)['jobs']
        self.assertEqual([(j['search']['name'], os.path.basename(j['search']['keplerian_template_bank'])) for j in jobs],
                         [('acc_1of2', 'bank_ck000.txt'), ('acc_2of2', 'bank_ck001.txt')])
        self.refuses('no template bank matches', {**bank, 'keplerian_template_bank': 'nothing*.txt'})

    def test_decimation_changes_the_sample_count(self):
        job = self.plan(clean={'time_decimation_factor': 4})['jobs'][0]
        self.assertEqual(job['search']['nsamples'], NSAMPLES // 4)

    def test_ids_repeat_and_follow_the_settings(self):
        ids = [self.plan({'min_snr': snr})['jobs'][0]['program_id'] for snr in (8, 8, 9)]
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[0], ids[2])

    def test_template_banks_are_folded_with_the_exact_orbit(self):
        bank = f'{self.dir}/bank.txt'
        open(bank, 'w').close()
        images = [self.plan(search)['jobs'][0]['fold']['image']
                  for search in ({}, {'acc_start': None, 'acc_end': None, 'keplerian_template_bank': bank})]
        self.assertEqual(images, ['pulsarx', 'pulsarx_bank'])

    def test_exact_segment(self):
        job = self.plan({'segments': [{'name': 'end', 'start_sample': 9000, 'nsamples': 5000}]})['jobs'][0]
        self.assertEqual(job['search']['nsamples'], 1000)

    def test_mistakes_are_explained(self):
        self.refuses('unknown setting nharmonic', {'nharmonic': 4})
        self.refuses('engine must be one of', {'engine': 'pesoup'})
        self.refuses('set acc_start and acc_end', {'acc_start': None})
        self.refuses('no file matches', beams='*.nothing')
        self.refuses('please set step', dm_plan=[{'start': 1, 'end': 2}])
        self.refuses('end must not be below start', dm_plan=[{'start': 3, 'end': 2, 'step': 1}])
        self.refuses('no row for', dm_plan=[{'coherent_dm': 5, 'start': 1, 'end': 2, 'step': 1}])
        self.refuses('unknown setting min_snrr', fold={'min_snrr': 1})
        self.refuses('acc_start must be a number, not "fifty"', {'acc_start': 'fifty'})
        self.refuses('acc_start is above acc_end', {'acc_start': 50, 'acc_end': -50})
        self.refuses('fft_size must be a whole number.*1.0e', {'fft_size': '1e6'})
        self.refuses('step must be a number', dm_plan=[{'start': 1, 'end': 2, 'step': 'small'}])
        self.refuses('step must be above 0', dm_plan=[{'start': 1, 'end': 2, 'step': 0}])
        self.refuses('dm_plan must be a list', dm_plan={'start': 1, 'end': 2, 'step': 1})
        self.refuses('nharmonics must be above 0', {'nharmonics': -4})
        self.refuses('must be true or false', keep_archives='maybe')
        self.refuses('segments: expected', {'segments': 'halves'})
        self.refuses('expected settings such as', searches=['peasoup'])
        self.refuses('each line of select', fold={'select': [{'period': 5}]})
        self.refuses('needs database_env', database=True)
        self.refuses('no .pkl model files', fold={'pics': True, 'pics_models': self.dir})

    def test_one_segment_number(self):
        self.assertEqual([j['segment'] for j in self.plan({'segments': 2})['jobs']], ['1of2', '2of2'])

    def test_summary(self):
        text = plan.summary(self.plan({'segments': [1, 2]}))
        self.assertIn('1 beam, 3 search jobs', text)
        self.assertRegex(text, r'acc +peasoup +1of2 +0.0 min +1 +3  -5 to 5 m/s2')

    def test_beams_from_csv(self):
        with open(f'{self.dir}/beams.csv', 'w') as f:
            f.write('target,beam_name,utc_start,coherent_dm,filenames\nM1,cfbf1,2024-01-01-00:00:00,65,*.fil\n')
        beam = self.plan(beams='beams.csv')['beams'][0]
        self.assertEqual(beam['dir'], '/out/M1/2024-01-01-00:00:00/cfbf1_cdm65')

    def test_fold_can_be_switched_off(self):
        self.assertIsNone(self.plan(fold=False)['jobs'][0]['fold'])
        self.assertIsNone(self.plan({'fold': False})['jobs'][0]['fold'])


class Injection(Case):
    PULSAR = {'ID': 'a', 'P0': 0.01, 'SNR': 20}

    def inject(self, **settings):
        return self.plan(inject={'pulsars': [self.PULSAR], **settings}, inception=self.dir)

    def test_copies(self):
        beams = self.inject(copies=2, originals=True)['beams']
        self.assertEqual([b['dir'].split('/')[-1] for b in beams], ['cfbf00001', 'cfbf00001_inj1', 'cfbf00001_inj2'])
        self.assertEqual(len({b['beam_id'] for b in beams}), 3)
        seeds = [b['inject']['plan']['psr_global']['global_seed'] for b in beams[1:]]
        self.assertNotEqual(*seeds)
        self.assertEqual(seeds[0], self.inject()['beams'][0]['inject']['plan']['psr_global']['global_seed'])

    def test_mistakes_are_explained(self):
        self.refuses('inject needs "inception"', inject={'pulsars': [self.PULSAR]})
        with self.assertRaisesRegex(plan.SettingsError, 'copies must be a whole number'):
            self.inject(copies='two')
        self.assertEqual(self.inject(noise=[0, 1])['beams'][0]['inject']['noise'], [0, 1])
        with self.assertRaisesRegex(plan.SettingsError, 'needs an ID and an SNR'):
            self.inject(pulsars=[{'ID': 'a'}])
        with self.assertRaisesRegex(plan.SettingsError, 'set either plan'):
            self.inject(plan='x.json')

    def test_apparent_values(self):
        pulsar = {'epoch': 60000, 'f0': 100, 'acc': 20, 'f2': 0, 'dm': 10}
        frequency, acc, jerk = recover.apparent(pulsar, 60000 + 300 / 86400, 600)
        self.assertAlmostEqual(frequency, 100 - 20 * 100 / recover.SPEED_OF_LIGHT * 300, places=8)
        self.assertAlmostEqual(acc, 20, places=2)
        # Now and then the fitted cubic term of an isolated pulsar is exactly zero, and numpy leaves it out.
        for i in range(200):
            self.assertAlmostEqual(recover.apparent({**pulsar, 'acc': 0, 'f0': 2.84320028098702}, 60000 + i / 1000, 300)[2], 0, places=6)
        # A circular orbit seen at its ascending node (moving away fastest), then a quarter orbit later (farthest).
        orbit = {**pulsar, 'acc': 0, 'pb': 0.25, 'a1': 1, 't0': 60000, 'omega': 0, 'ecc': 0}
        rate = 2 * np.pi / (0.25 * 86400)
        frequency, acc, jerk = recover.apparent(orbit, 60000, 60)
        self.assertAlmostEqual(frequency, 100 * (1 - rate), places=5)
        frequency, acc, jerk = recover.apparent(orbit, 60000 + 0.0625, 60)
        self.assertAlmostEqual(acc, -rate ** 2 * recover.SPEED_OF_LIGHT, delta=0.1)

    def test_matching(self):
        def cand(period, dm=10.0, snr=10):
            return {'period': period, 'dm': dm, 'snr': snr, 'acc': 0}
        found = [cand(0.0101, snr=30), cand(0.01, dm=20, snr=25), cand(0.005, snr=15), cand(0.01, snr=12)]
        match, harmonic = recover.find(100, 0, 10, found, 600, lambda period: 1)
        self.assertEqual((match['snr'], harmonic), (15, '2/1'))
        self.assertIsNone(recover.find(100, 0, 10, found[:2], 600, lambda period: 1))
        # The orbit of a template bank candidate can be slightly wrong, which shifts its frequency.
        bank = [{'period': 1 / 100.03, 'snr': 9, 'dm': 10, 'acc': 0, 'pb': 0.1, 'a1': 1}]
        self.assertEqual(recover.find(100, 0, 10, bank, 600, lambda period: 1)[1], '1/1')
        self.assertIsNone(recover.find(100, 0, 10, [{**bank[0], 'pb': 0}], 600, lambda period: 1))


class Presto(Case):
    def test_settings(self):
        job = self.plan(searches=[{'name': 'jerk', 'engine': 'presto', 'wmax': 100}])['jobs'][0]
        self.assertEqual((job['search']['wmax'], job['search']['zmax'], job['fold']['min_snr']), (100, 200, 6.0))

    def test_physical_units(self):
        # 1 hour, 500 Hz, 50 m/s^2 is 1080.7 bins; 0.01 m/s^3 is 778.1 bins.
        def bins(**settings):
            search = {'name': 'p', 'nsamples': 3600000, **plan.ENGINES['presto'], 'max_freq': 500, **settings}
            plan.complete_presto(search, str, 1e-3)
            return search['zmax'], search['wmax'], plan.describe_presto(search)
        self.assertEqual(bins(acc_max=50, jerk_max=0.01),
                         (1082, 780, 'up to 50 m/s2 (zmax 1082), 0.01 m/s3 (wmax 780)'))
        self.assertEqual(bins(jerk_max=0.01)[:2], (200, 780))
        self.assertEqual(bins(acc_max=0)[:2], (0, None))
        for settings, message in (({'acc_max': 60}, r'segment of 60.0 min.*zmax 1298.*The most it can do here is 55.5 m/s2'),
                                  ({'acc_max': 5, 'zmax': 10}, 'acc_max or zmax, not both'), ({'zmax': 1300}, 'not be above 1200'),
                                  ({'acc_max': 5, 'max_freq': None}, 'acc_max needs max_freq'), ({'min_freq': 600}, 'min_freq must be below')):
            with self.assertRaisesRegex(plan.SettingsError, message):
                bins(**settings)

    def test_negative_zmax(self):
        self.refuses('zmax must not be negative', searches=[{'name': 'p', 'engine': 'presto', 'zmax': -5}])

    def test_fast_length(self):
        self.assertEqual([dedisperse.fast_length(n) for n in (1001, 2 ** 20, 13)], [1000, 2 ** 20, 12])

    def test_subbands(self):
        self.assertEqual([dedisperse.subbands(n) for n in (64, 4096, 1000)], [64, 256, 250])

    def test_conversion(self):
        # f = 200 Hz, 40 m/s^2 and 0.5 m/s^3 in the middle of 600 s, as accelsearch reports it.
        c, duration = 299792458.0, 600.0
        z, w = -40 * 200 * duration ** 2 / c, -0.5 * 200 * duration ** 3 / c
        record = presto_search.CAND_RECORD.pack(200 * duration + w / 24, 0, z, 0, w, *[0] * 12)
        path = f'{self.dir}/x_ACCEL_50_JERK_200'
        with open(path + '.cand', 'wb') as f:
            f.write(record)
        with open(path, 'w') as f:
            f.write('header\nheader\n----\n1 12.5 90. 80. 4 5.0(1) and more\n\nmore tables\n')
        found, = presto_search.read_accelsearch(path, 11, duration)
        self.assertAlmostEqual(found['period'], 0.005, places=12)
        self.assertAlmostEqual(found['acc'], 40, places=6)
        self.assertAlmostEqual(found['jerk'], 0.5, places=6)
        self.assertEqual((found['snr'], found['nh']), (12.5, 2))

    def test_sift(self):
        def cand(frequency, snr, dm=10):
            return {'period': 1 / frequency, 'snr': snr, 'dm': dm, 'acc': 0, 'jerk': 0}
        found = [cand(100, 9, 11), cand(100.001, 12), cand(200.002, 8), cand(33.3, 7)]
        self.assertEqual([(c['snr'], c['nassoc']) for c in presto_search.sift(found, 600)], [(12, 2), (7, 0)])
        self.assertEqual(len(presto_search.sift(found, 600, remove_harmonics=False)), 3)


class Riptide(Case):
    def ranges(self, tsamp=256e-6, nsamples=10 ** 7, **settings):
        search = {'name': 'slow', 'nsamples': nsamples, **plan.ENGINES['riptide'], **settings}
        plan.complete_riptide(search, None, tsamp)
        return search

    def test_ranges(self):
        search = self.ranges(period_min=0.3)
        self.assertEqual([(r['period_min'], r['period_max']) for r in search['ranges']], [(0.3, 0.5), (0.5, 2), (2, 20)])
        for row in search['ranges']:
            self.assertGreaterEqual(row['period_min'] / row['bins_max'], search['downsample'] * 256e-6)

    def test_period_is_limited_by_the_segment(self):
        self.assertEqual(self.ranges(nsamples=80000)['ranges'][-1]['period_max'], 2.56)
        with self.assertRaisesRegex(plan.SettingsError, '1/8 of the segment'):
            self.ranges(nsamples=8000)
        with self.assertRaisesRegex(plan.SettingsError, 'sampled too slowly'):
            self.ranges(tsamp=0.05)


class Segments(Case):
    def test_overlapping_pieces(self):
        pieces = plan.cut({'nsamples': 400, 'overlap': 0.5}, 1000)
        self.assertEqual(pieces, [('chunk1of4', 0, 400), ('chunk2of4', 200, 400), ('chunk3of4', 400, 400), ('chunk4of4', 600, 400)])
        # The last piece moves back so that it is as long as the others.
        self.assertEqual([p[1:] for p in plan.cut({'nsamples': 400}, 900)], [(0, 400), (400, 400), (500, 400)])
        self.assertEqual([p[1:] for p in plan.cut({'nsamples': 5000}, 900)], [(0, 900)])
        self.assertEqual([p[1:] for p in plan.cut({'nsamples': 300}, 900)], [(0, 300), (300, 300), (600, 300)])

    def test_mistakes_are_explained(self):
        self.refuses('overlap is a fraction', {'segments': {'nsamples': 100, 'overlap': 50}})
        self.refuses('same name', {'segments': [2, 2]})


class Repeats(Case):
    def cand(self, period, snr, dm=10, acc=0):
        return {'period': period, 'snr': snr, 'dm': dm, 'acc': acc}

    def test_strongest_is_kept(self):
        found = [self.cand(0.005, 30), self.cand(0.0123, 25), self.cand(0.005 + 5e-9, 20, 12), self.cand(0.01, 15), self.cand(0.0050001, 9)]
        self.assertEqual(pick.hidden(found, 1e-8, 100, 600), {2, 3})
        self.assertEqual(pick.hidden(found, 1e-8, 1, 600), set())       # one relative alone is kept, as in CandyPicker

    def test_acceleration_is_allowed_for(self):
        shifted = 1 / (200 - 10 * 200 * 600 / pick.SPEED_OF_LIGHT)
        found = [self.cand(0.005, 30), self.cand(0.005, 20), self.cand(shifted, 10, acc=-10)]
        self.assertEqual(pick.hidden(found, 1e-10, 100, 600), {1, 2})

    def test_nothing_found(self):
        self.assertEqual(pick.hidden([], 1e-8, 100, 600), set())

    def test_settings(self):
        jobs = self.plan({'segments': 2}, fold={'remove_duplicates': True},
                         dm_plan=[{'start': 0, 'end': 1, 'step': 1}, {'start': 2, 'end': 3, 'step': 1}])['jobs']
        self.assertEqual([j['group_size'] for j in jobs], [2] * 4)
        self.assertEqual(len({j['group'] for j in jobs}), 2)


class Candidates(Case):
    def test_round_trip(self):
        path = f'{self.dir}/candidates.xml'
        candidates.write(path, {'tsamp': 1e-4}, {'cdm': 5}, {'segment_pepoch': 60000.1}, [1, 2],
                         [{'period': 0.1, 'snr': 9}, {'period': 0.0012345678901234, 'jerk': 0.1, 'acc': -3, 'snr': 12}])
        header, search, segment, found = candidates.read(path)
        self.assertEqual((header['tsamp'], search['cdm'], segment['segment_pepoch']), ('0.0001', '5', '60000.1'))
        self.assertEqual([c['snr'] for c in found], [12, 9])
        self.assertEqual((found[0]['period'], found[0]['jerk'], found[0]['acc']), (0.0012345678901234, 0.1, -3))

    def test_selection(self):
        found = [{'period': p, 'snr': s} for p, s in ((0.001, 8.2), (0.5, 9), (0.5, 12), (0.001, 20))]
        settings = {'min_snr': 8.5, 'max_candidates': 10, 'select': []}
        self.assertEqual([c['snr'] for c in fold.select(found, settings)], [20, 12, 9])
        settings['select'] = [{'period': [0, 0.01], 'snr': [8, 100]}, {'period': [0.01, 9], 'snr': [10, 100]}]
        self.assertEqual([c['snr'] for c in fold.select(found, settings)], [20, 12, 8.2])
        settings['select'][0]['max_candidates'] = 1
        self.assertEqual([c['snr'] for c in fold.select(found, settings)], [20, 12])
        settings['max_candidates'] = 1
        self.assertEqual(len(fold.select(found, settings)), 1)

    def test_periods_to_avoid(self):
        path = f'{self.dir}/avoid.csv'
        with open(path, 'w') as f:
            f.write('period_ms,period_tolerance_ms,dm,dm_tolerance,comment\n4.4375932434,0.01,71.1265,5,M70B\n')
        found = [{'period': p, 'dm': dm} for p, dm in ((0.00444, 71), (0.00444, 60), (0.0046, 71))]
        self.assertEqual([len(part) for part in fold.avoid(found, path)], [2, 1])
        self.assertEqual(self.plan(fold={'avoid': path})['jobs'][0]['fold']['avoid'], os.path.realpath(path))
        with open(path, 'w') as f:
            f.write('period_ms,dm\n4,71\n')
        self.refuses('line 2: expected numbers', fold={'avoid': path})


if __name__ == '__main__':
    unittest.main()
