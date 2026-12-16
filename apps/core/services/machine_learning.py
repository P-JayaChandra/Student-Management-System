"""Optional local-only student risk models; no remote inference or data upload."""
from pathlib import Path
import pickle
from django.conf import settings
from django.core.exceptions import ValidationError

FEATURE_NAMES = ("attendance_percentage", "assessment_average", "assignment_completion")

def validate_feature_row(row):
    missing = [name for name in FEATURE_NAMES if name not in row]
    if missing:
        raise ValidationError({name: "Required feature is missing." for name in missing})
    values = [float(row[name]) for name in FEATURE_NAMES]
    if any(value < 0 or value > 100 for value in values):
        raise ValidationError("All model features must be percentages from 0 to 100.")
    return values

def risk_band(probability):
    if not 0 <= probability <= 1:
        raise ValueError("Probability must be between zero and one.")
    if probability >= 0.70:
        return "HIGH"
    if probability >= 0.40:
        return "MEDIUM"
    return "LOW"

def train_risk_model(rows, labels):
    try:
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.model_selection import train_test_split
        from sklearn.metrics import accuracy_score
    except ImportError as exc:
        raise RuntimeError("Install scikit-learn to enable local prediction.") from exc
    if len(rows) != len(labels) or len(rows) < 10:
        raise ValidationError("At least ten aligned examples are required.")
    matrix = [validate_feature_row(row) for row in rows]
    x_train, x_test, y_train, y_test = train_test_split(
        matrix, labels, test_size=0.2, random_state=42, stratify=labels)
    model = RandomForestClassifier(n_estimators=120, random_state=42, class_weight="balanced")
    model.fit(x_train, y_train)
    return model, accuracy_score(y_test, model.predict(x_test))

def save_local_model(model, filename="student_risk_model.pkl"):
    directory = Path(settings.BASE_DIR) / "local_models"
    directory.mkdir(exist_ok=True)
    destination = directory / filename
    with destination.open("wb") as stream:
        pickle.dump(model, stream)
    return destination

def predict_risk(model, feature_row):
    values = validate_feature_row(feature_row)
    probability = float(model.predict_proba([values])[0][-1])
    return {"probability": probability, "risk": risk_band(probability)}
