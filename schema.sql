-- ============================================================================
-- Skema Database MySQL / MariaDB untuk Aplikasi Cacti MRTG Graph Checker
-- Kompatibel dengan XAMPP, Laragon, MySQL Server 5.7/8.0+, dan MariaDB 10+
-- Catatan: Tabel juga otomatis dibuat oleh aplikasi GUI saat klik
--          "Inisialisasi / Buat Tabel Otomatis" di menu Pengaturan Database.
-- ============================================================================

CREATE DATABASE IF NOT EXISTS `mrtg_checker_db`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `mrtg_checker_db`;

-- 1. Tabel Master Status MRTG Pelanggan (1 baris unik per kode CRT)
CREATE TABLE IF NOT EXISTS `mrtg_customers` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `crt_code` VARCHAR(50) NOT NULL,
    `wo_number` VARCHAR(50) DEFAULT NULL,
    `customer_name` VARCHAR(255) DEFAULT NULL,
    `site_description` VARCHAR(500) DEFAULT NULL,
    `service_type` VARCHAR(100) DEFAULT NULL,
    `bandwidth` VARCHAR(50) DEFAULT NULL,
    `wo_start_time` VARCHAR(50) DEFAULT NULL,
    `wo_end_time` VARCHAR(50) DEFAULT NULL,
    `pic_engineer` VARCHAR(100) DEFAULT NULL,
    `status_mrtg` VARCHAR(50) NOT NULL DEFAULT 'BELUM DICEK',
    `error_detail` TEXT DEFAULT NULL,
    `cacti_url` VARCHAR(255) DEFAULT NULL,
    `checked_by` VARCHAR(100) DEFAULT NULL,
    `last_checked_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY `uk_crt_code` (`crt_code`),
    KEY `idx_status_mrtg` (`status_mrtg`),
    KEY `idx_wo_number` (`wo_number`),
    KEY `idx_pic_engineer` (`pic_engineer`),
    KEY `idx_last_checked_at` (`last_checked_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Tabel Riwayat / Log Pengecekan Batch
CREATE TABLE IF NOT EXISTS `mrtg_check_logs` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `batch_id` VARCHAR(64) NOT NULL,
    `source_name` VARCHAR(255) DEFAULT NULL,
    `crt_code` VARCHAR(50) NOT NULL,
    `wo_number` VARCHAR(50) DEFAULT NULL,
    `customer_name` VARCHAR(255) DEFAULT NULL,
    `status_mrtg` VARCHAR(50) NOT NULL,
    `checked_by` VARCHAR(100) DEFAULT NULL,
    `checked_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
    KEY `idx_batch_id` (`batch_id`),
    KEY `idx_log_crt_code` (`crt_code`),
    KEY `idx_checked_at` (`checked_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
