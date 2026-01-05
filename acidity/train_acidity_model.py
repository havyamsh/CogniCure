import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, r2_score
import joblib

# =========================================================
# 1. LOAD DATASET
# =========================================================
data_path = "acidity_dataset.csv"
data = pd.read_csv(data_path)

# =========================================================
# 2. SELECT FEATURES AND TARGET
# =========================================================
feature_cols = [
    "food_heaviness",
    "alcohol_intake",
    "sleep_quality"
]

X = data[feature_cols]
y = data["acidity_risk"]

# =========================================================
# 3. TRAIN/TEST SPLIT
# =========================================================
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42
)

# =========================================================
# 4. TRAIN MODEL
# =========================================================
model = RandomForestRegressor(n_estimators=300, random_state=42)
model.fit(X_train, y_train)

# =========================================================
# 5. EVALUATE MODEL
# =========================================================
preds = model.predict(X_test)

mae = mean_absolute_error(y_test, preds)
r2 = r2_score(y_test, preds)

print("Acidity Risk Model Evaluation")
print("-----------------------------")
print("Mean Absolute Error:", mae)
print("R² Score:", r2)

# =========================================================
# 6. SAVE MODEL
# =========================================================
joblib.dump(model, "acidity_model.pkl")
print("\n✔ Model saved as acidity_model.pkl")
