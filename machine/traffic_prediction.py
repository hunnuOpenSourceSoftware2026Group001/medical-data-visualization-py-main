"""Member 4: read-only traffic training and cached inference."""
from pathlib import Path
import argparse
import json
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestRegressor
from sklearn.neural_network import MLPRegressor
from sklearn.metrics import mean_squared_error, r2_score

ROOT = Path(__file__).resolve().parent / 'traffic_models'
SPECS = {
    'regression': ('traffic_road_risk', 'accident_risk',
        ['num_lanes', 'curvature', 'speed_limit', 'road_signs_present', 'public_road', 'holiday', 'school_season', 'num_reported_accidents'],
        ['road_type', 'lighting', 'weather', 'time_of_day']),
    'classification': ('traffic_accident_sample', 'accident',
        ['traffic_density', 'speed_limit', 'number_of_vehicles', 'driver_alcohol', 'driver_age', 'driver_experience'],
        ['weather', 'road_type', 'time_of_day', 'road_condition', 'vehicle_type', 'road_light_condition'])}

CATEGORIES = {
    'regression': {'road_type': ['highway', 'rural', 'urban'], 'lighting': ['daylight', 'dim', 'night'],
        'weather': ['clear', 'foggy', 'rainy'], 'time_of_day': ['afternoon', 'evening', 'morning']},
    'classification': {'weather': ['clear', 'foggy', 'rainy', 'snowy', 'stormy'],
        'road_type': ['city road', 'highway', 'mountain road', 'rural road'],
        'time_of_day': ['afternoon', 'evening', 'morning', 'night'],
        'road_condition': ['dry', 'icy', 'under construction', 'wet'],
        'vehicle_type': ['bus', 'car', 'motorcycle', 'truck'],
        'road_light_condition': ['artificial light', 'daylight', 'no light']},
}
BOUNDS = {
    'regression': {'num_lanes': [1, 4], 'curvature': [0, 1], 'speed_limit': [25, 70],
        'road_signs_present': [0, 1], 'public_road': [0, 1], 'holiday': [0, 1],
        'school_season': [0, 1], 'num_reported_accidents': [0, 10]},
    'classification': {'traffic_density': [0, 2], 'speed_limit': [30, 120],
        'number_of_vehicles': [1, 20], 'driver_alcohol': [0, 1], 'driver_age': [18, 100],
        'driver_experience': [0, 80]},
}


