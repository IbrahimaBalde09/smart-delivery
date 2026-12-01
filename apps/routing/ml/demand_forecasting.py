import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from apps.logistics.models import Order


# ===============================
# DATASET
# ===============================

def build_training_dataframe():
    orders = Order.objects.all()

    data = []

    for order in orders:
        data.append({
            "date": order.delivery_date,
        })

    if not data:
        return pd.DataFrame()

    df = pd.DataFrame(data)

    df = df.groupby("date").size().reset_index(name="nb_commandes")
    df = df.sort_values("date")

    return df


# ===============================
# FEATURE ENGINEERING
# ===============================

def add_features(df: pd.DataFrame):
    df["date"] = pd.to_datetime(df["date"])

    # temporel
    df["day_of_week"] = df["date"].dt.weekday
    df["month"] = df["date"].dt.month
    df["day"] = df["date"].dt.day

    # lag features
    df["lag_1"] = df["nb_commandes"].shift(1)
    df["lag_7"] = df["nb_commandes"].shift(7)

    # rolling moyenne
    df["rolling_mean_7"] = df["nb_commandes"].rolling(window=7).mean()

    df = df.dropna()

    return df


# ===============================
# TRAIN
# ===============================

def train_model():
    df = build_training_dataframe()

    if df.empty or len(df) < 10:
        return None

    df = add_features(df)

    X = df[
        [
            "day_of_week",
            "month",
            "day",
            "lag_1",
            "lag_7",
            "rolling_mean_7",
        ]
    ]

    y = df["nb_commandes"]

    model = RandomForestRegressor(
        n_estimators=150,
        random_state=42,
    )

    model.fit(X, y)

    return model, df


# ===============================
# PREDICTION
# ===============================

def predict_demand_for_date(target_date):
    result = train_model()

    if result is None:
        return 0

    model, df = result

    last_row = df.iloc[-1]

    data = {
        "date": target_date,
        "day_of_week": pd.to_datetime(target_date).weekday(),
        "month": pd.to_datetime(target_date).month,
        "day": pd.to_datetime(target_date).day,
        "lag_1": last_row["nb_commandes"],
        "lag_7": df.iloc[-7]["nb_commandes"] if len(df) >= 7 else last_row["nb_commandes"],
        "rolling_mean_7": df["nb_commandes"].tail(7).mean(),
    }

    X = pd.DataFrame([data])

    prediction = model.predict(X)[0]

    return int(round(prediction))


# ===============================
# HISTORIQUE POUR GRAPH
# ===============================

def get_daily_demand_history():
    df = build_training_dataframe()

    if df.empty:
        return {"labels": [], "values": []}

    return {
        "labels": [str(d) for d in df["date"]],
        "values": df["nb_commandes"].tolist(),
    }