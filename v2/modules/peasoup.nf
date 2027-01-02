// GPU acceleration or orbital template bank search with peasoup.
process peasoup {
    tag "${job.key}"
    label 'gpu'
    container { params.images.peasoup }
    publishDir { job.search_dir }, mode: 'copy', pattern: 'candidates.xml'

    input:
    tuple val(job), path(fil)

    output:
    tuple val(job), path(fil), path('candidates.xml'), env(count), emit: candidates
    tuple env(output_dp), env(output_dp_id), env(publish_dir), emit: record

    script:
    def s = job.search
    // peasoup option -> our setting
    def options = [
        '--acc_start': s.acc_start, '--acc_end': s.acc_end, '--acc_tol': s.accel_tol,
        '--acc_pulse_width': s.acc_pulse_width, '--dm_pulse_width': s.dm_pulse_width,
        '-m': s.min_snr, '--nharmonics': s.nharmonics, '--limit': s.total_cands_limit,
        '--min_freq': s.min_freq, '--max_freq': s.max_freq, '--ram_limit_gb': s.ram_limit_gb,
        '--keplerian_template_bank_file': s.keplerian_template_bank,
        '-z': s.birdie_list, '-k': s.chan_mask,
        '--fft_size': s.fft_size, '--start_sample': s.start_sample, '--nsamples': s.nsamples
    ].findAll { option, value -> value != null }.collect { option, value -> "${option} ${value}" }.join(' ')
    """
    printf '%s\\n' ${s.dms.join(' ')} > dm_list.txt
    peasoup -p -t ${s.ngpus} -i ${fil} --cdm ${job.coherent_dm} ${options} ${s.extra_args ?: ''} \\
            --dm_file dm_list.txt -o peasoup_output/
    count=\$(candidates.py tag peasoup_output/overview.xml candidates.xml)

    output_dp=candidates.xml
    output_dp_id=\$(python -c 'import uuid; print(uuid.uuid4())')
    publish_dir='${job.search_dir}'
    """
}
