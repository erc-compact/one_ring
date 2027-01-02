"""Where a run gets its ids: from the database, or made up locally when there is none.

Both classes have the same methods, so nothing else in One Ring needs to know which is used.
"""
import csv
import hashlib
import json
import os
import subprocess
import uuid
from datetime import datetime


# Programs with a table of their own, from v1. All others share the table 'program'.
OWN_TABLE = ('filtool', 'peasoup', 'pulsarx')

# What the header of a template bank file calls each property -> its column in the database.
BANK_COLUMNS = {
    'TEMPLATE BANK TECHNIQUE': 'technique', 'TOBS (h)': 'tobs_hr', 'COVERAGE': 'coverage', 'MISMATCH': 'mismatch',
    'SPIN PERIOD (ms)': 'spin_period_max_ms', 'PORB MIN (h)': 'pb_min_hr', 'PORB MAX (h)': 'pb_max_hr',
    'MIN PULSAR MASS (Msun)': 'pulsar_mass_min', 'MAX COMPANION MASS (Msun)': 'companion_mass_max',
    'INCLINATION ANGLE FRACTION': 'inclination_angle_fraction', 'ORBITAL PHASE MIN (rad)': 'orb_phase_min',
    'ORBITAL PHASE MAX (rad)': 'orb_phase_max', 'MIN LONGITUDE OF PERIASTRON (rad)': 'long_periastron_min',
    'MAX LONGITUDE OF PERIASTRON (rad)': 'long_periastron_max', 'MIN ECCENTRICITY': 'ecc_min', 'MAX ECCENTRICITY': 'ecc_max',
    'NTEMPLATES': 'total_templates',
}


class RecordsError(Exception):
    pass


def open_book(run, find):
    return Database(run, find) if run['database'] and not run['check'] else NoDatabase()


def fingerprint(settings):
    """Hash every setting, so two different configurations never share a database row."""
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()


class NoDatabase:
    """Repeatable ids that depend only on the content they stand for."""

    def _number(self, *content):
        return int(fingerprint(content)[:7], 16)

    def pipeline(self, name, repo_dir, commit):
        return self._number(name, commit)

    def program(self, table, settings, image):
        return self._number(table, settings)

    def beam(self, beam, data):
        return {'beam_id': self._number(beam['target'], beam['utc_start'], beam['beam_name'], beam.get('copy')), 'hardware_id': 0,
                'dp_ids': [str(uuid.uuid5(uuid.NAMESPACE_URL, path)) for path in beam['files']]}

    def finish(self, output_dir, searches, find):
        pass


