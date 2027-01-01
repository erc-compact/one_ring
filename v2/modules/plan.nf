// Checks the YAML settings, reads the file headers and lists every beam and search job.
// With 'database: true' it also registers them and uses the database's ids.
process plan {
    label 'small'
    container { params.database && !params.check ? params.images.sql : params.images.pulsarx }
    publishDir "${params.output_dir}", mode: 'copy', pattern: 'plan.json', enabled: !params.check
    cache false      // input files are only named in the settings, so always look at them again

    input:
    val settings
    val output_dir

    output:
    path 'plan.json', emit: json
    path 'summary.txt', emit: summary

    script:
    """
    cat > settings.json <<'SETTINGS_END'
    ${settings}
    SETTINGS_END
    plan.py --settings settings.json --output plan.json --output_dir '${output_dir}' \\
            --launch_dir '${workflow.launchDir}' --repo_dir '${projectDir}/..' \\
            --commit '${workflow.commitId ?: ''}' > summary.txt
    """
}
