"""交通数据集处理器：清洗 -> 规范化 -> 生成幂等键。

设计目的（课程要求 4：高内聚松耦合 / 策略模式）：
  - 每个数据集一个 Processor 子类，封装各自的清洗规则；
  - 输出统一的 dict 记录（含 record_key），供同步层无差别消费；
  - 同步层不感知 CSV 字段细节，新增数据集只需加一个 Processor。
"""
import hashlib
import os
import uuid

import pandas as pd

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(_PROJECT_ROOT, 'data', 'traffic')


def make_key(*parts) -> str:
    """由业务字段生成稳定幂等键。"""
    raw = '|'.join('' if p is None or pd.isna(p) else str(p) for p in parts)
    return hashlib.md5(raw.encode('utf-8')).hexdigest()


def new_batch_id(prefix: str = 'batch') -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class BaseProcessor:
    dataset_code = None
    csv_name = None
    table = None

    def __init__(self, csv_path=None):
        self.csv_path = csv_path or os.path.join(DATA_DIR, self.csv_subdir, self.csv_name)
        self._batch_id = None

    @property
    def csv_subdir(self):
        raise NotImplementedError

    def read(self) -> pd.DataFrame:
        if not os.path.exists(self.csv_path):
            raise FileNotFoundError(f'数据集文件不存在: {self.csv_path}')
        return pd.read_csv(self.csv_path)

    def clean(self, df: pd.DataFrame) -> pd.DataFrame:
        raise NotImplementedError

    def transform(self, df: pd.DataFrame) -> list[dict]:
        raise NotImplementedError

    def process(self, batch_id=None) -> list[dict]:
        return self.process_frame(self.read(), batch_id)

    def process_frame(self, df: pd.DataFrame, batch_id=None) -> list[dict]:
        """从传入的 DataFrame 清洗（供数据管理模块的上传文件导入复用同一套规则）。"""
        self._batch_id = batch_id or new_batch_id(self.dataset_code)
        raw = df
        cleaned = self.clean(raw)
        rows = self.transform(cleaned)
        self.stats = {
            'source_count': len(raw),
            'valid_count': len(rows),
            'dropped': len(raw) - len(rows),
            'batch_id': self._batch_id,
        }
        return rows


class RoadRiskProcessor(BaseProcessor):
    """数据集 A：道路风险。无缺失，28 条完全重复需去重。"""
    dataset_code = 'road_risk'
    csv_name = 'synthetic_road_accidents_100k.csv'
    csv_subdir = 'synthetic'
    table = 'traffic_road_risk'

    BOOL_COLS = ['road_signs_present', 'public_road', 'holiday', 'school_season']

    def clean(self, df):
        df = df.drop_duplicates().copy()
        for c in self.BOOL_COLS:
            df[c] = df[c].astype(bool).astype(int)
        for c in ['road_type', 'lighting', 'weather', 'time_of_day']:
            df[c] = df[c].astype(str).str.strip().str.lower()
        df['accident_risk'] = pd.to_numeric(df['accident_risk'], errors='coerce').clip(0, 1)
        df = df.dropna(subset=['accident_risk'])
        return df

    def transform(self, df):
        cols = ['road_type', 'num_lanes', 'curvature', 'speed_limit', 'lighting',
                'weather', 'road_signs_present', 'public_road', 'time_of_day',
                'holiday', 'school_season', 'num_reported_accidents', 'accident_risk']
        rows = []
        for r in df[cols].itertuples(index=False, name=None):
            key = make_key(*r)
            rows.append({
                'record_key': key,
                'road_type': r[0], 'num_lanes': int(r[1]), 'curvature': float(r[2]),
                'speed_limit': int(r[3]), 'lighting': r[4], 'weather': r[5],
                'road_signs_present': int(r[6]), 'public_road': int(r[7]),
                'time_of_day': r[8], 'holiday': int(r[9]), 'school_season': int(r[10]),
                'num_reported_accidents': int(r[11]), 'accident_risk': round(float(r[12]), 4),
                'source': 'synthetic_road_accidents_100k',
                'batch_id': self._batch_id,
            })
        return rows


class AccidentSampleProcessor(BaseProcessor):
    """数据集 B：事故预测样本。435 行有缺失，保留标签有效的 798 行并标记质量。"""
    dataset_code = 'accident_sample'
    csv_name = 'dataset_traffic_accident_prediction1.csv'
    csv_subdir = 'prediction'
    table = 'traffic_accident_sample'

    TEXT_COLS = ['Weather', 'Road_Type', 'Time_of_Day', 'Accident_Severity',
                 'Road_Condition', 'Vehicle_Type', 'Road_Light_Condition']
    NUM_COLS = ['Traffic_Density', 'Speed_Limit', 'Number_of_Vehicles',
                'Driver_Alcohol', 'Driver_Age', 'Driver_Experience']

    def clean(self, df):
        df = df.drop_duplicates().copy()
        for c in self.TEXT_COLS:
            df[c] = df[c].astype('string').str.strip()
            df[c] = df[c].replace({'': pd.NA, 'nan': pd.NA, 'None': pd.NA})
        for c in self.NUM_COLS + ['Accident']:
            df[c] = pd.to_numeric(df[c], errors='coerce')
        # 关键：只丢弃标签缺失的记录；特征缺失保留，标记数据质量
        df = df[df['Accident'].isin([0, 1])].copy()
        df['data_quality'] = df.apply(
            lambda r: 'complete' if not r[self.TEXT_COLS + self.NUM_COLS].isna().any()
            else 'partial', axis=1)
        return df

    def transform(self, df):
        rows = []
        for r in df.itertuples(index=False, name=None):
            d = dict(zip(list(df.columns), r))
            key = make_key(*[d[c] for c in df.columns if c != 'data_quality'])
            def num(name, cast=int, default=None):
                v = d.get(name)
                return None if pd.isna(v) else cast(v)
            rows.append({
                'record_key': key,
                'weather': d['Weather'] if pd.notna(d['Weather']) else None,
                'road_type': d['Road_Type'] if pd.notna(d['Road_Type']) else None,
                'time_of_day': d['Time_of_Day'] if pd.notna(d['Time_of_Day']) else None,
                'traffic_density': num('Traffic_Density', float),
                'speed_limit': num('Speed_Limit', int),
                'number_of_vehicles': num('Number_of_Vehicles', int),
                'driver_alcohol': num('Driver_Alcohol', int),
                'accident_severity': d['Accident_Severity'] if pd.notna(d['Accident_Severity']) else None,
                'road_condition': d['Road_Condition'] if pd.notna(d['Road_Condition']) else None,
                'vehicle_type': d['Vehicle_Type'] if pd.notna(d['Vehicle_Type']) else None,
                'driver_age': num('Driver_Age', int),
                'driver_experience': num('Driver_Experience', int),
                'road_light_condition': d['Road_Light_Condition'] if pd.notna(d['Road_Light_Condition']) else None,
                'accident': num('Accident', int),
                'data_quality': d['data_quality'],
                'source': 'traffic_accident_prediction',
                'batch_id': self._batch_id,
            })
        return rows


PROCESSORS = {p.dataset_code: p for p in (RoadRiskProcessor, AccidentSampleProcessor)}
