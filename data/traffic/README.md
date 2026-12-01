# 交通数据集说明

本目录存放项目由医疗领域扩展为交通事故风险预测所使用的两份 Kaggle 数据集，均于 2026-12-01 下载并实测字段。

## 数据集 A：Simulated Roads Accident（主数据集）

- 文件：`synthetic/synthetic_road_accidents_100k.csv`（10 万行，完整版），另附 `10k`/`2k` 规模用于开发调试
- 字段：13 列，目标变量 `accident_risk` 为 0–1 连续值，表示事故发生概率
- 质量：零缺失，分布均衡
- 来源：Kaggle <https://www.kaggle.com/datasets/ianktoo/simulated-roads-accident-data>
- 许可：CC0 公共领域，可自由使用、修改与再分发
- 关联竞赛：Kaggle Playground Series S5E10 "Predicting Road Accident Risk"（<https://www.kaggle.com/competitions/playground-series-s5e10>）

## 数据集 B：Traffic Accident Prediction（备选数据集）

- 文件：`prediction/dataset_traffic_accident_prediction1.csv`（840 行）
- 字段：14 列，目标变量 `Accident` 为 0/1 二分类
- 质量：每列 42 行缺失，限速字段存在 213 等异常值，仅作教学对比
- 来源：Kaggle <https://www.kaggle.com/datasets/denkuznetz/traffic-accident-prediction>
- 许可：Apache 2.0

## 使用说明

字段字典、数据处理与系统应用方式见项目根目录 `docs/交通数据集与处理应用说明.docx`。

两份数据均不含经纬度，不能用于真实地图热力分析；地图子界面需另配带坐标的开放数据，并按合规要求选用腾讯、高德、百度或天地图等国内合规地图服务。
