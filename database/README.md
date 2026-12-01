# 数据库备份说明

## 文件

- `medicalinfo_full.sql.zip`：MySQL 数据库 `medicalinfo` 的完整逻辑备份（mysqldump 导出），压缩包内含 `medicalinfo_full.sql`。

## 数据库内容与规模（导出时实测）

| 表 | 行数 | 归属 |
|---|---:|---|
| `cases` | 328 | 原医疗系统（未改动） |
| `cases_backup_20261124` | 344 | 医疗去重前备份 |
| `cases_snapshot` / `data_versions` | 0 | 原系统 |
| `data_sources` | 14 | 原系统 |
| `report_templates` | 1 | 原系统 |
| `sync_log` | 1 | 原系统 |
| `traffic_road_risk` | 99,973 | **交通新增** |
| `traffic_accident_sample` | 784 | **交通新增** |
| `traffic_sync_log` | 4 | **交通新增** |
| `traffic_incoming` | 1 | **交通新增** |

共 11 张表，完整保留表结构、索引、注释与数据。

## 还原方式

前提：本机已有 MySQL 8.0（项目使用端口 3307，root/`med@123456`，见根目录 `.env`）。

```bash
# 1. 解压
unzip medicalinfo_full.sql.zip

# 2. 建库并导入（命令行会提示输入密码）
mysql -h 127.0.0.1 -P 3307 -u root -p -e "CREATE DATABASE IF NOT EXISTS medicalinfo DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"
mysql -h 127.0.0.1 -P 3307 -u root -p medicalinfo < medicalinfo_full.sql
```

导入后验证：

```bash
mysql -h 127.0.0.1 -P 3307 -u root -p -e "USE medicalinfo; SELECT COUNT(*) FROM traffic_road_risk; SELECT COUNT(*) FROM traffic_accident_sample; SELECT COUNT(*) FROM cases;"
# 期望：99973 / 784 / 328
```

## 两种重建途径（任选其一）

1. **直接用本备份**（推荐，最快）：按上面步骤导入，得到与开发时完全一致的库。
2. **从 CSV 重建**：clone 仓库后执行 `python traffic/init_traffic_db.py`（若存在）或调用 `POST /traffic/sync/full` 从 `data/traffic/` 的 CSV 全量导入，结果一致但需几分钟。

> 说明：备份生成于 2026-12-01，之后若数据库有新增数据，需重新导出覆盖本文件。备份中的 `traffic_incoming` 那条记录状态为 `applied`，不影响使用。
