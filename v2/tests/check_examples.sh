#!/usr/bin/env bash
# Runs 'one_ring check' on every file in examples/, with made-up data. Needs Nextflow, Python and numpy, but no containers.
set -euo pipefail
V2="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cd "$work"

# Observations of 1 and 4 hours, sampled every 7.5 us: a real header and then a hole, so they take no disk space.
mkdir inception models
python3 "$V2/tests/make_filterbank.py" 1h.fil --tobs 1 --tsamp 7.5e-6 --nchans 4
cp 1h.fil 4h.fil
truncate -s 1920M 1h.fil
truncate -s 7680M 4h.fil
touch models/test.pkl bank_ck00.txt bank_ck01.txt avoid.csv my_cluster.env
echo 'docker.enabled = false' > no_containers.config

failed=0
# The checks below use the docker profile. Contra's configuration must at least be readable.
if nextflow -C "$V2/nextflow.config" config "$V2" -profile contra > log.txt 2>&1; then
    echo "ok      contra.config"
else
    echo "FAILED  contra.config"; cat log.txt; failed=1
fi

for example in "$V2"/examples/*.yaml; do
    name="$(basename "$example")"
    # Use the made-up files in place of the ones that the example names.
    sed -E -e "s|^beams:.*|beams: beams.csv|" -e "s|^output_dir:.*|output_dir: results|" \
           -e "s|^( *inception:).*|\1 $work/inception|" -e "s|^( *pics_models:).*|\1 $work/models|" \
           -e "s|^( *database_env:).*|\1 $work/my_cluster.env|" -e "s|^( *avoid:).*|\1 $work/avoid.csv|" \
           -e "s|^( *keplerian_template_bank:).*|\1 $work/bank_ck*.txt|" "$example" > "$name"
    # The long observation once for each coherent DM in the example, or the short one if it has none.
    echo 'target,beam_name,utc_start,coherent_dm,filenames' > beams.csv
    dms="$(sed -nE 's/^.*\{coherent_dm: ([0-9.]+).*/\1/p' "$example" | sort -u)"
    for dm in ${dms:-0}; do
        file="$work/$([[ -n "$dms" ]] && echo 4h || echo 1h).fil"
        echo "M00,cfbf00000,2024-01-01-00:00:00,$dm,$file" >> beams.csv
    done
    if "$V2/one_ring" check "$name" -profile docker -c no_containers.config -ansi-log false > log.txt 2>&1; then
        echo "ok      $name"
    else
        echo "FAILED  $name"; cat log.txt; failed=1
    fi
done
exit $failed
