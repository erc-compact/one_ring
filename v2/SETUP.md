# One Ring v2: Setup Guide

This document goes through a complete search, from installing Nextflow to looking at the folds. Steps marked (Optional) can be skipped. Every setting is listed in [SETTINGS.md](SETTINGS.md).

---

## Step 1: Install Nextflow

```bash
curl -s https://get.nextflow.io | bash
```

Official installation instructions: [https://www.nextflow.io/docs/latest/getstarted.html](https://www.nextflow.io/docs/latest/getstarted.html)

Add `nextflow` to your `PATH` after installation.

---

## Step 2: Clone One Ring Repository

```bash
git clone https://github.com/erc-compact/one_ring.git
```

There is nothing to compile. The command you need is `one_ring/v2/one_ring`. The examples below call it `one_ring`; to do the same, add `one_ring/v2` to your `PATH`.

---

## Step 3: Get the Images

**With Docker**, Nextflow pulls the images from Docker Hub the first time it needs them. A few small ones have to be built once:

```bash
cd one_ring
docker build -t one_ring_inception v2/docker/inception     # to inject synthetic pulsars
docker build -t one_ring_riptide v2/docker/riptide         # for riptide searches
docker build -t one_ring_prestozl v2/docker/prestozl       # for PrestoZL on newer GPUs, see below
```

**Important**: The public PrestoZL image fails on newer GPUs such as the RTX 6000 Ada with `CUFFT_INTERNAL_ERROR`. If you see this, build the image above and add `images: {prestozl: one_ring_prestozl}` to your YAML file.

**On Contra**, all images are in place and `-profile contra` points to them.

---

## Step 4: List Your Data

For one filterbank per beam, a pattern is enough:

```yaml
beams: data/*.fil
```

Use a CSV file when a beam has several files, or when your data are coherently dedispersed at several DMs:

```yaml
beams: my_beams.csv
```

```csv
target,beam_name,utc_start,coherent_dm,filenames
M00,cfbf00000,2024-01-01-00:00:00,65.0,/data/M00/cdm_65/cfbf00000/*.fil
M00,cfbf00000,2024-01-01-00:00:00,67.0,/data/M00/cdm_67/cfbf00000/*.fil
```

CSV files made for v1 work without changes. If there is a `subband_dm` column, v2 uses it instead of `coherent_dm`, as v1 does.

---

## Step 5: Choose the DMs

```yaml
dm_plan:
  - {coherent_dm: 65.0, start: 64.0, end: 65.9, step: 0.1}
  - {coherent_dm: 67.0, start: 66.0, end: 67.9, step: 0.1}
```

Each row becomes a separate job. A row with `coherent_dm` is only used for beams with that value. Leave it out to use the row for every beam.

**Important**: v2 also searches the `end` value, and v1 does not. If you copy a DM range from v1, make `end` one step smaller. Otherwise the DM where two rows meet is searched twice.

---

## Step 6: Choose the Searches

```yaml
searches:
  - {name: acc, engine: peasoup, acc_start: -50, acc_end: 50, segments: [1, 2, 4]}
  - {name: jerk, engine: presto, gpu: true, acc_max: 20, jerk_max: 0.05, max_freq: 1000, segments: [2]}
  - {name: slow, engine: riptide, period_min: 0.5, period_max: 20}
```

You can list as many as you like, and each needs its own `name`.

* **peasoup** searches accelerations or an orbital template bank on GPUs.
* **presto** searches accelerations and jerks. With `gpu: true` it uses [PrestoZL](https://github.com/zhejianglab/PrestoZL).
* **riptide** is best for slow pulsars with narrow pulses. It assumes a constant period, so leave accelerated pulsars to the other engines.

### Segments

Shorter segments are more sensitive to tight binaries. There are three ways to choose them:

```yaml
segments: [1, 2, 4]                                              # the full length, both halves and all quarters
segments: [{nsamples: 8388608, overlap: 0.5}]                    # pieces of 2^23 samples that overlap by half
segments: [{name: start, start_sample: 0, nsamples: 1000000}]    # one exact piece
```

With `{nsamples, overlap}`, the last piece moves back to end where the data end, so it is never shorter than the others.

**Important**: samples are counted after cleaning. If you set `time_decimation_factor: 4`, one sample is four times longer than in the raw data.

### Template Banks

```yaml
searches:
  - {name: bank, engine: peasoup, keplerian_template_bank: /path/to/template_bank.txt}
```

If your bank is split in several files, give a pattern such as `bank_ck*.txt`. Each file is then searched as its own job.

v2 folds these candidates with a newer PulsarX image, because the usual one only approximates the orbit and smears tight binaries. To choose another one, set `images: {pulsarx_bank: /path/to/pulsarx.sif}`.

---

## Step 7: Folding Configuration

Without any settings, v2 folds the 100 strongest candidates of each job that are above an S/N of 8.5 (6 for presto and 8 for riptide). To choose yourself:

```yaml
fold:
  max_candidates: 100
  select:
    - {period: [0.0007, 0.02], snr: [8.0, 10000], max_candidates: 80}
    - {period: [0.02, 10.0], snr: [9.5, 10000]}
```

As in v1, folding uses the **union** of all lines and folds each candidate once. `max_candidates` keeps the strongest ones.

To avoid folding RFI or bright known pulsars, define a CSV file, in the same format as v1's, and add `avoid: known_pulsars.csv`:

```csv
period_ms,period_tolerance_ms,dm,dm_tolerance,comment
4.99058,0.01,52.1346,0.5,PulsarA
```

This only covers the periods in the file. A detection at a multiple of one is still folded, unless you list that period too.

To score the folds with PICS, download the trained models (`.pkl` files) from the assets of the [v1.0 release](https://github.com/erc-compact/one_ring/releases/tag/v1.0), and point to their directory:

```yaml
fold:
  pics: true
  pics_models: /path/to/ml_models
```

---

## Step 8: (Optional) Inject Synthetic Pulsars

This shows what your search can find. [INCEPTION](https://github.com/erc-compact/inception) adds the pulsars to the raw data, before cleaning, and v2 then searches them like any other data.

```bash
git clone https://github.com/erc-compact/inception      # version 1.0.16 or later. Not needed on Contra
```

```yaml
inception: /path/to/inception
inject:
  copies: 3
  pulsars:
    - {ID: fast, P0: 0.004, DM: 50, SNR: 20, A0: 15}
    - {ID: orbit, P0: {rng: uniform, low: 0.002, high: 0.02}, DM: 50.5, SNR: 20, binary_period: 6, M2: 0.2}
```

The parameter names are INCEPTION's own. `A0` is the acceleration in m/s², `binary_period` is in hours, and `SNR` is the folded S/N over the whole observation.

Afterwards, `injections_found.csv` has one line per pulsar and search job, with the strongest candidate that matches in frequency (or a simple harmonic of it) and DM.

Recommendation: Use at most 10 pulsars per beam, because more start to hide each other. Check faint matches by their folds, since a match can also be chance.

---

## Step 9: (Optional) Use the Database

Create a `.env` file with your DB credentials, and never commit it:

```env
DB_NAME=...
DB_HOST=...
DB_PORT=...
DB_USERNAME=...
DB_PASSWORD=...
```

Then add to your YAML file:

```yaml
database: true
database_env: my_database.env
```

This needs the [`nf-live-tracking`](https://github.com/vishnubk/nf-live-tracking) plugin, Kafka and its connectors. Set them up as in steps 2, 6 and 7 of [v1's setup guide](../SETUP.md).

v2 adds the target, pointing, beams and filterbanks to the database if they are not there yet. It does not upload antennas and beam shapes. Use v1's `upload_data.py` for those.

**Important**: peasoup searches work with v1's database as it is. `inject` and the other engines need one new table and one new column. Ask whoever manages the database to apply [database/upgrade.sql](database/upgrade.sql) first. v1 keeps working after it.

---

## Step 10: Check and Launch the Search

```bash
one_ring check my_search.yaml -profile contra
```

This lists every search, with its segments, number of jobs and DM trials. If a setting is wrong, it tells you which one. It also lists filterbanks whose header can't be read.

**Important**: A damaged file can have a good header and zeros further on. `check` does not see that, and cleaning gives no warning. On Contra, compare your files with `/b/611MissingFiles.txt`, `/b/705MissingFiles.txt` and `/b/713MissingFiles.txt` first.

When it looks right:

```bash
one_ring run my_search.yaml -profile contra
```

Recommendation: Run this inside a `screen/tmux` session.

To resume a failed run:

```bash
one_ring run my_search.yaml -profile contra -resume
```

You can add any other Nextflow option too, for example `-w /your/workdir`.

On Contra, you can start this on any node. v2 sends the jobs to the HTCondor scheduler on `csched`.

---

## Step 11: (Optional) Run the Watchdog

With `database: true`, every task writes an event file to `<output_dir>/database_events`. Copy v1's `scripts/watchdog.yaml`, set `directory` to that path, and point the two lookup tables to `file_type.csv` and `candidate_filter.csv` in the same directory. Also set `processing_schema_file` to `v2/database/Processing.avsc`. Then run, from the top of the repository:

```bash
apptainer run -B /mnt /path/to/watchdog_latest.sif
python v2/bin/database_watchdog.py my_watchdog.yaml
```

You can start it during the search or afterwards.

---

## Step 12: Look at the Results

The fold plots and tables are in `<output_dir>/<target>/<start time>/<beam>/fold`. See [Results](README.md#results) for the whole layout.

To view all folds in CandyJar, add the `apsuse.meta` file of your observation before you run the search:

```yaml
candyjar: /path/to/apsuse.meta
```

This writes `candyjar.tar.gz`, with all plots and PICS scores.
