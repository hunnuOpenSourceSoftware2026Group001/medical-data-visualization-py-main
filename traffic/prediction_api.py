"""Independent prediction blueprint; no training or database writes in HTTP requests."""
from flask import Blueprint, jsonify, request, send_from_directory
from pathlib import Path
import joblib
import logging
from machine.traffic_prediction import ROOT, SPECS, predict, similar_records, input_schema


def create_prediction_blueprint(model_dir=ROOT):
    bp = Blueprint('traffic_prediction', __name__, url_prefix='/traffic')
    models = {}
    for task in SPECS:
        path = Path(model_dir) / (task + '.joblib')
        if path.exists():
            try:
                models[task] = joblib.load(path)
            except Exception:
                logging.getLogger(__name__).exception('无法加载交通模型 %s', task)
    mlp_path = Path(model_dir) / 'classification_mlp.joblib'
    if mlp_path.exists():
        try:
            models['classification_mlp'] = joblib.load(mlp_path)
        except Exception:
            logging.getLogger(__name__).exception('无法加载分类MLP实验模型')

    @bp.get('/predict/schema')
    def schema():
        return jsonify(message='success', code=200, data={task: {**input_schema(task), 'ready': task in models,
            'quality': getattr(models.get(task), 'quality_', None),
            'model_status': {'selected': task in models, 'mlp': 'classification_mlp' in models if task == 'classification' else False},
            'available_models': ['selected'] + (['mlp'] if task == 'classification' and 'classification_mlp' in models else [])} for task in SPECS})

    @bp.post('/predict')
    def prediction():
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get('task'), str) or body['task'] not in SPECS:
            return jsonify(message='task 必须为 regression 或 classification', code=400, data={}), 400
        task = body['task']
        variant = body.get('model', 'selected')
        if variant not in ('selected', 'mlp') or (task == 'regression' and variant != 'selected'):
            return jsonify(message='model 必须为 selected；分类任务还支持 mlp', code=400, data={}), 400
        key = 'classification_mlp' if task == 'classification' and variant == 'mlp' else task
        if key not in models:
            return jsonify(message='模型未训练，请运行训练命令并重启服务', code=503, data={}), 503
        try:
            result = predict(models[key], task, body.get('features'))
        except (ValueError, TypeError, KeyError):
            return jsonify(message='特征缺失、类型错误或包含非法数值，请参考 /traffic/predict/schema', code=400, data={}), 400
        if body.get('include_similar') is True:
            try:
                result['similar_records'] = similar_records(task, body['features'])
            except Exception:
                result['similar_records'] = []
                result['similar_warning'] = '相似记录暂不可用'
        return jsonify(message='success', code=200, data=result)

    @bp.get('/predict/demo')
    def demo():
        return send_from_directory(Path(__file__).parent / 'templates', 'prediction.html')
    return bp
