// Adds synthetic pulsars to the raw data of one beam with INCEPTION, before cleaning.
process inject {
    tag "${beam.key}"
    label 'inject'
    container { params.images.inception }
    publishDir { "${beam.dir}/injection" }, mode: 'copy', pattern: '*.json'

    input:
    tuple val(beam), path(files, stageAs: 'input/*')

    output:
    tuple val(beam), path("${beam.key}_raw.fil"), emit: filterbank
    tuple val(beam), path('injected.json'), emit: truth
    path 'inception_report.json'
    tuple env(output_dp), env(output_dp_id), env(publish_dir), env(tsamp), env(tobs), env(nsamples), env(freq_start_mhz), env(freq_end_mhz), env(tstart), env(tstart_utc), env(nchans), env(nbits), env(metainfo), emit: record

    script:
    def i = beam.inject
    """
    cat > plan_used.json <<'PLAN_END'
    ${groovy.json.JsonOutput.toJson(i.plan)}
    PLAN_END
    inject.py --inception '${i.inception}' --plan plan_used.json --files \$(ls -v input/*) --output ${beam.key}_raw.fil \\
              --ephem '${i.ephem}' --threads ${task.cpus} ${i.noise ? "--noise ${i.noise.join(',')}" : ''}
    rm plan_used.json

    eval "\$(sigproc_header.py ${beam.key}_raw.fil)"
    output_dp=${beam.key}_raw.fil
    output_dp_id=\$(python3 -c 'import uuid; print(uuid.uuid4())')
    publish_dir=\$PWD
    metainfo='synthetic pulsars injected with INCEPTION, seed ${i.plan.psr_global.global_seed}'
    """
}

// Compares the candidates of one search with the pulsars that were injected.
process recover {
    tag "${job.key}"
    label 'small'
    container { params.images.pulsarx }

    input:
    tuple val(job), path(xml), path(truth)

    output:
    path 'recovered.csv', emit: table

    script:
    """
    cat > job.json <<'JOB_END'
    ${groovy.json.JsonOutput.toJson(job.subMap(['beam_key', 'segment', 'search']))}
    JOB_END
    recover.py --candidates ${xml} --injected ${truth} --job job.json --output recovered.csv
    """
}
