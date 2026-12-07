-- Schema einer frischen Upstream-Installation v0.2.4.7 (Juni 2026), erzeugt mit deren init_db().
CREATE TABLE active_print_spoolman (
	id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	archive_id INTEGER NOT NULL, 
	filament_usage JSON NOT NULL, 
	ams_trays JSON NOT NULL, 
	slot_to_tray JSON, 
	layer_usage JSON, 
	filament_properties JSON, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_printer_archive UNIQUE (printer_id, archive_id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE, 
	FOREIGN KEY(archive_id) REFERENCES print_archives (id) ON DELETE CASCADE
);
CREATE TABLE ams_labels (
	id INTEGER NOT NULL, 
	ams_serial_number VARCHAR(50) NOT NULL, 
	ams_id INTEGER, 
	label VARCHAR(100) NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_ams_label_serial UNIQUE (ams_serial_number)
);
CREATE TABLE ams_sensor_history (
	id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	ams_id INTEGER NOT NULL, 
	humidity FLOAT, 
	humidity_raw FLOAT, 
	temperature FLOAT, 
	recorded_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE
);
CREATE TABLE api_keys (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	key_hash VARCHAR(255) NOT NULL, 
	key_prefix VARCHAR(20) NOT NULL, 
	user_id INTEGER, 
	can_queue BOOLEAN NOT NULL, 
	can_control_printer BOOLEAN NOT NULL, 
	can_read_status BOOLEAN NOT NULL, 
	can_manage_library BOOLEAN NOT NULL, 
	can_manage_inventory BOOLEAN NOT NULL, 
	can_access_cloud BOOLEAN NOT NULL, 
	can_update_energy_cost BOOLEAN NOT NULL, 
	printer_ids JSON, 
	enabled BOOLEAN NOT NULL, 
	last_used DATETIME, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	expires_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE VIRTUAL TABLE archive_fts USING fts5(
                    print_name,
                    filename,
                    tags,
                    notes,
                    designer,
                    filament_type,
                    content='print_archives',
                    content_rowid='id'
                );
CREATE TABLE auth_ephemeral_tokens (
	id INTEGER NOT NULL, 
	token VARCHAR(128) NOT NULL, 
	token_type VARCHAR(20) NOT NULL, 
	username VARCHAR(150), 
	provider_id INTEGER, 
	nonce VARCHAR(128), 
	code_verifier VARCHAR(128), 
	challenge_id VARCHAR(128), 
	expires_at DATETIME NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE auth_rate_limit_events (
	id INTEGER NOT NULL, 
	username VARCHAR(150) NOT NULL, 
	event_type VARCHAR(20) NOT NULL, 
	occurred_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE bug_reports (
	id INTEGER NOT NULL, 
	description TEXT NOT NULL, 
	reporter_email VARCHAR(255), 
	github_issue_number INTEGER, 
	github_issue_url VARCHAR(500), 
	status VARCHAR(20) NOT NULL, 
	error_message TEXT, 
	email_sent BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE color_catalog (
	id INTEGER NOT NULL, 
	manufacturer VARCHAR(200) NOT NULL, 
	color_name VARCHAR(200) NOT NULL, 
	hex_color VARCHAR(9) NOT NULL, 
	material VARCHAR(100), 
	is_default BOOLEAN NOT NULL, 
	extra_colors VARCHAR(255), 
	effect_type VARCHAR(20), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE external_links (
	id INTEGER NOT NULL, 
	name VARCHAR(50) NOT NULL, 
	url VARCHAR(500) NOT NULL, 
	icon VARCHAR(50) NOT NULL, 
	custom_icon VARCHAR(255), 
	open_in_new_tab BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE filament_shopping_list (
	id INTEGER NOT NULL, 
	material VARCHAR(50) NOT NULL, 
	subtype VARCHAR(50), 
	brand VARCHAR(100), 
	quantity_spools INTEGER NOT NULL, 
	note VARCHAR(500), 
	status VARCHAR(20) NOT NULL, 
	purchased_at DATETIME, 
	added_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE filament_sku_settings (
	id INTEGER NOT NULL, 
	material VARCHAR(50) NOT NULL, 
	subtype VARCHAR(50), 
	brand VARCHAR(100), 
	lead_time_days INTEGER NOT NULL, 
	safety_margin_value INTEGER NOT NULL, 
	safety_margin_unit VARCHAR(10) NOT NULL, 
	alerts_snoozed BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_filament_sku UNIQUE (material, subtype, brand)
);
CREATE TABLE filaments (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	type VARCHAR(50) NOT NULL, 
	brand VARCHAR(100), 
	color VARCHAR(50), 
	color_hex VARCHAR(7), 
	cost_per_kg FLOAT NOT NULL, 
	spool_weight_g FLOAT NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	density FLOAT, 
	print_temp_min INTEGER, 
	print_temp_max INTEGER, 
	bed_temp_min INTEGER, 
	bed_temp_max INTEGER, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE github_backup_config (
	id INTEGER NOT NULL, 
	repository_url VARCHAR(500) NOT NULL, 
	access_token TEXT NOT NULL, 
	branch VARCHAR(100) NOT NULL, 
	provider VARCHAR(30) NOT NULL, 
	allow_insecure_http BOOLEAN NOT NULL, 
	schedule_enabled BOOLEAN NOT NULL, 
	schedule_type VARCHAR(20) NOT NULL, 
	schedule_cron VARCHAR(100), 
	backup_kprofiles BOOLEAN NOT NULL, 
	backup_cloud_profiles BOOLEAN NOT NULL, 
	backup_settings BOOLEAN NOT NULL, 
	backup_spools BOOLEAN NOT NULL, 
	backup_archives BOOLEAN NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	last_backup_at DATETIME, 
	last_backup_status VARCHAR(20), 
	last_backup_message TEXT, 
	last_backup_commit_sha VARCHAR(40), 
	next_scheduled_run DATETIME, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE github_backup_logs (
	id INTEGER NOT NULL, 
	config_id INTEGER NOT NULL, 
	started_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	completed_at DATETIME, 
	status VARCHAR(20) NOT NULL, 
	"trigger" VARCHAR(20) NOT NULL, 
	commit_sha VARCHAR(40), 
	files_changed INTEGER NOT NULL, 
	error_message TEXT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(config_id) REFERENCES github_backup_config (id) ON DELETE CASCADE
);
CREATE TABLE groups (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	description VARCHAR(500), 
	permissions JSON NOT NULL, 
	is_system BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE kprofile_notes (
	id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	setting_id VARCHAR(100) NOT NULL, 
	note TEXT NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE
);
CREATE TABLE library_files (
	id INTEGER NOT NULL, 
	folder_id INTEGER, 
	project_id INTEGER, 
	is_external BOOLEAN NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	file_path VARCHAR(500) NOT NULL, 
	file_type VARCHAR(10) NOT NULL, 
	file_size INTEGER NOT NULL, 
	file_hash VARCHAR(64), 
	thumbnail_path VARCHAR(500), 
	file_metadata JSON, 
	print_count INTEGER NOT NULL, 
	last_printed_at DATETIME, 
	notes TEXT, 
	source_type VARCHAR(32), 
	source_url VARCHAR(512), 
	created_by_id INTEGER, 
	deleted_at DATETIME, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(folder_id) REFERENCES library_folders (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE TABLE library_folders (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	parent_id INTEGER, 
	is_external BOOLEAN NOT NULL, 
	external_readonly BOOLEAN NOT NULL, 
	external_show_hidden BOOLEAN NOT NULL, 
	external_path VARCHAR(500), 
	project_id INTEGER, 
	archive_id INTEGER, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(parent_id) REFERENCES library_folders (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	FOREIGN KEY(archive_id) REFERENCES print_archives (id) ON DELETE SET NULL
);
CREATE TABLE local_presets (
	id INTEGER NOT NULL, 
	name VARCHAR(300) NOT NULL, 
	preset_type VARCHAR(20) NOT NULL, 
	source VARCHAR(50) NOT NULL, 
	filament_type VARCHAR(50), 
	filament_vendor VARCHAR(200), 
	nozzle_temp_min INTEGER, 
	nozzle_temp_max INTEGER, 
	pressure_advance VARCHAR(50), 
	default_filament_colour VARCHAR(50), 
	filament_cost VARCHAR(50), 
	filament_density VARCHAR(50), 
	compatible_printers TEXT, 
	setting TEXT NOT NULL, 
	inherits VARCHAR(300), 
	version VARCHAR(50), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE long_lived_tokens (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	lookup_prefix VARCHAR(8) NOT NULL, 
	secret_hash VARCHAR(255) NOT NULL, 
	scope VARCHAR(32) NOT NULL, 
	expires_at DATETIME NOT NULL, 
	last_used_at DATETIME, 
	revoked_at DATETIME, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE maintenance_history (
	id INTEGER NOT NULL, 
	printer_maintenance_id INTEGER NOT NULL, 
	performed_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	hours_at_maintenance FLOAT NOT NULL, 
	notes TEXT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(printer_maintenance_id) REFERENCES printer_maintenance (id) ON DELETE CASCADE
);
CREATE TABLE maintenance_types (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	description TEXT, 
	default_interval_hours FLOAT NOT NULL, 
	interval_type VARCHAR(20) NOT NULL, 
	icon VARCHAR(50), 
	wiki_url VARCHAR(500), 
	is_system BOOLEAN NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE notification_digest_queue (
	id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	event_type VARCHAR(50) NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	message TEXT NOT NULL, 
	printer_id INTEGER, 
	printer_name VARCHAR(100), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(provider_id) REFERENCES notification_providers (id) ON DELETE CASCADE, 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE SET NULL
);
CREATE TABLE notification_logs (
	id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	event_type VARCHAR(50) NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	message TEXT NOT NULL, 
	success BOOLEAN, 
	error_message TEXT, 
	printer_id INTEGER, 
	printer_name VARCHAR(100), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(provider_id) REFERENCES notification_providers (id) ON DELETE CASCADE, 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE SET NULL
);
CREATE TABLE notification_providers (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	provider_type VARCHAR(50) NOT NULL, 
	enabled BOOLEAN, 
	config TEXT NOT NULL, 
	on_print_start BOOLEAN, 
	on_print_complete BOOLEAN, 
	on_print_failed BOOLEAN, 
	on_print_stopped BOOLEAN, 
	on_print_progress BOOLEAN, 
	on_print_missing_spool_assignment BOOLEAN, 
	on_printer_offline BOOLEAN, 
	on_printer_error BOOLEAN, 
	on_filament_low BOOLEAN, 
	on_maintenance_due BOOLEAN, 
	on_ams_humidity_high BOOLEAN, 
	on_ams_temperature_high BOOLEAN, 
	on_ams_ht_humidity_high BOOLEAN, 
	on_ams_ht_temperature_high BOOLEAN, 
	on_plate_not_empty BOOLEAN, 
	on_bed_cooled BOOLEAN, 
	on_first_layer_complete BOOLEAN, 
	on_stock_reorder_alert BOOLEAN, 
	on_stock_break_alert BOOLEAN, 
	on_queue_job_added BOOLEAN, 
	on_queue_job_assigned BOOLEAN, 
	on_queue_job_started BOOLEAN, 
	on_queue_job_waiting BOOLEAN, 
	on_queue_job_skipped BOOLEAN, 
	on_queue_job_failed BOOLEAN, 
	on_queue_completed BOOLEAN, 
	quiet_hours_enabled BOOLEAN, 
	quiet_hours_start VARCHAR(5), 
	quiet_hours_end VARCHAR(5), 
	daily_digest_enabled BOOLEAN, 
	daily_digest_time VARCHAR(5), 
	printer_id INTEGER, 
	last_success DATETIME, 
	last_error TEXT, 
	last_error_at DATETIME, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE SET NULL
);
CREATE TABLE notification_templates (
	id INTEGER NOT NULL, 
	event_type VARCHAR(50) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	title_template TEXT NOT NULL, 
	body_template TEXT NOT NULL, 
	is_default BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (event_type)
);
CREATE TABLE oidc_providers (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	issuer_url VARCHAR(500) NOT NULL, 
	client_id VARCHAR(255) NOT NULL, 
	client_secret VARCHAR(512) NOT NULL, 
	scopes VARCHAR(500) NOT NULL, 
	is_enabled BOOLEAN NOT NULL, 
	auto_create_users BOOLEAN NOT NULL, 
	auto_link_existing_accounts BOOLEAN NOT NULL, 
	email_claim VARCHAR(64) NOT NULL, 
	require_email_verified BOOLEAN NOT NULL, 
	default_group_id INTEGER, 
	icon_url TEXT, 
	icon_data BLOB, 
	icon_content_type VARCHAR(20), 
	icon_etag VARCHAR(64), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_auto_link_requires_verified_email_claim CHECK (auto_link_existing_accounts = FALSE OR email_claim != 'email' OR require_email_verified = TRUE), 
	CONSTRAINT ck_oidc_icon_triplet_co_null CHECK ((icon_data IS NULL) = (icon_content_type IS NULL) AND (icon_content_type IS NULL) = (icon_etag IS NULL)), 
	UNIQUE (name), 
	FOREIGN KEY(default_group_id) REFERENCES groups (id) ON DELETE SET NULL
);
CREATE TABLE orca_base_profiles (
	id INTEGER NOT NULL, 
	name VARCHAR(300) NOT NULL, 
	profile_type VARCHAR(20) NOT NULL, 
	setting TEXT NOT NULL, 
	fetched_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE pending_uploads (
	id INTEGER NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	file_path VARCHAR(500) NOT NULL, 
	file_size INTEGER NOT NULL, 
	metadata_print_name VARCHAR(255), 
	source_ip VARCHAR(45), 
	status VARCHAR(20) NOT NULL, 
	tags TEXT, 
	notes TEXT, 
	project_id INTEGER, 
	archived_id INTEGER, 
	uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	archived_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	FOREIGN KEY(archived_id) REFERENCES print_archives (id) ON DELETE SET NULL
);
CREATE TABLE print_archives (
	id INTEGER NOT NULL, 
	printer_id INTEGER, 
	project_id INTEGER, 
	filename VARCHAR(255) NOT NULL, 
	file_path VARCHAR(500) NOT NULL, 
	file_size INTEGER NOT NULL, 
	content_hash VARCHAR(64), 
	thumbnail_path VARCHAR(500), 
	timelapse_path VARCHAR(500), 
	bambuddy_forced_timelapse BOOLEAN DEFAULT '0' NOT NULL, 
	source_3mf_path VARCHAR(500), 
	f3d_path VARCHAR(500), 
	print_name VARCHAR(255), 
	print_time_seconds INTEGER, 
	filament_used_grams FLOAT, 
	filament_type VARCHAR(50), 
	filament_color VARCHAR(200), 
	layer_height FLOAT, 
	total_layers INTEGER, 
	nozzle_diameter FLOAT, 
	bed_temperature INTEGER, 
	bed_type VARCHAR(64), 
	nozzle_temperature INTEGER, 
	sliced_for_model VARCHAR(50), 
	status VARCHAR(20) NOT NULL, 
	started_at DATETIME, 
	completed_at DATETIME, 
	subtask_id VARCHAR(64), 
	extra_data JSON, 
	makerworld_url VARCHAR(500), 
	designer VARCHAR(255), 
	external_url VARCHAR(500), 
	is_favorite BOOLEAN NOT NULL, 
	tags TEXT, 
	notes TEXT, 
	cost FLOAT, 
	photos JSON, 
	failure_reason VARCHAR(100), 
	quantity INTEGER NOT NULL, 
	energy_kwh FLOAT, 
	energy_cost FLOAT, 
	energy_start_kwh FLOAT, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	deleted_at DATETIME, 
	created_by_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE TABLE print_batches (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	archive_id INTEGER, 
	library_file_id INTEGER, 
	quantity INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	created_by_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(archive_id) REFERENCES print_archives (id) ON DELETE SET NULL, 
	FOREIGN KEY(library_file_id) REFERENCES library_files (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE TABLE print_log_entries (
	id INTEGER NOT NULL, 
	archive_id INTEGER, 
	print_name VARCHAR(255), 
	printer_name VARCHAR(255), 
	printer_id INTEGER, 
	status VARCHAR(20) NOT NULL, 
	started_at DATETIME, 
	completed_at DATETIME, 
	duration_seconds INTEGER, 
	filament_type VARCHAR(50), 
	filament_color VARCHAR(50), 
	filament_used_grams FLOAT, 
	cost FLOAT, 
	energy_kwh FLOAT, 
	energy_cost FLOAT, 
	failure_reason VARCHAR(100), 
	thumbnail_path VARCHAR(500), 
	created_by_id INTEGER, 
	created_by_username VARCHAR(100), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(archive_id) REFERENCES print_archives (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE TABLE print_queue (
	id INTEGER NOT NULL, 
	printer_id INTEGER, 
	target_model VARCHAR(50), 
	target_location VARCHAR(100), 
	required_filament_types TEXT, 
	waiting_reason TEXT, 
	archive_id INTEGER, 
	library_file_id INTEGER, 
	project_id INTEGER, 
	batch_id INTEGER, 
	position INTEGER NOT NULL, 
	scheduled_time DATETIME, 
	manual_start BOOLEAN NOT NULL, 
	require_previous_success BOOLEAN NOT NULL, 
	auto_off_after BOOLEAN NOT NULL, 
	ams_mapping TEXT, 
	filament_overrides TEXT, 
	plate_id INTEGER, 
	print_time_seconds INTEGER, 
	been_jumped BOOLEAN NOT NULL, 
	gcode_injection BOOLEAN NOT NULL, 
	bed_levelling BOOLEAN NOT NULL, 
	flow_cali BOOLEAN NOT NULL, 
	vibration_cali BOOLEAN NOT NULL, 
	layer_inspect BOOLEAN NOT NULL, 
	timelapse BOOLEAN NOT NULL, 
	use_ams BOOLEAN NOT NULL, 
	nozzle_offset_cali BOOLEAN NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	filament_short BOOLEAN NOT NULL, 
	skip_filament_check BOOLEAN NOT NULL, 
	started_at DATETIME, 
	completed_at DATETIME, 
	error_message TEXT, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	created_by_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE, 
	FOREIGN KEY(archive_id) REFERENCES print_archives (id) ON DELETE CASCADE, 
	FOREIGN KEY(library_file_id) REFERENCES library_files (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	FOREIGN KEY(batch_id) REFERENCES print_batches (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE TABLE printer_maintenance (
	id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	maintenance_type_id INTEGER NOT NULL, 
	custom_interval_hours FLOAT, 
	custom_interval_type VARCHAR(20), 
	enabled BOOLEAN NOT NULL, 
	last_performed_at DATETIME, 
	last_performed_hours FLOAT NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE, 
	FOREIGN KEY(maintenance_type_id) REFERENCES maintenance_types (id) ON DELETE CASCADE
);
CREATE TABLE printers (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	serial_number VARCHAR(50) NOT NULL, 
	ip_address VARCHAR(253) NOT NULL, 
	access_code VARCHAR(20) NOT NULL, 
	model VARCHAR(50), 
	location VARCHAR(100), 
	nozzle_count INTEGER NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	auto_archive BOOLEAN NOT NULL, 
	print_hours_offset FLOAT NOT NULL, 
	runtime_seconds INTEGER NOT NULL, 
	last_runtime_update DATETIME, 
	external_camera_url VARCHAR(500), 
	external_camera_type VARCHAR(20), 
	external_camera_enabled BOOLEAN NOT NULL, 
	external_camera_snapshot_url VARCHAR(500), 
	camera_rotation INTEGER NOT NULL, 
	plate_detection_enabled BOOLEAN NOT NULL, 
	plate_detection_roi_x FLOAT, 
	plate_detection_roi_y FLOAT, 
	plate_detection_roi_w FLOAT, 
	plate_detection_roi_h FLOAT, 
	awaiting_plate_clear BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (serial_number)
);
CREATE TABLE project_bom_items (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	quantity_needed INTEGER NOT NULL, 
	quantity_acquired INTEGER NOT NULL, 
	unit_price FLOAT, 
	sourcing_url VARCHAR(512), 
	archive_id INTEGER, 
	stl_filename VARCHAR(255), 
	remarks TEXT, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
	FOREIGN KEY(archive_id) REFERENCES print_archives (id) ON DELETE SET NULL
);
CREATE TABLE projects (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	description TEXT, 
	color VARCHAR(20), 
	status VARCHAR(20) NOT NULL, 
	url VARCHAR(2048), 
	cover_image_filename VARCHAR(255), 
	target_count INTEGER, 
	target_parts_count INTEGER, 
	notes TEXT, 
	attachments JSON, 
	tags TEXT, 
	due_date DATETIME, 
	priority VARCHAR(20) NOT NULL, 
	budget FLOAT, 
	is_template BOOLEAN NOT NULL, 
	template_source_id INTEGER, 
	parent_id INTEGER, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(parent_id) REFERENCES projects (id)
);
CREATE TABLE settings (
	id INTEGER NOT NULL, 
	"key" VARCHAR(100) NOT NULL, 
	value TEXT NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE slot_preset_mappings (
	id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	ams_id INTEGER NOT NULL, 
	tray_id INTEGER NOT NULL, 
	preset_id VARCHAR(100) NOT NULL, 
	preset_name VARCHAR(200) NOT NULL, 
	preset_source VARCHAR(20) NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_slot_preset UNIQUE (printer_id, ams_id, tray_id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE
);
CREATE TABLE smart_plug_energy_snapshots (
	id INTEGER NOT NULL, 
	plug_id INTEGER NOT NULL, 
	recorded_at DATETIME NOT NULL, 
	lifetime_kwh FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(plug_id) REFERENCES smart_plugs (id) ON DELETE CASCADE
);
CREATE TABLE smart_plugs (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	ip_address VARCHAR(45), 
	plug_type VARCHAR(20) NOT NULL, 
	ha_entity_id VARCHAR(100), 
	ha_power_entity VARCHAR(100), 
	ha_energy_today_entity VARCHAR(100), 
	ha_energy_total_entity VARCHAR(100), 
	mqtt_topic VARCHAR(200), 
	mqtt_power_topic VARCHAR(200), 
	mqtt_power_path VARCHAR(100), 
	mqtt_power_multiplier FLOAT NOT NULL, 
	mqtt_energy_topic VARCHAR(200), 
	mqtt_energy_path VARCHAR(100), 
	mqtt_energy_multiplier FLOAT NOT NULL, 
	mqtt_state_topic VARCHAR(200), 
	mqtt_state_path VARCHAR(100), 
	mqtt_state_on_value VARCHAR(50), 
	mqtt_multiplier FLOAT NOT NULL, 
	rest_on_url VARCHAR(500), 
	rest_on_body TEXT, 
	rest_off_url VARCHAR(500), 
	rest_off_body TEXT, 
	rest_method VARCHAR(10), 
	rest_headers TEXT, 
	rest_status_url VARCHAR(500), 
	rest_status_path VARCHAR(200), 
	rest_status_on_value VARCHAR(50), 
	rest_power_url VARCHAR(500), 
	rest_power_path VARCHAR(200), 
	rest_power_multiplier FLOAT DEFAULT '1.0' NOT NULL, 
	rest_energy_url VARCHAR(500), 
	rest_energy_path VARCHAR(200), 
	rest_energy_multiplier FLOAT DEFAULT '1.0' NOT NULL, 
	printer_id INTEGER, 
	enabled BOOLEAN NOT NULL, 
	auto_on BOOLEAN NOT NULL, 
	auto_off BOOLEAN NOT NULL, 
	auto_off_persistent BOOLEAN NOT NULL, 
	off_delay_mode VARCHAR(20) NOT NULL, 
	off_delay_minutes INTEGER NOT NULL, 
	off_temp_threshold INTEGER NOT NULL, 
	auto_off_after_drying BOOLEAN DEFAULT '0' NOT NULL, 
	off_delay_after_drying_minutes INTEGER DEFAULT '10' NOT NULL, 
	username VARCHAR(50), 
	password VARCHAR(100), 
	power_alert_enabled BOOLEAN NOT NULL, 
	power_alert_high FLOAT, 
	power_alert_low FLOAT, 
	power_alert_last_triggered DATETIME, 
	schedule_enabled BOOLEAN NOT NULL, 
	schedule_on_time VARCHAR(5), 
	schedule_off_time VARCHAR(5), 
	show_in_switchbar BOOLEAN NOT NULL, 
	show_on_printer_card BOOLEAN NOT NULL, 
	last_state VARCHAR(10), 
	last_checked DATETIME, 
	auto_off_executed BOOLEAN NOT NULL, 
	auto_off_pending BOOLEAN NOT NULL, 
	auto_off_pending_since DATETIME, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE SET NULL
);
CREATE TABLE spool (
	id INTEGER NOT NULL, 
	material VARCHAR(50) NOT NULL, 
	subtype VARCHAR(50), 
	color_name VARCHAR(100), 
	rgba VARCHAR(8), 
	extra_colors VARCHAR(255), 
	effect_type VARCHAR(20), 
	brand VARCHAR(100), 
	label_weight INTEGER NOT NULL, 
	core_weight INTEGER NOT NULL, 
	core_weight_catalog_id INTEGER, 
	weight_used FLOAT NOT NULL, 
	weight_used_baseline FLOAT NOT NULL, 
	weight_locked BOOLEAN NOT NULL, 
	last_scale_weight INTEGER, 
	last_weighed_at DATETIME, 
	slicer_filament VARCHAR(50), 
	slicer_filament_name VARCHAR(100), 
	nozzle_temp_min INTEGER, 
	nozzle_temp_max INTEGER, 
	note VARCHAR(500), 
	added_full BOOLEAN, 
	category VARCHAR(50), 
	low_stock_threshold_pct INTEGER, 
	cost_per_kg FLOAT, 
	storage_location VARCHAR(255), 
	last_used DATETIME, 
	encode_time DATETIME, 
	tag_uid VARCHAR(32), 
	tray_uuid VARCHAR(32), 
	data_origin VARCHAR(20), 
	tag_type VARCHAR(20), 
	archived_at DATETIME, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE spool_assignment (
	id INTEGER NOT NULL, 
	spool_id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	ams_id INTEGER NOT NULL, 
	tray_id INTEGER NOT NULL, 
	fingerprint_color VARCHAR(8), 
	fingerprint_type VARCHAR(50), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (printer_id, ams_id, tray_id), 
	FOREIGN KEY(spool_id) REFERENCES spool (id) ON DELETE CASCADE, 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE
);
CREATE TABLE spool_catalog (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	weight INTEGER NOT NULL, 
	is_default BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE spool_k_profile (
	id INTEGER NOT NULL, 
	spool_id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	extruder INTEGER NOT NULL, 
	nozzle_diameter VARCHAR(10) NOT NULL, 
	nozzle_type VARCHAR(50), 
	k_value FLOAT NOT NULL, 
	name VARCHAR(100), 
	cali_idx INTEGER, 
	setting_id VARCHAR(50), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(spool_id) REFERENCES spool (id) ON DELETE CASCADE, 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE
);
CREATE TABLE spool_usage_history (
	id INTEGER NOT NULL, 
	spool_id INTEGER NOT NULL, 
	printer_id INTEGER, 
	print_name VARCHAR(500), 
	archive_id INTEGER, 
	weight_used FLOAT NOT NULL, 
	percent_used INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	cost FLOAT, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(spool_id) REFERENCES spool (id) ON DELETE CASCADE, 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE SET NULL, 
	FOREIGN KEY(archive_id) REFERENCES print_archives (id)
);
CREATE TABLE spoolbuddy_devices (
	id INTEGER NOT NULL, 
	device_id VARCHAR(50) NOT NULL, 
	hostname VARCHAR(100) NOT NULL, 
	ip_address VARCHAR(45) NOT NULL, 
	firmware_version VARCHAR(20), 
	has_nfc BOOLEAN NOT NULL, 
	has_scale BOOLEAN NOT NULL, 
	tare_offset INTEGER NOT NULL, 
	calibration_factor FLOAT NOT NULL, 
	nfc_reader_type VARCHAR(20), 
	nfc_connection VARCHAR(20), 
	backend_url VARCHAR(255), 
	display_brightness INTEGER NOT NULL, 
	display_blank_timeout INTEGER NOT NULL, 
	has_backlight BOOLEAN NOT NULL, 
	last_calibrated_at DATETIME, 
	last_seen DATETIME, 
	pending_command VARCHAR(50), 
	pending_write_payload TEXT, 
	update_status VARCHAR(20), 
	update_message VARCHAR(255), 
	pending_system_payload TEXT, 
	nfc_ok BOOLEAN NOT NULL, 
	scale_ok BOOLEAN NOT NULL, 
	uptime_s INTEGER NOT NULL, 
	system_stats TEXT, 
	ssh_host_key TEXT, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE spoolman_k_profile (
	id INTEGER NOT NULL, 
	spoolman_spool_id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	extruder INTEGER NOT NULL, 
	nozzle_diameter VARCHAR(10) NOT NULL, 
	nozzle_type VARCHAR(50), 
	k_value FLOAT NOT NULL, 
	name VARCHAR(100), 
	cali_idx INTEGER, 
	setting_id VARCHAR(50), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (spoolman_spool_id, printer_id, extruder, nozzle_diameter), 
	CONSTRAINT ck_extruder_range CHECK (extruder >= 0 AND extruder <= 1), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE
);
CREATE TABLE spoolman_slot_assignments (
	id INTEGER NOT NULL, 
	printer_id INTEGER NOT NULL, 
	ams_id INTEGER NOT NULL, 
	tray_id INTEGER NOT NULL, 
	spoolman_spool_id INTEGER NOT NULL, 
	assigned_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_slot_assignment UNIQUE (printer_id, ams_id, tray_id), 
	CONSTRAINT ck_ams_id_range CHECK ((ams_id >= 0 AND ams_id <= 7) OR (ams_id >= 128 AND ams_id <= 191) OR ams_id = 255), 
	CONSTRAINT ck_tray_id_range CHECK (tray_id >= 0 AND tray_id <= 3), 
	FOREIGN KEY(printer_id) REFERENCES printers (id) ON DELETE CASCADE
);
CREATE TABLE user_email_preferences (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	notify_print_start BOOLEAN NOT NULL, 
	notify_print_complete BOOLEAN NOT NULL, 
	notify_print_failed BOOLEAN NOT NULL, 
	notify_print_stopped BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE user_groups (
	user_id INTEGER NOT NULL, 
	group_id INTEGER NOT NULL, 
	PRIMARY KEY (user_id, group_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(group_id) REFERENCES groups (id) ON DELETE CASCADE
);
CREATE TABLE user_oidc_links (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	provider_user_id VARCHAR(500) NOT NULL, 
	provider_email VARCHAR(255), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_oidc_link_provider_sub UNIQUE (provider_id, provider_user_id), 
	CONSTRAINT uq_oidc_link_user_provider UNIQUE (user_id, provider_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(provider_id) REFERENCES oidc_providers (id) ON DELETE CASCADE
);
CREATE TABLE user_otp_codes (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	code_hash VARCHAR(255) NOT NULL, 
	attempts INTEGER NOT NULL, 
	used BOOLEAN NOT NULL, 
	expires_at DATETIME NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE user_totp (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	secret VARCHAR(512) NOT NULL, 
	is_enabled BOOLEAN NOT NULL, 
	backup_codes_json TEXT, 
	last_totp_counter BIGINT, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE users (
	id INTEGER NOT NULL, 
	username VARCHAR(100) NOT NULL, 
	email VARCHAR(255), 
	password_hash VARCHAR(255), 
	role VARCHAR(20) NOT NULL, 
	auth_source VARCHAR(20) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	password_changed_at DATETIME, 
	cloud_token VARCHAR(500), 
	cloud_email VARCHAR(255), 
	cloud_region VARCHAR(10), 
	orca_cloud_token VARCHAR(2000), 
	orca_cloud_refresh_token VARCHAR(128), 
	orca_cloud_expires_at DATETIME, 
	orca_cloud_email VARCHAR(255), 
	orca_cloud_user_id VARCHAR(64), 
	orca_cloud_pending_verifier VARCHAR(64), 
	orca_cloud_pending_state VARCHAR(32), 
	orca_cloud_pending_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE virtual_printers (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	mode VARCHAR(20) NOT NULL, 
	auto_dispatch BOOLEAN DEFAULT 'true' NOT NULL, 
	queue_force_color_match BOOLEAN DEFAULT 'false' NOT NULL, 
	model VARCHAR(50), 
	access_code VARCHAR(8), 
	target_printer_id INTEGER, 
	bind_ip VARCHAR(45), 
	remote_interface_ip VARCHAR(45), 
	tailscale_disabled BOOLEAN DEFAULT 'true' NOT NULL, 
	serial_suffix VARCHAR(9) NOT NULL, 
	position INTEGER NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(target_printer_id) REFERENCES printers (id) ON DELETE SET NULL
);
CREATE INDEX ix_ams_history_printer_ams_time ON ams_sensor_history (printer_id, ams_id, recorded_at);
CREATE INDEX ix_ams_sensor_history_recorded_at ON ams_sensor_history (recorded_at);
CREATE INDEX ix_api_keys_user_id ON api_keys (user_id);
CREATE UNIQUE INDEX ix_auth_ephemeral_tokens_token ON auth_ephemeral_tokens (token);
CREATE INDEX ix_auth_rate_limit_events_username ON auth_rate_limit_events (username);
CREATE UNIQUE INDEX ix_groups_name ON groups (name);
CREATE UNIQUE INDEX ix_kprofile_notes_printer_setting ON kprofile_notes (printer_id, setting_id);
CREATE INDEX ix_library_files_deleted_at ON library_files (deleted_at);
CREATE INDEX ix_library_files_source_url ON library_files (source_url);
CREATE INDEX ix_long_lived_tokens_lookup_prefix ON long_lived_tokens (lookup_prefix);
CREATE INDEX ix_long_lived_tokens_user_id ON long_lived_tokens (user_id);
CREATE INDEX ix_notification_digest_queue_created_at ON notification_digest_queue (created_at);
CREATE INDEX ix_notification_digest_queue_id ON notification_digest_queue (id);
CREATE INDEX ix_notification_logs_created_at ON notification_logs (created_at);
CREATE INDEX ix_notification_logs_id ON notification_logs (id);
CREATE INDEX ix_notification_providers_id ON notification_providers (id);
CREATE INDEX ix_notification_templates_id ON notification_templates (id);
CREATE UNIQUE INDEX ix_orca_base_profiles_name ON orca_base_profiles (name);
CREATE INDEX ix_plug_energy_snapshots_plug_time ON smart_plug_energy_snapshots (plug_id, recorded_at);
CREATE INDEX ix_print_archives_deleted_at ON print_archives (deleted_at);
CREATE INDEX ix_print_log_entries_archive_id ON print_log_entries (archive_id);
CREATE UNIQUE INDEX ix_settings_key ON settings ("key");
CREATE INDEX ix_slot_assignment_spool ON spoolman_slot_assignments (spoolman_spool_id);
CREATE UNIQUE INDEX ix_spoolbuddy_devices_device_id ON spoolbuddy_devices (device_id);
CREATE INDEX ix_spoolman_k_profile_spool ON spoolman_k_profile (spoolman_spool_id);
CREATE INDEX ix_user_email_preferences_id ON user_email_preferences (id);
CREATE UNIQUE INDEX ix_user_email_preferences_user_id ON user_email_preferences (user_id);
CREATE INDEX ix_user_oidc_links_provider_id ON user_oidc_links (provider_id);
CREATE INDEX ix_user_oidc_links_user_id ON user_oidc_links (user_id);
CREATE INDEX ix_user_otp_codes_user_id ON user_otp_codes (user_id);
CREATE UNIQUE INDEX ix_user_totp_user_id ON user_totp (user_id);
CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE UNIQUE INDEX ix_users_username ON users (username);
CREATE UNIQUE INDEX uq_oidc_link_provider_sub ON user_oidc_links (provider_id, provider_user_id);
CREATE UNIQUE INDEX uq_oidc_link_user_provider ON user_oidc_links (user_id, provider_id);
CREATE TRIGGER archive_fts_delete AFTER DELETE ON print_archives BEGIN
                    INSERT INTO archive_fts(archive_fts, rowid, print_name, filename, tags, notes, designer, filament_type)
                    VALUES ('delete', old.id, old.print_name, old.filename, old.tags, old.notes, old.designer, old.filament_type);
                END;
CREATE TRIGGER archive_fts_insert AFTER INSERT ON print_archives BEGIN
                    INSERT INTO archive_fts(rowid, print_name, filename, tags, notes, designer, filament_type)
                    VALUES (new.id, new.print_name, new.filename, new.tags, new.notes, new.designer, new.filament_type);
                END;
CREATE TRIGGER archive_fts_update AFTER UPDATE ON print_archives BEGIN
                    INSERT INTO archive_fts(archive_fts, rowid, print_name, filename, tags, notes, designer, filament_type)
                    VALUES ('delete', old.id, old.print_name, old.filename, old.tags, old.notes, old.designer, old.filament_type);
                    INSERT INTO archive_fts(rowid, print_name, filename, tags, notes, designer, filament_type)
                    VALUES (new.id, new.print_name, new.filename, new.tags, new.notes, new.designer, new.filament_type);
                END;
CREATE TRIGGER trg_filament_sku_settings_updated_at
               AFTER UPDATE ON filament_sku_settings FOR EACH ROW
               BEGIN
                 UPDATE filament_sku_settings SET updated_at = CURRENT_TIMESTAMP WHERE id = OLD.id;
               END;
