// Fourier domain acceleration and jerk search: PRESTO on CPUs, or PrestoZL on a GPU.
def search_script(job, fil, threads) {
    """
    cat > settings.json <<'SETTINGS_END'
    ${groovy.json.JsonOutput.toJson(job.search)}
    SETTINGS_END
    count=\$(presto_search.py --filterbank ${fil} --settings settings.json --coherent_dm ${job.coherent_dm} \\
             --threads ${threads} --output candidates.xml)

    output_dp=candidates.xml
    output_dp_id=\$(python3 -c 'import uuid; print(uuid.uuid4())')
    publish_dir='${job.search_dir}'
    """
}

process presto {
    tag "${job.key}"
    label 'cpu_search'
    container { params.images.presto }
    publishDir { job.search_dir }, mode: 'copy', pattern: 'candidates.xml'

    input:
    tuple val(job), path(fil)

    output:
    tuple val(job), path(fil), path('candidates.xml'), env(count), emit: candidates
    tuple env(output_dp), env(output_dp_id), env(publish_dir), emit: record

    script:
    search_script(job, fil, task.cpus)
}

process prestozl {
    tag "${job.key}"
    label 'gpu'
    container { params.images.prestozl }
    publishDir { job.search_dir }, mode: 'copy', pattern: 'candidates.xml'

    input:
    tuple val(job), path(fil)

    output:
    tuple val(job), path(fil), path('candidates.xml'), env(count), emit: candidates
    tuple env(output_dp), env(output_dp_id), env(publish_dir), emit: record

    script:
    search_script(job, fil, task.cpus)
}
