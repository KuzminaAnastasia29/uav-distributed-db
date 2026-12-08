-- ==========================================
-- УЗЕЛ 1: СЕНСОР "ПІВНІЧ" (Локальная БД)
-- ==========================================
CREATE SCHEMA IF NOT EXISTS node_north;

CREATE TABLE node_north.local_observation (
    observation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sensor_code VARCHAR(30) NOT NULL DEFAULT 'NODE-NORTH-01',
    lat NUMERIC(9, 6) NOT NULL,
    lon NUMERIC(9, 6) NOT NULL,
    altitude_m INT NOT NULL,
    speed_kmh INT NOT NULL,
    raw_signature VARCHAR(50) NOT NULL, -- 'FIXED_WING', 'QUADCOPTER', 'UNKNOWN'
    confidence NUMERIC(4, 2) NOT NULL,
    observed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sync_status VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (sync_status IN ('PENDING', 'SYNCED'))
);

-- ==========================================
-- УЗЕЛ 2: СЕНСОР "ПІВДЕНЬ" (Локальная БД)
-- ==========================================
CREATE SCHEMA IF NOT EXISTS node_south;

CREATE TABLE node_south.local_observation (
    observation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sensor_code VARCHAR(30) NOT NULL DEFAULT 'NODE-SOUTH-01',
    lat NUMERIC(9, 6) NOT NULL,
    lon NUMERIC(9, 6) NOT NULL,
    altitude_m INT NOT NULL,
    speed_kmh INT NOT NULL,
    raw_signature VARCHAR(50) NOT NULL,
    confidence NUMERIC(4, 2) NOT NULL,
    observed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sync_status VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (sync_status IN ('PENDING', 'SYNCED'))
);

-- ==========================================
-- ЦЕНТРАЛЬНЫЙ УЗЕЛ: КОМАНДНЫЙ ПУНКТ
-- ==========================================
CREATE SCHEMA IF NOT EXISTS central_command;

-- Справочник операторов
CREATE TABLE central_command.operator (
    operator_id SERIAL PRIMARY KEY,
    full_name VARCHAR(150) NOT NULL,
    rank_title VARCHAR(50) NOT NULL
);

-- Справочник подразделений реагирования
CREATE TABLE central_command.response_unit (
    unit_id SERIAL PRIMARY KEY,
    unit_name VARCHAR(100) NOT NULL,
    unit_type VARCHAR(50) NOT NULL, -- 'РЕБ', 'МВГ', 'ППО'
    status VARCHAR(20) NOT NULL DEFAULT 'READY'
);

-- Объединенные трассы (объекты)
CREATE TABLE central_command.track (
    track_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    object_class VARCHAR(50) NOT NULL,
    avg_confidence NUMERIC(4, 2) NOT NULL,
    last_lat NUMERIC(9, 6) NOT NULL,
    last_lon NUMERIC(9, 6) NOT NULL,
    observations_count INT NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Реплицированные наблюдения со всех узлов
CREATE TABLE central_command.replicated_observation (
    observation_id UUID PRIMARY KEY,
    source_node VARCHAR(30) NOT NULL,
    track_id UUID REFERENCES central_command.track(track_id),
    lat NUMERIC(9, 6) NOT NULL,
    lon NUMERIC(9, 6) NOT NULL,
    confidence NUMERIC(4, 2) NOT NULL,
    observed_at TIMESTAMP NOT NULL,
    synced_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Инциденты
CREATE TABLE central_command.incident (
    incident_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    track_id UUID NOT NULL REFERENCES central_command.track(track_id),
    danger_level VARCHAR(20) NOT NULL CHECK (danger_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    proposed_measure VARCHAR(150) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'NEW' CHECK (status IN ('NEW', 'IN_PROGRESS', 'RESOLVED')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Действия и координация подразделений (история решений)
CREATE TABLE central_command.response_action (
    action_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_id UUID NOT NULL REFERENCES central_command.incident(incident_id),
    operator_id INT NOT NULL REFERENCES central_command.operator(operator_id),
    unit_id INT NOT NULL REFERENCES central_command.response_unit(unit_id),
    decision_text VARCHAR(200) NOT NULL,
    execution_status VARCHAR(20) NOT NULL DEFAULT 'ASSIGNED' CHECK (execution_status IN ('ASSIGNED', 'EXECUTING', 'COMPLETED')),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Стартовые справочные данные
INSERT INTO central_command.operator (full_name, rank_title) VALUES
('Коваленко О.В.', 'Старший оператор'),
('Мельник І.С.', 'Черговий офіцер');

INSERT INTO central_command.response_unit (unit_name, unit_type) VALUES
('Група РЕБ-1 "Щит"', 'РЕБ'),
('МВГ "Сокіл-2"', 'МВГ'),
('Розрахунок ППО-3', 'ППО');