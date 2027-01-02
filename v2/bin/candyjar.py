#!/usr/bin/env python3
"""Pack the folds of a run into a .tar.gz file for viewing with CandyJar."""
import argparse
import csv
import json
import os
import tarfile

# CandyJar's column -> the column in our tables. Its spelling of f0_usr differs from the others.
VALUES = {
    'f0_usr': 'f0_old', 'f0_opt': 'f0_new', 'f0_opt_err': 'f0_err', 'f1_user': 'f1_old', 'f1_opt': 'f1_new', 'f1_opt_err': 'f1_err',
    'acc_user': 'acc', 'acc_opt': 'acc_new', 'acc_opt_err': 'acc_err', 'dm_user': 'dm_old', 'dm_opt': 'dm_new', 'dm_opt_err': 'dm_err',
    'sn_fft': 'snr', 'sn_fold': 'S/N_new', 'dist_ymw16': 'dist_ymw16',
    'fold_candidate_id_bin': 'fold_candidates_database_uuid', 'search_candidate_id_bin': 'search_candidates_database_uuid',
}
SCORES = {
    'pics_palfa': 'pics_palfa', 'pics_trapum_ter5': 'pics_trapum_ter5',
    'pics_palfa_meerkat_l_sband_best_fscore': 'pics_palfa_mkt_l_sband_fscore',
    'pics_meerkat_l_sband_combined_best_recall': 'pics_mkt_l_sband_recall',
}
COLUMNS = ('pointing_id beam_id beam_name source_name ra dec gl gb mjd_start utc_start f0_usr f0_opt f0_opt_err f1_user f1_opt f1_opt_err '
           'acc_user acc_opt acc_opt_err dm_user dm_opt dm_opt_err sn_fft sn_fold pepoch maxdm_ymw16 dist_ymw16 fold_candidate_id_bin '
           'original_png_path filterbank_path metafile_path candidate_tarball_path search_candidate_id_bin pics_palfa pics_trapum_ter5 '
           'pics_palfa_meerkat_l_sband_best_fscore pics_meerkat_l_sband_combined_best_recall png_path').split()


def describe(path):
    """Return the '#Name value' lines at the top of PulsarX's .cands file."""
    with open(path) as f:
        lines = [line[1:].split(None, 1) for line in f if line.startswith('#')]
    return {line[0]: line[1].strip() for line in lines if len(line) == 2}


def rows(job, beam, cands, table, metafile):
    about = describe(cands)
    # 2025-04-24-21:34:17 -> 2025-04-24T21:34:17
    date, _, time = beam['utc_start'].rpartition('-')
    with open(table, newline='') as f:
        for row in csv.DictReader(f):
            plot = os.path.splitext(row['fold_cands_filename'])[0] + '.png'
            yield plot, {
                'pointing_id': beam.get('pointing_id', 0), 'beam_id': beam['beam_id'], 'beam_name': beam['beam_name'], 'source_name': beam['target'],
                'ra': about.get('RA', ''), 'dec': about.get('DEC', ''), 'gl': about.get('GL', 0), 'gb': about.get('GB', 0),
                'mjd_start': about.get('Date', 0), 'utc_start': f'{date}T{time}', 'pepoch': about.get('Pepoch', 0),
                'maxdm_ymw16': about.get('MaxDM_YMW16', 0), 'original_png_path': os.path.join(job['fold_dir'], plot),
                'metafile_path': f'metafiles/{os.path.basename(metafile)}', 'png_path': f'plots/{plot}',
                **{ours: row[theirs] for ours, theirs in VALUES.items()}, **{ours: row.get(theirs) or 0 for ours, theirs in SCORES.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', required=True, help='plan.json')
    parser.add_argument('--keys', required=True, help='file with the key of each job, one per line')
    parser.add_argument('--metafile', required=True, help='the apsuse.meta file of the observation')
    parser.add_argument('--name', required=True)
    args = parser.parse_args()
    with open(args.plan) as f:
        plan = json.load(f)
    jobs, beams = {job['key']: job for job in plan['jobs']}, {beam['key']: beam for beam in plan['beams']}

    def only_file(directory):
        name, = os.listdir(directory)
        return os.path.join(directory, name)

    with tarfile.open(f'{args.name}.tar.gz', 'w:gz', dereference=True) as package:
        with open('candidates.csv', 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator='\n')
            writer.writeheader()
            with open(args.keys) as keys:
                for i, key in enumerate(keys.read().split(), 1):
                    job = jobs[key]
                    for plot, row in rows(job, beams[job['beam_key']], only_file(f'cands/{i}'), only_file(f'tables/{i}'), args.metafile):
                        writer.writerow(row)
                        package.add(f'plots/{plot}', f'{args.name}/plots/{plot}')
        package.add('candidates.csv', f'{args.name}/candidates.csv')
        package.add(args.metafile, f'{args.name}/metafiles/{os.path.basename(args.metafile)}')


if __name__ == '__main__':
    main()
