// Leaves out repeated detections before folding: the same signal at several DMs or in several files of one beam.
process pick {
    tag "${job.key}"
    label 'small'
    container { params.images.pulsarx }
    // Each file goes to the directory of its own search job.
    publishDir "${params.output_dir}", mode: 'copy', pattern: '*.xml', saveAs: { name ->
        def owner = jobs.find { name.startsWith("${it.key}_") && name.length() - it.key.length() <= '_rejected.xml'.length() }
        "${owner.search_dir}/${name}"
    }

    input:
    tuple val(job), val(jobs), path(xmls, stageAs: 'input/?/*')

    output:
    tuple val(jobs), path('*_picked.xml'), env(counts), emit: picked
    path '*_rejected.xml'
    tuple env(output_dp), env(output_dp_id), env(publish_dir), emit: record

    script:
    def files = [xmls].flatten().join(' ')
    def dirs = jobs.collect { "${it.search_dir} ${it.search_dir}" }.join(' ')
    """
    counts=\$(pick.py ${files} --names ${jobs.key.join(' ')} \\
            --period_tolerance ${job.fold.period_tolerance} --dm_tolerance ${job.fold.dm_tolerance})
    output_dp=''; output_dp_id=''
    for name in ${jobs.key.join(' ')}; do
        output_dp+=" \${name}_picked.xml \${name}_rejected.xml"
        output_dp_id+=" \$(uuidgen) \$(uuidgen)"
    done
    publish_dir='${dirs}'
    """
}
