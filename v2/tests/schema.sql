-- The parts of the One Ring database that v2 uses, for testing with an empty MariaDB.
-- Condensed from the July 2025 schema: types and keys match, foreign keys are left out.
CREATE TABLE project (id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(255), description VARCHAR(255));
CREATE TABLE telescope LIKE project;
CREATE TABLE beam_type LIKE project;
CREATE TABLE hardware (id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(255), job_scheduler VARCHAR(255), description VARCHAR(255));
CREATE TABLE file_type (id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(255) NOT NULL, description VARCHAR(255),
    context ENUM('Antenna','Beam','General') NOT NULL DEFAULT 'General');
CREATE TABLE target (id INT AUTO_INCREMENT PRIMARY KEY, target_name VARCHAR(255), ra VARCHAR(255), `dec` VARCHAR(255),
    notes VARCHAR(255), project_id INT);
CREATE TABLE pointing (id INT AUTO_INCREMENT PRIMARY KEY, utc_start DATETIME, tobs DECIMAL(20,10), nchans_raw INT, freq_band VARCHAR(255),
    target_id INT, freq_start_mhz DECIMAL(20,10), freq_end_mhz DECIMAL(20,10), tsamp_raw DECIMAL(20,10), telescope_id INT, receiver VARCHAR(255));
CREATE TABLE beam (id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(255), ra_str VARCHAR(255), dec_str VARCHAR(255), pointing_id INT,
    beam_type_id INT, beam_config_id INT, tsamp DECIMAL(20,10), is_coherent TINYINT);
CREATE TABLE pipeline (id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(255), description VARCHAR(255), github_repo_name VARCHAR(255),
    github_commit_hash VARCHAR(255), github_branch VARCHAR(255));
CREATE TABLE filtool (id INT AUTO_INCREMENT PRIMARY KEY, rfi_filter VARCHAR(255), zap_string VARCHAR(255), filplan VARCHAR(255),
    telescope_name VARCHAR(255), threads INT, nbits INT, mean DECIMAL(20,10), std DECIMAL(20,10), time_decimation_factor INT,
    freq_decimation_factor INT, extra_args TEXT, argument_hash VARCHAR(255), container_image_name VARCHAR(255),
    container_image_version VARCHAR(255), container_type VARCHAR(255), container_image_id VARCHAR(255));
CREATE TABLE peasoup (id INT AUTO_INCREMENT PRIMARY KEY, start_sample BIGINT, nsamples BIGINT, fft_size BIGINT, acc_start DECIMAL(20,10),
    acc_end DECIMAL(20,10), min_freq DECIMAL(20,10), max_freq DECIMAL(20,10), acc_pulse_width DECIMAL(20,10), dm_pulse_width DECIMAL(20,10),
    coherent_dm DECIMAL(20,10), dm_start DECIMAL(20,10), dm_end DECIMAL(20,10), dm_step DECIMAL(20,10), min_snr DECIMAL(20,10),
    ram_limit_gb DECIMAL(20,10), nharmonics INT, ngpus INT, total_cands_limit INT, accel_tol DECIMAL(20,10), birdie_list TEXT, chan_mask TEXT,
    extra_args TEXT, argument_hash VARCHAR(255), container_image_name VARCHAR(255), container_image_version VARCHAR(255),
    container_type VARCHAR(255), container_image_id VARCHAR(255), keplerian_template_bank_id INT);
CREATE TABLE pulsarx (id INT AUTO_INCREMENT PRIMARY KEY, nsubband INT, subint_length INT, clfd_q_value DECIMAL(20,10), rfi_filter VARCHAR(255),
    extra_args TEXT, folding_algorithm VARCHAR(255), custom_nbin_plan VARCHAR(255), template_file VARCHAR(255), template_path VARCHAR(255), avoid_folding_file TEXT, avoid_folding_filehash CHAR(64),
    pepoch DECIMAL(20,10), start_frac DECIMAL(20,10), end_frac DECIMAL(20,10), nbins_high INT, nbins_low INT, threads INT,
    argument_hash VARCHAR(255), container_image_name VARCHAR(255), container_image_version VARCHAR(255), container_type VARCHAR(255),
    container_image_id VARCHAR(255));
CREATE TABLE keplerian_template_bank (id INT AUTO_INCREMENT PRIMARY KEY, technique VARCHAR(255), tobs_hr DECIMAL(20,10), coverage DECIMAL(20,10),
    mismatch DECIMAL(20,10), spin_period_max_ms DECIMAL(20,10), pb_min_hr DECIMAL(20,10), pb_max_hr DECIMAL(20,10), pulsar_mass_min DECIMAL(20,10),
    companion_mass_max DECIMAL(20,10), inclination_angle_fraction DECIMAL(20,10), orb_phase_min DECIMAL(20,10), orb_phase_max DECIMAL(20,10),
    long_periastron_min DECIMAL(20,10), long_periastron_max DECIMAL(20,10), ecc_min DECIMAL(20,10), ecc_max DECIMAL(20,10), total_templates BIGINT,
    filename VARCHAR(255), filepath TEXT, filehash CHAR(64), argument_hash VARCHAR(255));
