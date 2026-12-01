"""
Генерация синтетических данных онлайн-маркетплейса «ShopFlow».

Данные выдуманы, но заложены реалистичные закономерности:
- каналы привлечения отличаются стоимостью (CAC), конверсией и удержанием;
- у пользователей убывающая активность во времени (retention-кривая);
- сезонность (рост в ноябре-декабре);
- A/B-тест нового чекаута в октябре-ноябре 2025.

Результат: SQLite-база data/shopflow.db с таблицами
users, sessions, orders, marketing_spend, ab_test.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "shopflow.db"

START = pd.Timestamp("2025-01-01")
END = pd.Timestamp("2025-12-31")
N_USERS = 40_000

# Параметры каналов: доля пользователей, CAC (₽), склонность к покупке, «липкость»
CHANNELS = {
    #             share  cac   buy_mult  retention_mult
    "organic":    (0.30,    0, 1.00, 1.15),
    "paid_search": (0.28, 650, 1.10, 0.95),
    "social":     (0.25,  420, 0.70, 0.70),
    "referral":   (0.12,  300, 1.25, 1.35),
    "email":      (0.05,  150, 1.15, 1.10),
}
CATEGORIES = {
    # категория: (доля, средний чек ₽, sigma логнормали)
    "electronics": (0.18, 7800, 0.55),
    "clothing":    (0.27, 2600, 0.45),
    "home":        (0.20, 3100, 0.50),
    "beauty":      (0.20, 1500, 0.40),
    "sports":      (0.15, 3600, 0.50),
}
FUNNEL = ["visit", "product_view", "add_to_cart", "checkout", "purchase"]

AB_START = pd.Timestamp("2025-10-06")
AB_END = pd.Timestamp("2025-11-16")


def seasonality(dates: pd.DatetimeIndex) -> np.ndarray:
    """Множитель активности по месяцам (Чёрная пятница, Новый год)."""
    m = np.array([0.90, 0.85, 0.95, 0.95, 1.00, 0.95, 0.90, 0.95, 1.00, 1.05, 1.30, 1.40])
    return m[dates.month - 1]


def generate_users(rng: np.random.Generator) -> pd.DataFrame:
    days = pd.date_range(START, END, freq="D")
    # регистрации растут со временем + сезонность
    w = np.linspace(0.7, 1.3, len(days)) * seasonality(days)
    w = w / w.sum()
    reg_days = rng.choice(days, size=N_USERS, p=w)

    ch_names = list(CHANNELS)
    ch_p = np.array([CHANNELS[c][0] for c in ch_names])
    channels = rng.choice(ch_names, size=N_USERS, p=ch_p / ch_p.sum())

    cities = rng.choice(
        ["Москва", "Санкт-Петербург", "Екатеринбург", "Новосибирск", "Казань", "Другие"],
        size=N_USERS, p=[0.30, 0.14, 0.07, 0.06, 0.05, 0.38],
    )
    devices = rng.choice(["mobile", "desktop"], size=N_USERS, p=[0.68, 0.32])
    ages = np.clip(rng.normal(33, 9, N_USERS).round(), 18, 70).astype(int)

    users = pd.DataFrame({
        "user_id": np.arange(1, N_USERS + 1),
        "registration_date": pd.to_datetime(reg_days).normalize(),
        "channel": channels,
        "city": cities,
        "device": devices,
        "age": ages,
    })
    # индивидуальная «вовлечённость» пользователя (гетерогенность)
    users["_engagement"] = rng.gamma(shape=1.2, scale=1.0, size=N_USERS)
    return users


def generate_sessions(users: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Сессии: для каждого пользователя — число визитов, убывающее со временем."""
    rows = []
    horizon_days = (END - users["registration_date"]).dt.days.to_numpy()
    ret_mult = users["channel"].map({c: v[3] for c, v in CHANNELS.items()}).to_numpy()
    eng = users["_engagement"].to_numpy()

    # ожидаемое число сессий после регистрации ~ eng * ret_mult * log-рост от горизонта
    lam = 1.0 + eng * ret_mult * 4.0 * np.log1p(horizon_days / 20)
    n_sessions = rng.poisson(lam)
    n_sessions = np.maximum(n_sessions, 1)  # первая сессия = регистрация

    user_ids = np.repeat(users["user_id"].to_numpy(), n_sessions)
    reg = np.repeat(users["registration_date"].to_numpy(), n_sessions)
    horizon = np.repeat(horizon_days, n_sessions)
    first_flag = np.zeros(len(user_ids), dtype=bool)
    first_idx = np.concatenate([[0], np.cumsum(n_sessions)[:-1]])
    first_flag[first_idx] = True

    # смещение от регистрации: экспоненциальное (активность затухает)
    scale = np.repeat(25 + 60 * ret_mult * np.minimum(eng, 3), n_sessions)
    offset = rng.exponential(scale)
    # визиты за пределами горизонта (после 31.12) отбрасываются фильтром ниже
    offset = np.where(first_flag, 0, offset).astype(int)
    session_date = pd.to_datetime(reg) + pd.to_timedelta(offset, unit="D")

    sessions = pd.DataFrame({
        "user_id": user_ids,
        "session_date": session_date,
    })
    sessions = sessions[sessions["session_date"] <= END]

    # мягко учитываем сезонность: часть сессий в низкие месяцы «теряем»
    keep = rng.random(len(sessions)) < seasonality(pd.DatetimeIndex(sessions["session_date"])) / 1.4
    keep |= sessions.index.isin(first_idx)
    sessions = sessions[keep].sort_values(["user_id", "session_date"]).reset_index(drop=True)
    sessions.insert(0, "session_id", np.arange(1, len(sessions) + 1))
    return sessions


