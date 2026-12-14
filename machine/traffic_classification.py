"""Reproducible classification comparison; every fold fits its own preprocessing."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
import platform
import warnings
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from sklearn.exceptions import ConvergenceWarning
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, balanced_accuracy_score,
    confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score,
    roc_curve, precision_recall_curve)
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


class BalancedMLP(ClassifierMixin, BaseEstimator):
    """Random oversampling only within fit(), so validation/test rows stay untouched."""
    def __init__(self, random_state=42, max_iter=150, hidden_layer_sizes=(32, 16),
                 alpha=.01, learning_rate_init=.001, force_epochs=False):
        self.random_state = random_state
        self.max_iter = max_iter
        self.hidden_layer_sizes = hidden_layer_sizes
        self.alpha = alpha
        self.learning_rate_init = learning_rate_init
        self.force_epochs = force_epochs

    def fit(self, X, y):
        y = np.asarray(y)
        rng = np.random.RandomState(self.random_state)
        groups = [np.flatnonzero(y == label) for label in np.unique(y)]
        count = max(map(len, groups))
        indices = np.concatenate([np.concatenate([g, rng.choice(g, count-len(g), replace=True)]) for g in groups])
        rng.shuffle(indices)
        self.estimator_ = MLPClassifier(hidden_layer_sizes=self.hidden_layer_sizes, max_iter=self.max_iter,
            early_stopping=False, alpha=self.alpha, learning_rate_init=self.learning_rate_init,
            n_iter_no_change=self.max_iter+1 if self.force_epochs else 10,
            random_state=self.random_state)
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter('always', ConvergenceWarning)
            self.estimator_.fit(X[indices], y[indices])
        self.convergence_warning_ = any(issubclass(w.category, ConvergenceWarning) for w in captured)
        self.original_fit_rows_ = len(y)
        self.resampled_rows_ = len(indices)
        self.classes_ = self.estimator_.classes_
        return self

    def predict_proba(self, X):
        return self.estimator_.predict_proba(X)

    def predict(self, X):
        return self.estimator_.predict(X)


def metrics(y, probability, threshold=.5):
    labels = probability >= threshold
    return {
        'accuracy': float(accuracy_score(y, labels)),
        'balanced_accuracy': float(balanced_accuracy_score(y, labels)),
        'precision': float(precision_score(y, labels, zero_division=0)),
        'recall': float(recall_score(y, labels, zero_division=0)),
        'f1': float(f1_score(y, labels, zero_division=0)),
        'roc_auc': float(roc_auc_score(y, probability)),
        'pr_auc_ap': float(average_precision_score(y, probability)),
        'predicted_positive_rate': float(np.mean(labels)),
        'confusion_matrix': confusion_matrix(y, labels, labels=[0, 1]).tolist(),
        'threshold': float(threshold),
    }


def run(frame, output):
    from machine.traffic_prediction import SPECS, ThresholdClassifier, clean
    _, target, numeric, categorical = SPECS['classification']
    raw = frame.copy()
    frame = clean(frame, 'classification').drop_duplicates(subset=numeric+categorical+[target])
    if set(frame[target].unique()) != {0, 1}:
        raise ValueError('分类标签必须同时包含0和1')
    train, test = train_test_split(frame, test_size=.2, random_state=42, stratify=frame[target])
    X, y = train[numeric+categorical], train[target].astype(int).to_numpy()
    Xt, yt = test[numeric+categorical], test[target].astype(int).to_numpy()
    folds = list(StratifiedKFold(5, shuffle=True, random_state=42).split(X, y))
    candidates = {
        'majority': DummyClassifier(strategy='prior'),
        'logistic_balanced': LogisticRegression(class_weight='balanced', max_iter=1000, random_state=42),
        'random_forest_balanced': RandomForestClassifier(n_estimators=200, max_depth=5,
            min_samples_leaf=5, class_weight='balanced_subsample', random_state=42, n_jobs=-1),
        'mlp_balanced': BalancedMLP(),
    }
    audit = {
        'raw_rows': len(raw), 'clean_rows': len(frame), 'duplicate_rows_removed': len(raw)-len(frame),
        'labels': {str(k): int(v) for k, v in frame[target].value_counts().items()},
        'numeric_summary': raw[numeric].astype(float).describe().to_dict(),
        'speed_values': {str(k): int(v) for k, v in raw.speed_limit.value_counts().items()},
        'speed_clipped_rows': int((raw.speed_limit.astype(float) > 120).sum()),
        'experience_exceeds_age_rows': int((raw.driver_experience > raw.driver_age).sum()),
        'numeric_label_correlations': raw[numeric+[target]].astype(float).corr()[target].to_dict(),
        'category_label_rates': {c: raw.groupby(c)[target].agg(['count', 'mean']).to_dict() for c in categorical},
        'notes': ['分类限速按常见离散档30/50/60/80/100/120裁剪至30–120；这是教学清洗假设，单位和异常来源未获权威确认。',
            '驾驶经验大于年龄为质量疑点，保留原值并报告，不能臆造正确值。',
            '事故严重程度为事后字段，排除。相关性只作描述，不证明因果或标签随机。'],
    }
    report = {
        'task': 'classification', 'created_at': datetime.now(timezone.utc).isoformat(),
        'environment': {'python': platform.python_version(), 'sklearn': sklearn.__version__, 'numpy': np.__version__},
        'source': 'MySQL SELECT complete samples', 'seed': 42, 'train_rows': len(train), 'test_rows': len(test),
        'data_fingerprint': hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest(),
        'split': {'train_ids': train.id.astype(int).tolist(), 'test_ids': test.id.astype(int).tolist()},
        'method': '5-fold stratified CV on outer training partition; select by mean CV AP; threshold from training OOF balanced accuracy',
        'limitations': ['同一seed42测试集此前已被观察，本次结果为探索性评估，不是全新盲测。',
            'OOF阈值调优得分偏乐观；模型排序仅用固定阈值无关的折均AP。',
            '样本小且来源质量存疑；模型概率未校准。MLP固定150轮，未使用测试集早停。'],
        'audit': audit, 'models': {},
    }
    fitted, probabilities = {}, {}
    for name, estimator in candidates.items():
        def pipeline():
            return make_pipeline(ColumnTransformer([
                ('numeric', StandardScaler(), numeric),
                ('category', OneHotEncoder(handle_unknown='ignore', sparse_output=False), categorical)]), clone(estimator))
        oof = np.zeros(len(train))
        scores = []
        for fit_idx, val_idx in folds:
            fold = pipeline().fit(X.iloc[fit_idx], y[fit_idx])
            oof[val_idx] = fold.predict_proba(X.iloc[val_idx])[:, 1]
            scores.append(metrics(y[val_idx], oof[val_idx]))
        threshold = .5
        if name != 'majority':
            thresholds = np.linspace(.05, .95, 91)
            # Prefer .5 on ties; never optimize against outer test labels.
            threshold = max(thresholds, key=lambda t: (balanced_accuracy_score(y, oof >= t), -abs(t-.5)))
        model = pipeline().fit(X, y)
        fitted[name] = ThresholdClassifier(model, threshold)
        probabilities[name] = model.predict_proba(Xt)[:, 1]
        report['models'][name] = {
            'cv_folds': scores,
            'cv_mean': {key: float(np.mean([s[key] for s in scores])) for key in ['roc_auc', 'pr_auc_ap', 'balanced_accuracy', 'f1']},
            'cv_std': {key: float(np.std([s[key] for s in scores], ddof=1)) for key in ['roc_auc', 'pr_auc_ap']},
            'threshold': float(threshold),
            'test_default': metrics(yt, probabilities[name]),
            'test_tuned': metrics(yt, probabilities[name], threshold),
            'test_probabilities': probabilities[name].tolist(),
        }
    names = [name for name in candidates if name != 'majority']
    selected = max(names, key=lambda name: report['models'][name]['cv_mean']['pr_auc_ap'])
    dummy_ap = report['models']['majority']['cv_mean']['pr_auc_ap']
    # Declared educational release gate, independent of outer test scores.
    def quality(name):
        score = report['models'][name]['cv_mean']
        accepted = score['roc_auc'] >= .6 and score['pr_auc_ap'] >= dummy_ap + .03
        return {'accepted': accepted, 'criterion': 'CV ROC-AUC >= .60 and CV AP >= majority AP + .03',
            'warning': '' if accepted else '分类模型未通过教学发布门槛，仅供实验演示；不可据此作交通安全决策。'}
    report['selected_model'] = selected
    report['quality'] = quality(selected)
    # Persist MLP separately so neural-network course deliverable stays inspectable.
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    for filename, name in [('classification', selected), ('classification_mlp', 'mlp_balanced')]:
        model = fitted[name]
        model.quality_ = deepcopy(quality(name))
        model.model_name_ = name
        temp = output / (filename+'.tmp')
        joblib.dump(model, temp); os.replace(temp, output / (filename+'.joblib'))
    mlp = fitted['mlp_balanced'].model.steps[-1][1].estimator_
    report['loss_curve'] = mlp.loss_curve_
    report['mlp_convergence_warning'] = fitted['mlp_balanced'].model.steps[-1][1].convergence_warning_
    report['validation_scores'] = [s['roc_auc'] for s in report['models']['mlp_balanced']['cv_folds']]
    report['validation_scores_axis'] = 'CV fold number (not epoch)'
    (output/'classification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    plot(report, yt, probabilities, output)
    return report


def plot(report, y, probabilities, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    axes[0, 0].plot(report['loss_curve']); axes[0, 0].set_title('MLP training loss (oversampled train)')
    for name, probability in probabilities.items():
        fpr, tpr, _ = roc_curve(y, probability)
        axes[0, 1].plot(fpr, tpr, label=name)
        precision, recall, _ = precision_recall_curve(y, probability)
        if name != 'majority':
            axes[1, 0].step(recall, precision, where='post', label=name)
    axes[0, 1].plot([0, 1], [0, 1], '--', color='gray')
    axes[0, 1].set(title='Exploratory holdout ROC', xlabel='False positive rate', ylabel='Recall')
    axes[1, 0].axhline(np.mean(y), linestyle='--', color='gray', label='majority prevalence')
    axes[1, 0].set(title='Exploratory holdout precision-recall', xlabel='Recall', ylabel='Precision')
    axes[0, 1].legend(fontsize=8); axes[1, 0].legend(fontsize=8)
    name = report['selected_model']
    matrix = np.asarray(report['models'][name]['test_tuned']['confusion_matrix'])
    axes[1, 1].imshow(matrix, cmap='Blues')
    for (i, j), value in np.ndenumerate(matrix): axes[1, 1].text(j, i, str(value), ha='center')
    axes[1, 1].set(title=name+' confusion matrix', xlabel='Predicted', ylabel='Actual', xticks=[0,1], yticks=[0,1])
    fig.tight_layout(); fig.savefig(output/'classification.png'); plt.close(fig)