CREATE TABLE candidate_filter (id INT AUTO_INCREMENT PRIMARY KEY, type VARCHAR(255), name VARCHAR(255), filename VARCHAR(255), filepath TEXT,
    filehash CHAR(64), description VARCHAR(255), container_image_name VARCHAR(255), container_image_version VARCHAR(255),
    container_type VARCHAR(255), container_image_id VARCHAR(255), extra_args TEXT);
CREATE TABLE data_product (id BINARY(16) PRIMARY KEY, beam_id INT NOT NULL, file_type_id INT NOT NULL, filename VARCHAR(255), filepath TEXT,
    filehash CHAR(64), available TINYINT, upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP, metainfo VARCHAR(255), locked TINYINT, utc_start DATETIME,
    tsamp DECIMAL(20,10), tobs DECIMAL(20,10), nsamples BIGINT, freq_start_mhz DECIMAL(20,10), freq_end_mhz DECIMAL(20,10), hardware_id INT,
    mjd_start DECIMAL(20,10), fft_size BIGINT, nchans INT, nbits INT, coherent_dm DECIMAL(20,10), subband_dm DECIMAL(20,10),
    created_by_session_id VARCHAR(36), created_by_task_id INT, created_by_run_name VARCHAR(255));
CREATE TABLE processing (session_id VARCHAR(36) NOT NULL, task_id INT NOT NULL, run_name VARCHAR(255) NOT NULL, pipeline_id INT, hardware_id INT,
    submit_time DATETIME, start_time DATETIME, end_time DATETIME, process_status VARCHAR(255), attempt_number INT, max_attempts INT,
    workdir VARCHAR(255), peasoup_id INT, pulsarx_id INT, prepfold_id INT, filtool_id INT, circular_orbit_search_id INT,
    elliptical_orbit_search_id INT, rfifind_id INT, candidate_filter_id INT, execution_order INT, program_name VARCHAR(255),
    PRIMARY KEY (session_id, task_id, run_name));
CREATE TABLE processing_dp_inputs (dp_id BINARY(16), session_id VARCHAR(36), task_id INT, run_name VARCHAR(255),
    PRIMARY KEY (dp_id, session_id, task_id, run_name));
CREATE TABLE search_candidate (id BINARY(16) PRIMARY KEY, spin_period_ms DECIMAL(20,10), dm FLOAT, pdot DECIMAL(20,15), acc DECIMAL(20,15),
    pdotdot DECIMAL(20,15), jerk DECIMAL(20,15), pb DECIMAL(20,15), a1 DECIMAL(20,15), phi DECIMAL(20,15), t0 DECIMAL(20,15),
    omega DECIMAL(20,15), ecc DECIMAL(20,15), snr FLOAT, ddm_count_ratio FLOAT, ddm_snr_ratio FLOAT, nassoc INT, nh INT, candidate_filter_id INT,
    dp_id BINARY(16), candidate_id_in_file INT, segment_start_sample BIGINT, segment_nsamples BIGINT, segment_pepoch DECIMAL(20,10),
    segment_fft_size BIGINT, created_by_run_name VARCHAR(255));
CREATE TABLE fold_candidate (
    id BINARY(16) PRIMARY KEY, spin_period_ms VARCHAR(255), spin_period_ms_error VARCHAR(255), dm FLOAT, dm_error FLOAT, pdot VARCHAR(255), pdot_error VARCHAR(255), pdotdot VARCHAR(255), pdotdot_error VARCHAR(255), acc VARCHAR(255), acc_error VARCHAR(255), jerk VARCHAR(255), jerk_error VARCHAR(255), pb VARCHAR(255), a1 VARCHAR(255), phi VARCHAR(255), t0 VARCHAR(255), omega VARCHAR(255), ecc VARCHAR(255), boxcar_width_ms VARCHAR(255), duty_cycle FLOAT, fold_snr FLOAT, search_candidate_id BINARY(16), dp_id BINARY(16), candidate_filter_id INT, batch_name VARCHAR(255));
CREATE TABLE candidate_tracker (
    id BINARY(16) PRIMARY KEY, search_candidate_id BINARY(16), fold_candidate_id BINARY(16), candidate_filter_id INT, value FLOAT);