class Database:
    """The One Ring MariaDB/MySQL database. Rows that already exist are reused."""

    def __init__(self, run, find):
        import sqlalchemy
        self.sql = sqlalchemy
        login = {}
        with open(find(run['database_env'])) as f:
            for line in f:
                name, _, value = line.strip().removeprefix('export ').partition('=')
                login[name.strip()] = value.strip().strip('\'"')
        self.engine = sqlalchemy.create_engine(sqlalchemy.engine.URL.create(
            'mysql+mysqlconnector', username=login['DB_USERNAME'], password=login['DB_PASSWORD'],
            host=login['DB_HOST'], port=int(login.get('DB_PORT') or 3306), database=login['DB_NAME']))
        self.tables = sqlalchemy.MetaData()
        self.tables.reflect(bind=self.engine)
        self.run = run
        self.images = {}
        self.checksums = {}
        self.project_id = self._row('project', {'name': run['project']})
        self.telescope_id = self._row('telescope', {'name': run['telescope']})
        self.hardware_id = self._row('hardware', {'name': run['hardware']})

    def _row(self, table, match, extra=None, new_id=None):
        """Return the id of the row that matches, adding it if there is none."""
        if table not in self.tables.tables:
            raise RecordsError(f'The database has no table "{table}". Apply v2/database/upgrade.sql first')
        columns = self.tables.tables[table].c
        unknown = [name for name in {**match, **(extra or {})} if name not in columns]
        if unknown:
            raise RecordsError(f'The database table "{table}" has no column {", ".join(unknown)}. '
                               'Apply v2/database/upgrade.sql first')
        with self.engine.begin() as connection:
            query = self.sql.select(columns.id).where(*[columns[name] == value for name, value in match.items()])
            found = connection.execute(query.limit(1)).first()
            if found:
                return found[0]
            values = {**match, **(extra or {}), **({'id': new_id} if new_id else {})}
            result = connection.execute(self.sql.insert(self.tables.tables[table]).values(values))
            return new_id or result.inserted_primary_key[0]

    def _checksum(self, path):
        if path not in self.checksums:
            checksum = hashlib.sha256()
            with open(path, 'rb') as f:
                while block := f.read(1 << 24):
                    checksum.update(block)
            self.checksums[path] = checksum.hexdigest()
        return self.checksums[path]

    def _template_bank(self, path):
        """Record an orbital template bank, described by the '# NAME: value' lines at its top, and return its id."""
        described = {}
        with open(path) as f:
            for line in f:
                if not line.startswith('#'):
                    break
                name, colon, value = line[1:].partition(':')
                if colon and name.strip() in BANK_COLUMNS:
                    described[BANK_COLUMNS[name.strip()]] = value.strip()
        return self._row('keplerian_template_bank', {
            'filename': os.path.basename(path), 'filepath': os.path.dirname(path), 'filehash': self._checksum(path)},
            {**described, 'argument_hash': fingerprint(described)})

    def _image(self, name):
        """Describe a container image. A .sif file is identified by its own checksum."""
        if name not in self.images:
            path = self.run['images'][name]
            digest = self._checksum(path) if os.path.isfile(path) else None
            self.images[name] = {
                'container_image_name': os.path.basename(path), 'container_image_id': digest or path,
                'container_image_version': path.rpartition(':')[2] if ':' in path else None,
                'container_type': 'apptainer' if path.endswith('.sif') else 'docker'}
        return self.images[name]

    def pipeline(self, name, repo_dir, commit):
        def git(*command):
            return subprocess.run(['git', '-c', 'safe.directory=*', '-C', repo_dir, *command],
                                  capture_output=True, text=True).stdout.strip() or 'unknown'
        return self._row('pipeline', {'name': name, 'github_repo_name': 'one_ring',
                                      'github_commit_hash': commit or git('rev-parse', 'HEAD'),
                                      'github_branch': git('rev-parse', '--abbrev-ref', 'HEAD')})

    def program(self, table, settings, image):
        image = self._image(image)
        if table not in OWN_TABLE:
            return self._row('program', {'name': table, 'argument_hash': fingerprint(settings),
                                         'container_image_id': image['container_image_id']},
                             {'settings': json.dumps(settings, sort_keys=True), **image})
        rename = {'telescope': 'telescope_name'} if table == 'filtool' else {}
        settings = {rename.get(k, k): v for k, v in settings.items()}
        extra = dict(settings)
        bank = extra.pop('keplerian_template_bank', None)
        if bank:
            extra['keplerian_template_bank_id'] = settings['keplerian_template_bank'] = self._template_bank(bank)
        if extra.get('avoid_folding_file'):
            extra['avoid_folding_filehash'] = settings['avoid_folding_file'] = self._checksum(extra['avoid_folding_file'])
        return self._row(table, {'argument_hash': fingerprint(settings),
                                 'container_image_id': image['container_image_id']}, {**extra, **image})

    def beam(self, beam, data):
        utc = datetime.strptime(beam['utc_start'].split('.')[0], '%Y-%m-%d-%H:%M:%S')
        ra, dec = beam.get('bf_ra') or '00:00:00', beam.get('bf_dec') or '00:00:00'
        middle = (data['freq_low'] + data['freq_high']) / 2
        band = 'SBAND' if middle > 2000 else 'LBAND' if middle > 1000 else 'UHF'
        target = self._row('target', {'target_name': beam['target'], 'project_id': self.project_id},
                           {'ra': ra, 'dec': dec})
        pointing = self._row('pointing', {
            'utc_start': utc, 'target_id': target, 'telescope_id': self.telescope_id, 'freq_band': band}, {
            'tobs': data['nsamples'] * data['tsamp'], 'nchans_raw': data['nchans'], 'tsamp_raw': data['tsamp'],
            'freq_start_mhz': data['freq_low'], 'freq_end_mhz': data['freq_high'], 'receiver': band})
        beam_type = self._row('beam_type', {'name': beam.get('beam_type') or 'STOKES_I'})
        beam_id = self._row('beam', {'name': beam['beam_name'], 'pointing_id': pointing, 'beam_type_id': beam_type},
                            {'ra_str': ra, 'dec_str': dec, 'tsamp': data['tsamp'], 'is_coherent': 1})
        ids = []
        for path in beam['files']:
            kind = self._row('file_type', {'name': os.path.splitext(path)[1].lstrip('.')})
            found = self._row('data_product', {
                'beam_id': beam_id, 'file_type_id': kind, 'filename': os.path.basename(path),
                'filepath': os.path.dirname(path), 'hardware_id': self.hardware_id}, {
                'available': 1, 'locked': 0, 'utc_start': utc, 'tsamp': data['tsamp'], 'nchans': data['nchans'],
                'nbits': data['nbits'], 'mjd_start': data['tstart'], 'freq_start_mhz': data['freq_low'],
                'freq_end_mhz': data['freq_high'], 'coherent_dm': beam['coherent_dm']}, new_id=uuid.uuid4().bytes)
            ids.append(str(uuid.UUID(bytes=bytes(found))))
        if beam['inject']:
            # Injected data get their own beam, so their candidates are never taken for real ones.
            beam_type = self._row('beam_type', {'name': 'INJECTED'})
            beam_id = self._row('beam', {'name': f"{beam['beam_name']}_inj{beam['copy']}", 'pointing_id': pointing,
                                         'beam_type_id': beam_type},
                                {'ra_str': ra, 'dec_str': dec, 'tsamp': data['tsamp'], 'is_coherent': 1})
        return {'beam_id': beam_id, 'pointing_id': pointing, 'hardware_id': self.hardware_id, 'dp_ids': ids}

    def finish(self, output_dir, searches, find):
        """Register the scoring methods and save the lookup tables that the watchdog reads."""
        folds = [s['fold'] for s in searches if s['fold']]
        if any(f['heuristics'] for f in folds):
            for name, text in {'alpha': 'S/N at DM 0 / S/N at candidate DM', 'beta': '|DM_FFT - DM_fold| / DM_FFT',
                               'gamma': 'DM error / DM_fold', 'delta': 'Distance of P and Pdot from the fold, in sigma'}.items():
                self._row('candidate_filter', {'name': name}, {'type': 'post_folding_heuristics', 'description': text,
                                                               **self._image('pulsarx')})
        if any(f['remove_duplicates'] for f in folds):
            self._row('candidate_filter', {'name': 'candy_picker'}, {
                'type': 'candy_picker', 'description': 'Removes similar search candidates based on period and dm tolerance',
                **self._image('pulsarx')})
        for models in {f['pics_models'] for f in folds if f['pics']}:
            for model in sorted(os.listdir(find(models))):
                if model.endswith('.pkl'):
                    self._row('candidate_filter', {'name': model[:-4]}, {
                        'type': 'pics', 'filename': model, 'filepath': models, **self._image('pics')})
        for name in ('xml', 'ar', 'png', 'csv', 'cands', 'fil', 'json'):
            self._row('file_type', {'name': name})
        os.makedirs(os.path.join(output_dir, 'database_events'), exist_ok=True)
        for table in ('file_type', 'candidate_filter'):
            with self.engine.connect() as connection:
                rows = connection.execute(self.sql.select(self.tables.tables[table]))
                with open(os.path.join(output_dir, 'database_events', f'{table}.csv'), 'w', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow(rows.keys())
                    writer.writerows(rows)
