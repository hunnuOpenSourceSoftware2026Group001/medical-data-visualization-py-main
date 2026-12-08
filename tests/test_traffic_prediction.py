import numpy as np
import pandas as pd
import pytest
from machine.traffic_prediction import clean, SPECS, predict, input_schema, ThresholdClassifier
from traffic.prediction_api import create_prediction_blueprint
from flask import Flask


def features(task):
    return input_schema(task)['example'].copy()


def test_clean_and_validation():
    row = features('classification'); row['speed_limit'] = 213
    frame = clean(pd.DataFrame([row]), 'classification')
    assert frame.speed_limit[0] == 120
    assert frame.weather[0] == 'clear'
    row['driver_age'] = np.inf
    with pytest.raises(ValueError):
        clean(pd.DataFrame([row]), 'classification')


def test_no_model_api(tmp_path):
    app = Flask(__name__); app.register_blueprint(create_prediction_blueprint(tmp_path))
    client = app.test_client()
    assert client.post('/traffic/predict', json=[]).status_code == 400
    assert client.post('/traffic/predict', json={'task': 'classification'}).status_code == 503
    assert client.get('/traffic/predict/schema').status_code == 200
    assert client.get('/traffic/predict/demo').status_code == 200


def test_probability_contract():
    class Model:
        classes_ = np.array([0, 1])
        def predict_proba(self, frame): return np.array([[.2, .8]])
    result = predict(Model(), 'classification', features('classification'))
    assert result['accident'] == 1
    assert result['confidence'] == .8
    with pytest.raises(ValueError):
        predict(Model(), 'classification', {})


@pytest.mark.parametrize('task_value', [[], {}, 42, None, 'unknown'])
def test_bad_task_is_400(tmp_path, task_value):
    app = Flask(__name__); app.register_blueprint(create_prediction_blueprint(tmp_path))
    assert app.test_client().post('/traffic/predict', json={'task': task_value}).status_code == 400


@pytest.mark.parametrize('column,value', [('speed_limit', 213), ('driver_age', float('nan')),
    ('driver_age', '50'), ('driver_age', [50]), ('driver_age', 30.5), ('weather', 'unknown')])
def test_unsupported_online_features(column, value):
    row = features('classification'); row[column] = value
    with pytest.raises(ValueError):
        predict(None, 'classification', row)


def test_tuned_threshold_confidence_and_roundtrip(tmp_path):
    from sklearn.dummy import DummyClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.compose import ColumnTransformer
    from sklearn.preprocessing import OneHotEncoder
    import joblib
    row = features('classification')
    pipe = make_pipeline(ColumnTransformer([('cats', OneHotEncoder(handle_unknown='ignore'), SPECS['classification'][3])]),
        DummyClassifier(strategy='prior'))
    pipe.fit(pd.DataFrame([row]*4), [0, 0, 0, 1])
    model = ThresholdClassifier(pipe, .2)
    joblib.dump(model, tmp_path/'classification.joblib')
    app = Flask(__name__); app.register_blueprint(create_prediction_blueprint(tmp_path))
    result = app.test_client().post('/traffic/predict', json={'task': 'classification', 'features': row}).json['data']
    assert result['accident'] == 1
    assert result['confidence'] == .25  # Predicted class probability, not max(p, 1-p).
    assert result['threshold'] == .2


def test_balancing_is_within_fit():
    from machine.traffic_classification import BalancedMLP
    from sklearn.base import clone
    model = clone(BalancedMLP(max_iter=2))
    X = np.arange(20).reshape(10, 2); y = np.array([0]*8 + [1]*2)
    before = X.copy()
    model.fit(X, y)
    assert model.original_fit_rows_ == 10
    assert model.resampled_rows_ == 16
    assert np.array_equal(X, before)
    assert model.predict_proba(X[:3]).shape == (3, 2)


def test_corrupt_model_does_not_disable_other_routes(tmp_path):
    (tmp_path/'classification.joblib').write_bytes(b'broken')
    app = Flask(__name__); app.register_blueprint(create_prediction_blueprint(tmp_path))
    client = app.test_client()
    assert client.get('/traffic/predict/schema').status_code == 200
    assert client.post('/traffic/predict', json={'task': 'classification'}).status_code == 503


def test_mlp_variant_and_similar_query_degradation(tmp_path, monkeypatch):
    from sklearn.dummy import DummyClassifier
    import joblib
    row = features('classification')
    model = DummyClassifier(strategy='prior').fit(np.zeros((4, 1)), [0, 0, 0, 1])
    joblib.dump(model, tmp_path/'classification_mlp.joblib')
    def unavailable(*args):
        raise RuntimeError('database unavailable')
    monkeypatch.setattr('traffic.prediction_api.similar_records', unavailable)
    app = Flask(__name__); app.register_blueprint(create_prediction_blueprint(tmp_path))
    client = app.test_client()
    schema = client.get('/traffic/predict/schema').json['data']['classification']
    assert schema['available_models'] == ['selected', 'mlp']
    response = client.post('/traffic/predict', json={'task': 'classification', 'model': 'mlp',
        'features': row, 'include_similar': True})
    assert response.status_code == 200
    assert response.json['data']['similar_records'] == []
    assert 'similar_warning' in response.json['data']
    assert client.post('/traffic/predict', json={'task': 'classification', 'model': 'bad'}).status_code == 400


def test_study_epoch_budget_and_clone():
    from machine.traffic_classification import BalancedMLP
    from sklearn.base import clone
    model = clone(BalancedMLP(max_iter=3, hidden_layer_sizes=(4,), alpha=.1,
        learning_rate_init=.0003, force_epochs=True))
    model.fit(np.arange(24).reshape(12, 2)/24, np.array([0]*8+[1]*4))
    assert model.estimator_.n_iter_ == 3
    assert model.estimator_.hidden_layer_sizes == (4,)
    assert model.estimator_.alpha == .1
    assert model.estimator_.learning_rate_init == .0003


def test_study_rejects_overlapping_or_missing_training_split(tmp_path):
    from machine.traffic_training_study import run
    with pytest.raises(ValueError, match='overlaps'):
        run(pd.DataFrame(), {'split': {'train_ids': [1], 'test_ids': [1]}}, tmp_path)
    with pytest.raises(ValueError, match='differ'):
        run(pd.DataFrame({'id': [2]}), {'split': {'train_ids': [1], 'test_ids': [2]}}, tmp_path)


def test_candidate_selection_uses_validation_ap_only():
    from machine.traffic_training_study import choose, CONFIGS
    assert len(CONFIGS) == 9
    assert {c['max_iter'] for c in CONFIGS} == {150, 300, 600}
    results = {'a': {'validation_mean': {'pr_auc_ap': .3}},
               'b': {'validation_mean': {'pr_auc_ap': .4}}}
    assert choose(results) == 'b'
