-- ============================================================
-- 交通内核 · 数据库表结构（新增，不改动原 cases 医疗表）
-- 目标：为课程要求(2)「数据库实时更新」提供可增量写入的数据底座
-- ============================================================

-- 1. 道路风险事实表（对应数据集 A：synthetic_road_accidents_100k）
CREATE TABLE IF NOT EXISTS traffic_road_risk (
  id BIGINT NOT NULL AUTO_INCREMENT,
  record_key VARCHAR(64) NOT NULL COMMENT '13特征组合MD5，幂等键',
  road_type VARCHAR(20) NOT NULL,
  num_lanes TINYINT NOT NULL,
  curvature DECIMAL(6,3) NOT NULL,
  speed_limit SMALLINT NOT NULL,
  lighting VARCHAR(20) NOT NULL,
  weather VARCHAR(20) NOT NULL,
  road_signs_present TINYINT NOT NULL,
  public_road TINYINT NOT NULL,
  time_of_day VARCHAR(20) NOT NULL,
  holiday TINYINT NOT NULL,
  school_season TINYINT NOT NULL,
  num_reported_accidents SMALLINT NOT NULL,
  accident_risk DECIMAL(5,4) NOT NULL COMMENT '事故发生风险[0,1]',
  source VARCHAR(40) NOT NULL DEFAULT 'synthetic_road_accidents_100k',
  batch_id VARCHAR(64) DEFAULT NULL COMMENT '导入批次',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_record_key (record_key),
  KEY idx_risk (accident_risk),
  KEY idx_weather (weather),
  KEY idx_road_type (road_type),
  KEY idx_updated (updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='道路风险记录表';

-- 2. 事故预测样本表（对应数据集 B：dataset_traffic_accident_prediction1）
CREATE TABLE IF NOT EXISTS traffic_accident_sample (
  id BIGINT NOT NULL AUTO_INCREMENT,
  record_key VARCHAR(64) NOT NULL COMMENT '14字段组合MD5，幂等键',
  weather VARCHAR(30) DEFAULT NULL,
  road_type VARCHAR(30) DEFAULT NULL,
  time_of_day VARCHAR(20) DEFAULT NULL,
  traffic_density DECIMAL(4,2) DEFAULT NULL,
  speed_limit SMALLINT DEFAULT NULL,
  number_of_vehicles SMALLINT DEFAULT NULL,
  driver_alcohol TINYINT DEFAULT NULL,
  accident_severity VARCHAR(20) DEFAULT NULL,
  road_condition VARCHAR(30) DEFAULT NULL,
  vehicle_type VARCHAR(20) DEFAULT NULL,
  driver_age SMALLINT DEFAULT NULL,
  driver_experience SMALLINT DEFAULT NULL,
  road_light_condition VARCHAR(30) DEFAULT NULL,
  accident TINYINT DEFAULT NULL COMMENT '是否发生事故 0/1，缺失为NULL',
  data_quality VARCHAR(20) NOT NULL DEFAULT 'complete' COMMENT 'complete/partial/label_missing',
  source VARCHAR(40) NOT NULL DEFAULT 'traffic_accident_prediction',
  batch_id VARCHAR(64) DEFAULT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_record_key (record_key),
  KEY idx_accident (accident),
  KEY idx_quality (data_quality),
  KEY idx_updated (updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='事故预测样本表';

-- 3. 交通同步日志表（记录每次增量/全量同步的统计，独立不影响原 sync_log）
CREATE TABLE IF NOT EXISTS traffic_sync_log (
  id BIGINT NOT NULL AUTO_INCREMENT,
  batch_id VARCHAR(64) NOT NULL,
  dataset_code VARCHAR(40) NOT NULL COMMENT 'road_risk / accident_sample',
  trigger_type VARCHAR(20) NOT NULL COMMENT 'manual / scheduler / startup',
  status VARCHAR(20) NOT NULL COMMENT 'success / failed / partial',
  source_count INT NOT NULL DEFAULT 0,
  inserted INT NOT NULL DEFAULT 0,
  updated INT NOT NULL DEFAULT 0,
  failed INT NOT NULL DEFAULT 0,
  duration_ms INT NOT NULL DEFAULT 0,
  error_msg VARCHAR(2048) DEFAULT NULL,
  sync_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_dataset_time (dataset_code, sync_time),
  KEY idx_batch (batch_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='交通数据同步日志';

-- 4. 实时数据源队列表（模拟上游增量推送，供实时更新链路消费）
CREATE TABLE IF NOT EXISTS traffic_incoming (
  id BIGINT NOT NULL AUTO_INCREMENT,
  dataset_code VARCHAR(40) NOT NULL,
  payload JSON NOT NULL COMMENT '单条记录JSON',
  record_key VARCHAR(64) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT 'pending / applied / failed',
  error_msg VARCHAR(1024) DEFAULT NULL,
  received_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  applied_at DATETIME DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_dataset_key (dataset_code, record_key),
  KEY idx_status (status, received_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='实时增量数据队列表';