def input_schema(task):
    _, _, nums, cats = SPECS[task]
    example = {col: values[0] for col, values in CATEGORIES[task].items()}
    example.update({col: (lo+hi)//2 for col, (lo, hi) in BOUNDS[task].items()})
    if task == 'regression':
        example.update(curvature=.2, speed_limit=50, num_reported_accidents=1, public_road=1, school_season=1)
    else:
        example.update(speed_limit=60, number_of_vehicles=3, driver_age=40, driver_experience=20, vehicle_type='car')
    return {'numeric': nums, 'categorical': cats, 'bounds': BOUNDS[task],
        'categories': CATEGORIES[task], 'example': example,
        'integer': [col for col in nums if col != 'curvature']}


def read_data(task):
    from utils.db_config import get_db_connection
    table, target, nums, cats = SPECS[task]
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT id,' + ','.join(nums + cats + [target]) + ' FROM ' + table +
                        (" WHERE data_quality='complete'" if task == 'classification' else '') + ' ORDER BY id')
            return pd.DataFrame(cur.fetchall(), columns=['id'] + nums + cats + [target])
    finally:
        conn.close()


def clean(frame, task):
    frame = frame.copy()
    _, _, nums, cats = SPECS[task]
    for col in nums:
        frame[col] = pd.to_numeric(frame[col], errors='raise')
    if not np.isfinite(frame[nums].to_numpy(dtype=float)).all():
        raise ValueError('数值特征必须完整且为有限数值')
    frame['speed_limit'] = frame['speed_limit'].clip(*(BOUNDS[task]['speed_limit']))
    for col in cats:
        if frame[col].isna().any():
            raise ValueError('类别特征不能为空')
        frame[col] = frame[col].astype(str).str.strip().str.lower()
        if frame[col].eq('').any():
            raise ValueError('类别特征不能为空')
    return frame


class ThresholdClassifier:
    """Persist validation-selected decision threshold with the pipeline."""
    def __init__(self, model, threshold):
        self.model, self.threshold = model, float(threshold)
        self.classes_ = model.classes_
    def predict_proba(self, frame):
        return self.model.predict_proba(frame)
    def predict(self, frame):
        return (self.predict_proba(frame)[:, 1] >= self.threshold).astype(int)


def train(task, output=ROOT):
    if task == 'classification':
        from machine.traffic_classification import run
        return run(read_data(task), output)
    frame = clean(read_data(task), task)
    _, target, nums, cats = SPECS[task]
    frame = frame.drop_duplicates(subset=nums + cats + [target])
    y = pd.to_numeric(frame[target], errors='raise')
    if not np.isfinite(y).all() or not y.between(0, 1).all():
        raise ValueError('标签超出范围')
    if task == 'classification' and set(y.unique()) != {0, 1}:
        raise ValueError('分类训练需要两个类别')
    train_df, test_df = train_test_split(frame, test_size=.2, random_state=42,
        stratify=y if task == 'classification' else None)
    baseline = RandomForestRegressor(n_estimators=80, max_depth=14, random_state=42, n_jobs=-1)
    neural = MLPRegressor(hidden_layer_sizes=(64, 32), max_iter=200, early_stopping=True, validation_fraction=.2, random_state=42)
    report = {'task': task, 'source': 'MySQL SELECT', 'seed': 42, 'train_rows': len(train_df), 'test_rows': len(test_df), 'models': {}}
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for name, estimator in [('baseline', baseline), ('mlp', neural)]:
        prep = ColumnTransformer([('numeric', StandardScaler(), nums), ('category', OneHotEncoder(handle_unknown='ignore', sparse_output=False), cats)])
        model = make_pipeline(prep, estimator)
        model.fit(train_df[nums + cats], train_df[target])
        predicted = model.predict(test_df[nums + cats])
        truth = test_df[target]
        mse = mean_squared_error(truth, predicted)
        metrics = {'mse': mse, 'rmse': float(np.sqrt(mse)), 'r2': r2_score(truth, predicted)}
        report['models'][name] = metrics
        if name == 'mlp':
            report['loss_curve'] = estimator.loss_curve_
            report['validation_scores'] = estimator.validation_scores_
            # Atomic replacement: workers keep the previous model until restart.
            tmp = output / (task + '.tmp')
            joblib.dump(model, tmp)
            os.replace(tmp, output / (task + '.joblib'))
    (output / (task + '.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    axes[0].plot(report['loss_curve']); axes[0].set_title('MLP training loss')
    axes[1].plot(report['validation_scores']); axes[1].set_title('MLP validation score')
    fig.tight_layout(); fig.savefig(output / (task + '.png')); plt.close(fig)
    return report


def predict(model, task, features):
    _, _, nums, cats = SPECS[task]
    if not isinstance(features, dict) or set(features) != set(nums + cats):
        raise ValueError('features 必须包含且仅包含: ' + ', '.join(nums + cats))
    # Reject unsupported online inputs instead of silently clipping them.
    for col, (lo, hi) in BOUNDS[task].items():
        value = features[col]
        if isinstance(value, (dict, list, str)) or value is None:
            raise ValueError('数值特征必须为JSON数字')
        value = float(value)
        if not np.isfinite(value) or not lo <= value <= hi:
            raise ValueError('数值特征超出支持范围')
        if col != 'curvature' and value != int(value):
            raise ValueError('计数与枚举数值必须为整数')
    for col, values in CATEGORIES[task].items():
        if not isinstance(features[col], str) or features[col].strip().lower() not in values:
            raise ValueError('未知类别')
    frame = clean(pd.DataFrame([features]), task)
    if task == 'classification':
        prob = float(model.predict_proba(frame)[0][list(model.classes_).index(1)])
        label = int(prob >= getattr(model, 'threshold', .5))
        return {'accident': label, 'accident_probability': prob,
            'confidence': prob if label else 1-prob, 'confidence_note': '所预测类别的模型概率，未经概率校准',
            'threshold': float(getattr(model, 'threshold', .5)),
            'model_name': getattr(model, 'model_name_', 'mlp'),
            'quality': getattr(model, 'quality_', {'accepted': False, 'warning': '尚未评估发布资格'})}
    return {'risk': float(np.clip(model.predict(frame)[0], 0, 1)), 'confidence': None, 'confidence_note': '回归模型未估计预测区间'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--task', choices=list(SPECS) + ['all'], default='all')
    parser.add_argument('--output', type=Path, default=ROOT)
    args = parser.parse_args()
    for task in SPECS if args.task == 'all' else [args.task]:
        # Import canonical module so joblib never persists __main__ class paths.
        from machine.traffic_prediction import train as canonical_train
        report = canonical_train(task, args.output)
        print(json.dumps({k: report[k] for k in ['task', 'models']}, ensure_ascii=False))


def similar_records(task, features, limit=5):
    """Read-only nearest records using scaled numeric distance (not causal similarity)."""
    from utils.db_config import get_db_connection
    table, target, nums, cats = SPECS[task]
    row = clean(pd.DataFrame([features]), task).iloc[0]
    terms = []
    for col in nums:
        lo, hi = BOUNDS[task][col]
        expression = f'LEAST({hi}, GREATEST({lo}, {col}))' if col == 'speed_limit' else col
        terms.append(f'POWER(({expression} - %s) / {hi-lo}, 2)')
    terms += [f'CASE WHEN LOWER(TRIM({col}))=%s THEN 0 ELSE 1 END' for col in cats]
    distance = ' + '.join(terms)
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f'SELECT id, {target}, ({distance}) AS distance FROM {table}' +
                (" WHERE data_quality='complete'" if task == 'classification' else '') + ' ORDER BY distance, id LIMIT %s',
                [float(row[col]) for col in nums] + [row[col] for col in cats] + [limit])
            return [{'id': int(r[0]), target: float(r[1]), 'distance': float(r[2])} for r in cur.fetchall()]
    finally:
        conn.close()