def simulate_funnel(sessions: pd.DataFrame, users: pd.DataFrame,
                    rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    s = sessions.merge(
        users[["user_id", "channel", "device", "_engagement", "registration_date"]],
        on="user_id",
    )
    n = len(s)
    buy_mult = s["channel"].map({c: v[2] for c, v in CHANNELS.items()}).to_numpy()
    dev_mult = np.where(s["device"] == "mobile", 0.88, 1.15)
    eng = np.minimum(s["_engagement"].to_numpy(), 4)

    # --- A/B-тест: пользователи с сессией в период теста делятся 50/50 ---
    in_test_period = (s["session_date"] >= AB_START) & (s["session_date"] <= AB_END)
    test_users = np.sort(s.loc[in_test_period, "user_id"].unique())
    groups = rng.choice(["control", "treatment"], size=len(test_users))
    ab = pd.DataFrame({"user_id": test_users, "group": groups})
    first_seen = (s[in_test_period].groupby("user_id")["session_date"].min()
                  .rename("assigned_at").reset_index())
    ab = ab.merge(first_seen, on="user_id")
    s = s.merge(ab[["user_id", "group", "assigned_at"]], on="user_id", how="left")
    is_treat = ((s["group"] == "treatment") & (s["session_date"] >= s["assigned_at"])
                & (s["session_date"] <= AB_END)).to_numpy()

    # Вероятности перехода между шагами воронки
    p_view = np.clip(0.62 * dev_mult ** 0.3 * (0.9 + 0.05 * eng), 0, 0.95)
    p_cart = np.clip(0.30 * buy_mult * (0.85 + 0.08 * eng), 0, 0.9)
    p_checkout = np.clip(0.55 * dev_mult, 0, 0.95)
    # новый чекаут: +15% относительно к checkout->purchase
    p_purchase = np.clip(0.52 * dev_mult * np.where(is_treat, 1.15, 1.0), 0, 0.97)

    u = rng.random((n, 4))
    reached = np.ones((n, 5), dtype=bool)
    for k, p in enumerate([p_view, p_cart, p_checkout, p_purchase]):
        reached[:, k + 1] = reached[:, k] & (u[:, k] < p)
    max_stage_idx = reached.sum(axis=1) - 1
    s["max_stage"] = np.array(FUNNEL)[max_stage_idx]
    s["duration_sec"] = (rng.lognormal(5.3, 0.6, n) * (1 + 0.6 * max_stage_idx)).astype(int)

    # --- Заказы для сессий с покупкой ---
    buy = s[s["max_stage"] == "purchase"].copy()
    cats = list(CATEGORIES)
    cat_p = np.array([CATEGORIES[c][0] for c in cats])
    buy["category"] = rng.choice(cats, size=len(buy), p=cat_p)
    mean = buy["category"].map({c: v[1] for c, v in CATEGORIES.items()}).to_numpy()
    sigma = buy["category"].map({c: v[2] for c, v in CATEGORIES.items()}).to_numpy()
    amount = rng.lognormal(np.log(mean) - sigma ** 2 / 2, sigma)
    # в тестовой группе чуть чаще берут с промо → средний чек на ~2% ниже
    treat_order = ((buy["group"] == "treatment") & (buy["session_date"] >= buy["assigned_at"])
                   & (buy["session_date"] <= AB_END)).to_numpy()
    amount = amount * np.where(treat_order, 0.98, 1.0)
    # скидки в Чёрную пятницу
    bf = (buy["session_date"] >= "2025-11-24") & (buy["session_date"] <= "2025-11-30")
    discount = np.where(bf, rng.uniform(0.10, 0.30, len(buy)), rng.choice([0, 0, 0, 0.05, 0.1], len(buy)))
    buy["amount"] = (amount * (1 - discount)).round(0)
    buy["discount_pct"] = (discount * 100).round(0).astype(int)
    buy["is_returned"] = rng.random(len(buy)) < np.where(buy["category"] == "clothing", 0.14, 0.05)

    orders = buy[["session_id", "user_id", "session_date", "category",
                  "amount", "discount_pct", "is_returned"]].rename(columns={"session_date": "order_date"})
    orders = orders.sort_values("order_date").reset_index(drop=True)
    orders.insert(0, "order_id", np.arange(100001, 100001 + len(orders)))

    sessions_out = s[["session_id", "user_id", "session_date", "max_stage", "duration_sec"]]
    ab_out = ab.rename(columns={"group": "ab_group"})
    return sessions_out, orders, ab_out


def marketing_spend(users: pd.DataFrame) -> pd.DataFrame:
    """Расходы на маркетинг по месяцам и каналам = CAC * новые пользователи (+шум)."""
    rng = np.random.default_rng(SEED + 1)
    m = users.assign(month=users["registration_date"].dt.to_period("M").astype(str))
    agg = m.groupby(["month", "channel"]).size().rename("new_users").reset_index()
    cac = agg["channel"].map({c: v[1] for c, v in CHANNELS.items()})
    agg["spend"] = (agg["new_users"] * cac * rng.normal(1, 0.08, len(agg))).round(0)
    return agg[["month", "channel", "spend"]]


def main() -> None:
    rng = np.random.default_rng(SEED)
    users = generate_users(rng)
    sessions = generate_sessions(users, rng)
    sessions, orders, ab = simulate_funnel(sessions, users, rng)
    spend = marketing_spend(users)

    users_out = users.drop(columns="_engagement")
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    with sqlite3.connect(DB_PATH) as con:
        for name, df in [("users", users_out), ("sessions", sessions), ("orders", orders),
                         ("marketing_spend", spend), ("ab_test", ab)]:
            df = df.copy()
            for col in df.select_dtypes(include="datetime").columns:
                df[col] = df[col].dt.strftime("%Y-%m-%d")
            df.to_sql(name, con, index=False)
        con.executescript("""
            CREATE INDEX idx_sessions_user ON sessions(user_id);
            CREATE INDEX idx_orders_user ON orders(user_id);
            CREATE INDEX idx_ab_user ON ab_test(user_id);
        """)
    print(f"users={len(users_out):,} sessions={len(sessions):,} orders={len(orders):,} "
          f"ab_test={len(ab):,} -> {DB_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
