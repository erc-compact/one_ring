// RFI cleaning with PulsarX filtool. Also joins the files of one observation.
process clean {
    tag "${beam.key}"
    label 'clean'
    container { params.images.pulsarx }

    input:
    tuple val(beam), path(files, stageAs: 'input/*')

    output:
    tuple val(beam), path("${beam.key}.fil"), emit: filterbank
    tuple env(output_dp), env(output_dp_id), env(publish_dir), env(tsamp), env(tobs), env(nsamples), env(freq_start_mhz), env(freq_end_mhz), env(tstart), env(tstart_utc), env(nchans), env(nbits), emit: record

    script:
    def c = beam.clean
    // Kept filterbanks go straight to the results, so that they are not stored twice. Docker cannot mount the
    // directory of the beam, because its start time has colons.
    def place = params.keep_filterbank ? "${file(params.output_dir).toAbsolutePath()}/filterbanks" : "."
    """
    mkdir -p '${place}'
    filtool -t ${task.cpus} --nbits ${c.nbits} --mean ${c.mean} --std ${c.std} \\
            --td ${c.time_decimation_factor} --fd ${c.freq_decimation_factor} \\
            --telescope ${c.telescope} ${c.rfi_filter ? "-z ${c.rfi_filter}" : ''} ${c.extra_args ?: ''} \\
            -s '${beam.target}' -o '${place}/${beam.key}' -f \$(ls -v input/*)
    mv '${place}/${beam.key}_01.fil' '${place}/${beam.key}.fil'
    [ '${place}' = . ] || ln -sf '${place}/${beam.key}.fil' .

    eval "\$(sigproc_header.py ${beam.key}.fil)"
    output_dp=${beam.key}.fil
    output_dp_id=\$(uuidgen)
    publish_dir=\$(cd '${place}' && pwd)
    """
}
