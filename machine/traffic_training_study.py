"""Training-only MLP study. Existing 79-row holdout is excluded before CV.

Run: python -m machine.traffic_training_study
Outputs do not replace the deployed classification models.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from machine.traffic_classification import BalancedMLP, metrics
from machine.traffic_prediction import ROOT, SPECS, clean, read_data

CONFIGS = [
    {'name': f'{size}_{epochs}', 'hidden_layer_sizes': layers, 'max_iter': epochs,
     'alpha': .01, 'learning_rate_init': .001}
    for size, layers in [('base', (32, 16)), ('small', (16,))]
    for epochs in [150, 300, 600]
] + [
    {'name': 'regularized_600', 'hidden_layer_sizes': (32, 16), 'max_iter': 600, 'alpha': .1, 'learning_rate_init': .001},
    {'name': 'strong_regularized_600', 'hidden_layer_sizes': (32, 16), 'max_iter': 600, 'alpha': 1., 'learning_rate_init': .001},
    {'name': 'slow_learning_600', 'hidden_layer_sizes': (32, 16), 'max_iter': 600, 'alpha': .01, 'learning_rate_init': .0003},
]


def pipeline(config):
    _, _, nums, cats = SPECS['classification']
    return make_pipeline(ColumnTransformer([
        ('numeric', StandardScaler(), nums),
        ('categorical', OneHotEncoder(handle_unknown='ignore', sparse_output=False), cats)]),
        BalancedMLP(**{k: v for k, v in config.items() if k != 'name'}, force_epochs=True))


def mean_scores(scores):
    return {key: float(np.mean([score[key] for score in scores]))
            for key in ['roc_auc', 'pr_auc_ap', 'balanced_accuracy', 'f1']}


def compare(X, y, configs, folds, keep_losses=False):
    results = {}
    for config in configs:
        rows = []
        for fit, val in folds:
            model = pipeline(config).fit(X.iloc[fit], y[fit])
            estimator = model.steps[-1][1].estimator_
            row = {'train': metrics(y[fit], model.predict_proba(X.iloc[fit])[:, 1]),
                   'validation': metrics(y[val], model.predict_proba(X.iloc[val])[:, 1]),
                   'epochs': int(estimator.n_iter_), 'final_loss': float(estimator.loss_),
                   'convergence_warning': bool(model.steps[-1][1].convergence_warning_)}
            if keep_losses:
                row['loss_curve'] = estimator.loss_curve_
            rows.append(row)
        scores = [row['validation'] for row in rows]
        results[config['name']] = {'config': config, 'folds': rows,
            'train_mean': mean_scores([row['train'] for row in rows]),
            'validation_mean': mean_scores(scores),
            'validation_std': {key: float(np.std([score[key] for score in scores], ddof=1))
                               for key in ['roc_auc', 'pr_auc_ap']}}
    return results


def choose(results):
    # Candidate order breaks ties, preferring the smaller epoch budget.
    return max(results, key=lambda name: results[name]['validation_mean']['pr_auc_ap'])


def run(frame, previous, output):
    _, target, numeric, categorical = SPECS['classification']
    train_ids, test_ids = set(previous['split']['train_ids']), set(previous['split']['test_ids'])
    if train_ids & test_ids:
        raise ValueError('Existing split overlaps')
    # Exclude old holdout before cleaning or examining its values in this study.
    frame = frame[frame.id.isin(train_ids)].copy()
    if set(frame.id) != train_ids:
        raise ValueError('Training rows differ from recorded split')
    frame = clean(frame, 'classification').sort_values('id').reset_index(drop=True)
    X, y = frame[numeric+categorical], frame[target].astype(int).to_numpy()
    if set(np.unique(y)) != {0, 1}:
        raise ValueError('Both classes are required')
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    report = {'created_at': datetime.now(timezone.utc).isoformat(), 'training_rows': len(frame),
        'excluded_holdout_rows': len(test_ids), 'training_ids': frame.id.astype(int).tolist(),
        'training_fingerprint': hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest(),
        'candidate_plan': CONFIGS, 'selection_metric': 'mean validation average precision',
        'method': '5-fold outer CV; 3-fold inner candidate selection; no old holdout evaluation',
        'threshold': .5, 'nested_folds': [], 'sample_learning_curve': [],
        'limitations': ['仅314条训练记录；原79条留出集不参与本实验，但已被此前研究观察。',
            '所有候选使用相同固定seed，未估计不同初始化带来的方差。',
            '普通五折候选分数用于选择而偏乐观；嵌套外折用于评价选择过程。',
            'force_epochs确保运行指定轮数；达到上限的收敛警告本身不等于泛化不足。',
            '学习曲线每个外折的配置由整个外折训练部分选择，较小子集曲线仅作诊断。']}
    (output/'study_plan.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    folds = list(StratifiedKFold(5, shuffle=True, random_state=42).split(X, y))
    print('Comparing 9 fixed candidates on training-only five folds', flush=True)
    report['candidates'] = compare(X, y, CONFIGS, folds, keep_losses=True)
    report['selected_config'] = choose(report['candidates'])
    for index, (fit, val) in enumerate(folds):
        print(f'Nested fold {index+1}/5: inner selection and sample-size curve', flush=True)
        inner_X, inner_y = X.iloc[fit].reset_index(drop=True), y[fit]
        inner_folds = list(StratifiedKFold(3, shuffle=True, random_state=43).split(inner_X, inner_y))
        inner = compare(inner_X, inner_y, CONFIGS, inner_folds)
        selected = choose(inner)
        config = inner[selected]['config']
        model = pipeline(config).fit(inner_X, inner_y)
        rf = make_pipeline(clone(model.steps[0][1]), RandomForestClassifier(n_estimators=200,
            max_depth=5, min_samples_leaf=5, class_weight='balanced_subsample', random_state=42, n_jobs=-1))
        rf.fit(inner_X, inner_y)
        report['nested_folds'].append({'fold': index+1, 'selected': selected,
            'fit_ids': frame.iloc[fit].id.astype(int).tolist(), 'validation_ids': frame.iloc[val].id.astype(int).tolist(),
            'inner_candidate_mean_ap': {name: result['validation_mean']['pr_auc_ap'] for name, result in inner.items()},
            'mlp': metrics(y[val], model.predict_proba(X.iloc[val])[:, 1]),
            'random_forest': metrics(y[val], rf.predict_proba(X.iloc[val])[:, 1]),
            'majority_ap': float(np.mean(y[val]))})
        for fraction in [.25, .5, .75, 1.]:
            if fraction == 1.:
                subset, fitted = np.arange(len(fit)), model
            else:
                subset, _ = train_test_split(np.arange(len(fit)), train_size=fraction,
                    stratify=inner_y, random_state=44)
                fitted = pipeline(config).fit(inner_X.iloc[subset], inner_y[subset])
            report['sample_learning_curve'].append({'fold': index+1, 'fraction': fraction,
                'rows': len(subset), 'selected': selected,
                'train': metrics(inner_y[subset], fitted.predict_proba(inner_X.iloc[subset])[:, 1]),
                'validation': metrics(y[val], fitted.predict_proba(X.iloc[val])[:, 1])})
        # Checkpoint only contains training-partition CV, never old holdout metrics.
        (output/'training_study.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    report['nested_mean'] = {name: mean_scores([row[name] for row in report['nested_folds']])
                             for name in ['mlp', 'random_forest']}
    report['nested_std'] = {name: {key: float(np.std([row[name][key] for row in report['nested_folds']], ddof=1))
        for key in ['roc_auc', 'pr_auc_ap']} for name in ['mlp', 'random_forest']}
    report['majority_ap'] = float(np.mean([row['majority_ap'] for row in report['nested_folds']]))
    score = report['nested_mean']['mlp']
    report['quality_gate_passed'] = score['roc_auc'] >= .6 and score['pr_auc_ap'] >= report['majority_ap']+.03
    report['deployed_models_replaced'] = False
    selected = report['candidates'][report['selected_config']]['config']
    joblib.dump(pipeline(selected).fit(X, y), output/'mlp_study_candidate.joblib')
    (output/'training_study.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    plot(report, output)
    return report


def plot(report, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(17, 5))
    for size in ['base', 'small']:
        data = [report['candidates'][f'{size}_{n}'] for n in [150, 300, 600]]
        for part, style in [('train_mean', '--'), ('validation_mean', '-')]:
            axes[0].plot([150, 300, 600], [row[part]['pr_auc_ap'] for row in data], style, marker='o', label=f'{size} {part}')
    axes[0].set(title='Epoch budget vs AP (selection CV)', xlabel='Epochs', ylabel='Average precision')
    for fraction in [.25, .5, .75, 1.]:
        rows = [r for r in report['sample_learning_curve'] if r['fraction'] == fraction]
        x = np.mean([r['rows'] for r in rows])
        for part, color in [('train', 'tab:blue'), ('validation', 'tab:orange')]:
            ys = [r[part]['pr_auc_ap'] for r in rows]
            axes[1].errorbar(x, np.mean(ys), yerr=np.std(ys, ddof=1), fmt='o', color=color)
    axes[1].set(title='Training size vs AP (outer folds)', xlabel='Mean original training rows', ylabel='AP; blue=train, orange=validation')
    for name in ['base_150', 'base_300', 'base_600']:
        losses = report['candidates'][name]['folds'][0]['loss_curve']
        axes[2].plot(np.arange(1, len(losses)+1), losses, label=name)
    axes[2].set(title='Training loss, same first fold', xlabel='Epoch', ylabel='Oversampled training loss')
    for axis in axes[:2]: axis.axhline(report['majority_ap'], color='gray', linestyle=':', label='Majority AP')
    axes[0].legend(fontsize=7); axes[2].legend(fontsize=8)
    fig.tight_layout(); fig.savefig(output/'training_study.png', dpi=150); plt.close(fig)


if __name__ == '__main__':
    # Canonical module path makes persisted estimator classes reloadable.
    from machine.traffic_training_study import run as canonical_run
    previous = json.loads((ROOT/'classification.json').read_text(encoding='utf-8'))
    result = canonical_run(read_data('classification'), previous, ROOT/'training_study')
    print(json.dumps({'selected': result['selected_config'], 'nested_mean': result['nested_mean'],
                      'quality_gate_passed': result['quality_gate_passed']}, ensure_ascii=False), flush=True)
