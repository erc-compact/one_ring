-- Adds what v2 needs to record programs that have no table in the v1 schema. Safe to run twice (MariaDB).
-- v1 keeps working after this, because nothing existing changes.
CREATE TABLE IF NOT EXISTS program (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(255) NOT NULL,               -- inception, presto or riptide
    settings LONGTEXT NOT NULL,               -- all settings, as JSON
    argument_hash VARCHAR(255) NOT NULL,      -- SHA-256 of the settings
    container_image_name VARCHAR(255),
    container_image_version VARCHAR(255),
    container_type VARCHAR(255),
    container_image_id VARCHAR(255),
    KEY (name, argument_hash)
);
ALTER TABLE processing ADD COLUMN IF NOT EXISTS program_id INT NULL;
