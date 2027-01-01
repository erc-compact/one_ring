// Search for slow pulsars with riptide's fast folding algorithm. PRESTO makes the time series.
process dedisperse {
    tag "${job.key}"
    label 'dedisperse'
    container { params.images.presto }

    input:
    tuple val(job), path(fil)

    output:
    tuple val(job), path(fil), path('time_series'), path('settings.json')

    script:
    """
    cat > settings.json <<'SETTINGS_END'
    ${groovy.json.JsonOutput.toJson(job.search)}
    SETTINGS_END
    dedisperse.py --filterbank ${fil} --settings settings.json --threads ${task.cpus} --output time_series
    """
}

process riptide {
    tag "${job.key}"
    label 'cpu_search'
    container { params.images.riptide }
    publishDir { job.search_dir }, mode: 'copy', pattern: '{candidates.xml,riptide/candidate_*.png}'

    input:
    tuple val(job), path(fil), path(time_series), path(settings)

    output:
    tuple val(job), path(fil), path('candidates.xml'), env(count), emit: candidates
    tuple env(output_dp), env(output_dp_id), env(publish_dir), emit: record
    path 'riptide/*.png', emit: plots, optional: true

    script:
    """
    count=\$(riptide_search.py --time_series ${time_series} --filterbank ${fil} --settings ${settings} \\
             --coherent_dm ${job.coherent_dm} --threads ${task.cpus} --output candidates.xml)

    output_dp=candidates.xml
    output_dp_id=\$(python3 -c 'import uuid; print(uuid.uuid4())')
    publish_dir='${job.search_dir}'
    """
}
