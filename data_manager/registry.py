"""数据集注册表（开闭原则 / 策略模式的登记中心）。

新增一个可管理数据集，只需在此登记一项 + 提供一个查询/导入策略，
服务层与 API 层无需修改。所有数据集的元信息集中于此，避免散落硬编码。
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DatasetSpec:
    code: str                 # 数据集代号（API 参数）
    label: str                # 中文名
    table: str                # 物理表
    source: str               # 数据来源链路：crawler / traffic_realtime
    columns: tuple            # 可查询/导出字段
    filters: dict = field(default_factory=dict)   # 查询参数 -> (SQL 列, 匹配方式)
    sort_column: str = 'id'
    traffic_code: str = None  # 若属于交通数据集，对应 traffic.PROCESSORS 的 key


# 匹配方式：eq=精确 / like=模糊 / gte=大于等于 / lte=小于等于
DATASETS = {
    'cases': DatasetSpec(
        code='cases', label='医疗病例（爬虫采集）', table='cases',
        source='crawler',
        columns=('id', 'type', 'gender', 'age', 'time', 'docName',
                 'docHospital', 'department', 'detailUrl', 'illDuration', 'allergy'),
        filters={
            'type': ('type', 'eq'), 'gender': ('gender', 'eq'),
            'hospital': ('docHospital', 'like'), 'department': ('department', 'like'),
            'keyword': ('docName', 'like'), 'start_date': ('time', 'gte'),
            'end_date': ('time', 'lte'),
        },
        sort_column='id',
    ),
    'road_risk': DatasetSpec(
        code='road_risk', label='道路风险（交通实时更新）', table='traffic_road_risk',
        source='traffic_realtime', traffic_code='road_risk',
        columns=('id', 'road_type', 'num_lanes', 'curvature', 'speed_limit', 'lighting',
                 'weather', 'road_signs_present', 'public_road', 'time_of_day',
                 'holiday', 'school_season', 'num_reported_accidents',
                 'accident_risk', 'source', 'batch_id', 'updated_at'),
        filters={
            'road_type': ('road_type', 'eq'), 'weather': ('weather', 'eq'),
            'lighting': ('lighting', 'eq'), 'time_of_day': ('time_of_day', 'eq'),
            'min_risk': ('accident_risk', 'gte'), 'max_risk': ('accident_risk', 'lte'),
        },
        sort_column='accident_risk',
    ),
    'accident_sample': DatasetSpec(
        code='accident_sample', label='事故预测样本（交通实时更新）',
        table='traffic_accident_sample',
        source='traffic_realtime', traffic_code='accident_sample',
        columns=('id', 'weather', 'road_type', 'time_of_day', 'traffic_density',
                 'speed_limit', 'number_of_vehicles', 'driver_alcohol',
                 'accident_severity', 'road_condition', 'vehicle_type',
                 'driver_age', 'driver_experience', 'road_light_condition',
                 'accident', 'data_quality', 'source', 'batch_id', 'updated_at'),
        filters={
            'weather': ('weather', 'eq'), 'road_type': ('road_type', 'eq'),
            'time_of_day': ('time_of_day', 'eq'), 'accident': ('accident', 'eq'),
            'data_quality': ('data_quality', 'eq'),
        },
        sort_column='id',
    ),
}


def get_spec(code):
    return DATASETS.get(code)


def all_specs():
    return list(DATASETS.values())
