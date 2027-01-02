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
import fold             # noqa: E402
import plan             # noqa: E402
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
    def test_jobs(self):
        result = self.plan({'segments': [1, 2]})
        self.assertEqual([j['segment'] for j in result['jobs']], ['full', '1of2', '2of2'])
        self.assertEqual([(j['search']['start_sample'], j['search']['nsamples']) for j in result['jobs']],
                         [(0, NSAMPLES), (0, NSAMPLES // 2), (NSAMPLES // 2, NSAMPLES // 2)])
        self.assertEqual(result['jobs'][0]['search']['dms'], [9, 9.5, 10])
        self.assertEqual(result['jobs'][0]['search']['fft_size'], 16384)
        self.assertEqual(len({j['key'] for j in result['jobs']}), 3)

    def test_decimation_changes_the_sample_count(self):
        job = self.plan(clean={'time_decimation_factor': 4})['jobs'][0]
        self.assertEqual(job['search']['nsamples'], NSAMPLES // 4)

    def test_ids_repeat_and_follow_the_settings(self):
        ids = [self.plan({'min_snr': snr})['jobs'][0]['program_id'] for snr in (8, 8, 9)]
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[0], ids[2])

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
        settings['max_candidates'] = 1
        self.assertEqual(len(fold.select(found, settings)), 1)


if __name__ == '__main__':
    unittest.main()
