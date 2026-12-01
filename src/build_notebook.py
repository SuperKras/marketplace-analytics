"""
Собирает и исполняет notebooks/shopflow_analysis.ipynb без Jupyter.

Ячейки описаны ниже как список (тип, текст). Код выполняется в общем
пространстве имён, stdout, таблицы и графики сохраняются в .ipynb как outputs —
ноутбук открывается на GitHub уже с результатами.

Запуск:  python src/build_notebook.py
(если установлен Jupyter, ноутбук можно перезапустить и обычным способом)
"""
from __future__ import annotations

import ast
import base64
import contextlib
import io
import json
import os
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NB_PATH = ROOT / "notebooks" / "shopflow_analysis.ipynb"

CELLS: list[tuple[str, str]] = []


def md(text: str) -> None:
    CELLS.append(("markdown", text.strip("\n")))


def code(text: str) -> None:
    CELLS.append(("code", text.strip("\n")))


# ---------------------------------------------------------------------------
md("""
# ShopFlow: продуктовая аналитика маркетплейса за 2025 год

**Задача от бизнеса.** Выручка растёт, но маркетинговый бюджет тоже. Руководство хочет понять:

1. Как ведут себя метрики продукта и где теряются пользователи?
2. Какие каналы привлечения окупаются, а какие сжигают бюджет?
3. Кого из клиентов удерживать в первую очередь?
4. Стоит ли раскатывать новый чекаут, протестированный в A/B-тесте?

**Данные.** SQLite-база `data/shopflow.db` (синтетические данные, генератор — `src/generate_data.py`):
`users` (40 000), `sessions`, `orders`, `marketing_spend`, `ab_test`.
Все агрегаты считаются SQL-запросами из папки `sql/`, статистика и графики — в Python.
""")

code("""
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
from scipy import stats

ROOT = Path.cwd() if (Path.cwd() / "sql").exists() else Path.cwd().parent
FIG = ROOT / "reports" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
con = sqlite3.connect(ROOT / "data" / "shopflow.db")

def q(name: str) -> pd.DataFrame:
    \"\"\"Выполнить SQL-файл из папки sql/.\"\"\"
    return pd.read_sql((ROOT / "sql" / name).read_text(encoding="utf-8"), con)

# Палитра (проверена на различимость при дальтонизме) и единый стиль графиков
BLUE, ORANGE, AQUA, GRAY, INK, INK2 = "#257de0", "#f47230", "#00b894", "#b8b8b8", "#191919", "#666666"
plt.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 150, "savefig.bbox": "tight",
    "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.edgecolor": GRAY, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#ececec", "grid.linewidth": 0.8,
    "legend.frameon": False, "axes.axisbelow": True,
})
MONTHS_RU = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
fmt_p = lambda p: "p<0.001" if p < 0.001 else f"p={p:.3f}"
rub = mtick.FuncFormatter(lambda x, _: f"{x/1e6:.1f} млн" if abs(x) >= 1e6 else f"{x:,.0f}".replace(",", " "))
metrics = {}  # ключевые цифры для README
pd.read_sql("SELECT name FROM sqlite_master WHERE type='table'", con)
""")

# ---------------------------------------------------------------------------
md("""
## 1. Динамика ключевых метрик

Смотрим на MAU, выручку и конверсию активных пользователей в покупателей по месяцам (`sql/01_monthly_kpi.sql`).
""")

code("""
kpi = q("01_monthly_kpi.sql")
kpi
""")

code("""
fig, axes = plt.subplots(1, 3, figsize=(14, 3.8))
x = [MONTHS_RU[m - 1] for m in pd.to_datetime(kpi["month"]).dt.month]

axes[0].plot(x, kpi["mau"], color=BLUE, lw=2, marker="o", ms=4)
axes[0].set_title("MAU, пользователей")
axes[1].bar(x, kpi["revenue"], color=BLUE, width=0.7)
axes[1].yaxis.set_major_formatter(rub)
axes[1].set_title("Выручка (без возвратов), ₽")
axes[2].plot(x, kpi["buyer_conversion_pct"], color=ORANGE, lw=2, marker="o", ms=4)
axes[2].yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
axes[2].set_ylim(0, 12)
axes[2].set_title("Конверсия MAU → покупатель")
for ax in axes:
    ax.tick_params(axis="x", labelsize=8)
fig.tight_layout()
fig.savefig(FIG / "01_monthly_kpi.png")
plt.show()

g = lambda col: kpi[col].iloc[-1] / kpi[col].iloc[0] - 1
metrics["revenue_total"] = float(kpi["revenue"].sum())
metrics["mau_growth"] = float(g("mau"))
metrics["conv_jan"], metrics["conv_dec"] = float(kpi["buyer_conversion_pct"].iloc[0]), float(kpi["buyer_conversion_pct"].iloc[-1])
print(f"Выручка за год: {metrics['revenue_total']/1e6:.1f} млн ₽")
print(f"MAU: {kpi['mau'].iloc[0]:,} → {kpi['mau'].iloc[-1]:,} (рост в {kpi['mau'].iloc[-1]/kpi['mau'].iloc[0]:.1f} раза)")
print(f"Конверсия в покупателя: {metrics['conv_jan']:.1f}% → {metrics['conv_dec']:.1f}%")
""")

md("""
**Вывод.** Аудитория и выручка растут, но конверсия активных пользователей в покупателей
с весны медленно снижается: новые пользователи приходят «холоднее». Ниже проверим, из каких каналов.
""")

# ---------------------------------------------------------------------------
md("""
## 2. Удержание: когортный анализ

Когорта — месяц регистрации. Retention месяца N — доля когорты, у которой была хотя бы одна сессия в N-й месяц жизни (`sql/02_retention_cohorts.sql`).
""")

code("""
coh = q("02_retention_cohorts.sql")
ret = coh.pivot(index="cohort_month", columns="month_n", values="retention_pct")
sizes = coh.drop_duplicates("cohort_month").set_index("cohort_month")["cohort_size"]

fig, ax = plt.subplots(figsize=(11, 5.2))
vals = ret.iloc[:-1, 1:]  # месяц 0 = 100% по определению; декабрьская когорта ещё без M1
im = ax.imshow(vals, cmap=matplotlib.colors.LinearSegmentedColormap.from_list("b", ["#eef5fe", "#0e3d7e"]),
               aspect="auto", vmin=0, vmax=75)
for i in range(vals.shape[0]):
    for j in range(vals.shape[1]):
        v = vals.iat[i, j]
        if pd.notna(v):
            ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=8,
                    color="white" if v > 40 else INK)
ax.set_xticks(range(vals.shape[1]), [f"M{m}" for m in vals.columns])
ax.set_yticks(range(vals.shape[0]), [f"{c}  (n={sizes[c]:,})".replace(",", " ") for c in vals.index])
ax.grid(False)
ax.set_title("Retention по месячным когортам, % пользователей когорты")
fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02, format=mtick.PercentFormatter(decimals=0))
fig.savefig(FIG / "02_retention_heatmap.png")
plt.show()

avg_ret = vals.mean()
metrics["ret_m1"], metrics["ret_m3"], metrics["ret_m6"] = (float(avg_ret[m]) for m in (1, 3, 6))
print("Средний retention:", ", ".join(f"M{m} = {avg_ret[m]:.1f}%" for m in (1, 3, 6)))
""")

code("""
# Удержание по каналам: retention 3-го месяца для когорт января–сентября
ch_ret = pd.read_sql('''
    WITH u AS (SELECT user_id, channel, registration_date FROM users WHERE registration_date < '2025-10-01')
    SELECT u.channel,
           COUNT(DISTINCT u.user_id) AS users,
           ROUND(100.0 * COUNT(DISTINCT CASE WHEN s.session_date >= date(u.registration_date, '+60 day')
                                              AND s.session_date <  date(u.registration_date, '+90 day')
                                         THEN u.user_id END) / COUNT(DISTINCT u.user_id), 1) AS retention_d60_90_pct
    FROM u LEFT JOIN sessions s USING (user_id)
    GROUP BY 1 ORDER BY 3 DESC
''', con)
metrics["ret_by_channel"] = ch_ret.set_index("channel")["retention_d60_90_pct"].to_dict()
ch_ret
""")

md("""
**Вывод.** Классическая кривая: основной отток происходит в первые месяцы, затем удержание выходит на плато.
Каналы заметно отличаются: на 3-м месяце жизни активны 61% пользователей из `referral` и только 46% из `social`.
""")

# ---------------------------------------------------------------------------
md("""
## 3. Воронка и узкие места

От визита до покупки (`sql/03_funnel.sql`). Сравниваем мобильные устройства и десктоп.
""")

code("""
fun = q("03_funnel.sql").set_index("device")
steps = ["visit", "product_view", "add_to_cart", "checkout", "purchase"]
labels = ["Визит", "Просмотр товара", "Корзина", "Чекаут", "Покупка"]

fig, ax = plt.subplots(figsize=(10, 4))
w = 0.38
xs = np.arange(len(steps))
for k, (dev, color, name) in enumerate([("desktop", BLUE, "Десктоп"), ("mobile", ORANGE, "Мобильные")]):
    share = fun.loc[dev, steps] / fun.loc[dev, "visit"] * 100
    bars = ax.bar(xs + (k - 0.5) * w, share, width=w - 0.02, color=color, label=name)
    for b, v in zip(bars, share):
        ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.1f}%", ha="center", fontsize=8, color=INK2)
ax.set_xticks(xs, labels)
ax.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
ax.set_title("Воронка сессий: доля визитов, дошедших до шага")
ax.legend(loc="upper right")
fig.savefig(FIG / "03_funnel.png")
plt.show()

step_conv = pd.DataFrame({
    f"{labels[i]} → {labels[i+1]}": (fun[steps[i + 1]] / fun[steps[i]] * 100).round(1)
    for i in range(len(steps) - 1)
}).T
metrics["cr_desktop"], metrics["cr_mobile"] = (float(fun.loc[d, "session_cr_pct"]) for d in ("desktop", "mobile"))
metrics["checkout_to_purchase_mobile"] = float(step_conv.loc["Чекаут → Покупка", "mobile"])
metrics["checkout_to_purchase_desktop"] = float(step_conv.loc["Чекаут → Покупка", "desktop"])
metrics["cart_to_checkout_mobile"] = float(step_conv.loc["Корзина → Чекаут", "mobile"])
metrics["cart_to_checkout_desktop"] = float(step_conv.loc["Корзина → Чекаут", "desktop"])
step_conv
""")

md("""
**Вывод.** Две трети трафика — мобильный, но конверсия сессии в покупку там почти вдвое ниже.
Разрыв почти целиком возникает на последних шагах — «корзина → чекаут» и «чекаут → покупка».
Это и есть главная точка роста: именно поэтому команда тестировала новый чекаут (раздел 6).
""")

# ---------------------------------------------------------------------------
md("""
## 4. Юнит-экономика каналов привлечения

Считаем CAC, ARPU и LTV (выручка × маржа 25%) на пользователя, ROMI по каналам (`sql/04_unit_economics_by_channel.sql`).

> Допущение: LTV считается по фактической выручке за наблюдаемый период (до конца 2025 года), без прогноза будущих покупок.
""")

code("""
ue = q("04_unit_economics_by_channel.sql")
ue
""")

code("""
paid = ue[ue["spend"] > 0].sort_values("romi_pct")
fig, axes = plt.subplots(1, 2, figsize=(13, 3.8), gridspec_kw={"width_ratios": [1.3, 1]})

y = np.arange(len(paid))
axes[0].barh(y + 0.2, paid["cac"], height=0.38, color=GRAY, label="CAC — стоимость привлечения")
axes[0].barh(y - 0.2, paid["ltv_margin"], height=0.38, color=BLUE, label="LTV — маржа с пользователя")
axes[0].set_yticks(y, paid["channel"])
axes[0].grid(axis="x"); axes[0].grid(axis="y", visible=False)
axes[0].set_title("CAC vs LTV на пользователя, ₽")
axes[0].legend(loc="lower right", fontsize=8)

colors = [BLUE if v >= 0 else ORANGE for v in paid["romi_pct"]]
axes[1].barh(y, paid["romi_pct"], color=colors, height=0.6)
axes[1].axvline(0, color=INK2, lw=0.8)
for yi, v in zip(y, paid["romi_pct"]):
    axes[1].text(v + (4 if v >= 0 else -4), yi, f"{v:+.0f}%", va="center",
                 ha="left" if v >= 0 else "right", fontsize=9, color=INK)
axes[1].set_yticks(y, paid["channel"])
axes[1].set_xlim(-100, 140)
axes[1].xaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
axes[1].grid(axis="x"); axes[1].grid(axis="y", visible=False)
axes[1].set_title("ROMI за 2025 год")
fig.tight_layout()
fig.savefig(FIG / "04_unit_economics.png")
plt.show()

loss = ue[ue["romi_pct"] < 0]
metrics["spend_total"] = float(ue["spend"].sum())
metrics["spend_loss_channels"] = float(loss["spend"].sum())
metrics["ue"] = ue.astype({"romi_pct": object}).where(ue.notna(), None).set_index("channel")[["cac", "arpu", "ltv_margin", "romi_pct", "user_to_buyer_pct"]].to_dict("index")
print(f"Каналы с отрицательным ROMI: {', '.join(loss['channel'])} — "
      f"{metrics['spend_loss_channels']/metrics['spend_total']:.0%} всего маркетингового бюджета")
""")

md("""
**Вывод.**
- `email` и `referral` окупаются — у них дешёвое привлечение и самые лояльные пользователи.
- `paid_search` и `social` не окупаются за год: маржа с пользователя ниже CAC. На них приходится 86% маркетингового бюджета.
- `social` хуже всех: конверсия в покупателя вдвое ниже остальных каналов (13% против 23–30%), удержание тоже самое низкое.

**Рекомендация:** перераспределить часть бюджета `social` в реферальную программу; для `paid_search`
пересмотреть ставки и минус-слова, а окупаемость перепроверить на горизонте 12+ месяцев
(пользователи этого канала продолжают покупать).
""")

# ---------------------------------------------------------------------------
md("""
## 5. RFM-сегментация клиентов

R — давность последней покупки, F — частота, M — сумма покупок (`sql/05_rfm.sql`).
Сегменты помогают решить, на кого направить CRM-коммуникации.
""")

code("""
rfm = q("05_rfm.sql")
seg = (rfm.groupby("segment")
          .agg(customers=("user_id", "size"), recency_days=("recency_days", "median"),
               avg_orders=("frequency", "mean"), revenue=("monetary", "sum"))
          .assign(customers_pct=lambda d: (100 * d.customers / d.customers.sum()).round(1),
                  revenue_pct=lambda d: (100 * d.revenue / d.revenue.sum()).round(1))
          .sort_values("revenue", ascending=False))
seg["avg_orders"] = seg["avg_orders"].round(2)
seg
""")

code("""
order = seg.index[::-1]
fig, ax = plt.subplots(figsize=(10, 3.9))
y = np.arange(len(order))
ax.barh(y + 0.2, seg.loc[order, "customers_pct"], height=0.38, color=GRAY, label="Доля клиентов")
ax.barh(y - 0.2, seg.loc[order, "revenue_pct"], height=0.38, color=BLUE, label="Доля выручки")
for yi, (c, r) in enumerate(zip(seg.loc[order, "customers_pct"], seg.loc[order, "revenue_pct"])):
    ax.text(c + 0.4, yi + 0.2, f"{c:.0f}%", va="center", fontsize=8, color=INK2)
    ax.text(r + 0.4, yi - 0.2, f"{r:.0f}%", va="center", fontsize=8, color=INK)
ax.set_yticks(y, order)
ax.xaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
ax.grid(axis="x"); ax.grid(axis="y", visible=False)
ax.set_title("RFM-сегменты: доля клиентов и доля выручки", pad=24)
ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=9)
fig.savefig(FIG / "05_rfm_segments.png")
plt.show()

top = seg.loc[["Чемпионы", "Лояльные"]]
metrics["rfm_top_customers_pct"] = float(top["customers_pct"].sum())
metrics["rfm_top_revenue_pct"] = float(top["revenue_pct"].sum())
metrics["rfm_lost_valuable"] = int(seg.loc["Ценные, но ушедшие", "customers"])
metrics["rfm_lost_valuable_revenue"] = float(seg.loc["Ценные, но ушедшие", "revenue"])
metrics["rfm_at_risk"] = int(seg.loc["Под угрозой ухода", "customers"])
print(f"«Чемпионы» + «Лояльные»: {metrics['rfm_top_customers_pct']:.0f}% клиентов дают {metrics['rfm_top_revenue_pct']:.0f}% выручки")
""")

md("""
**Вывод и действия по сегментам:**

| Сегмент | Что делать |
|---|---|
| Чемпионы, Лояльные | программа лояльности, ранний доступ к распродажам; не давать лишних скидок |
| Новички | onboarding-цепочка: подборки, бонус за 2-й заказ (переход F=1 → F=2 — ключ к удержанию) |
| Под угрозой ухода | триггерные письма/пуши через 60–90 дней без покупки |
| Ценные, но ушедшие | win-back кампания с персональным предложением — у них высокий исторический чек |
| Спящие | дешёвые массовые рассылки, без дорогих стимулов |
""")

# ---------------------------------------------------------------------------
md("""
## 6. A/B-тест нового чекаута

**Гипотеза:** упрощённый чекаут (меньше полей, оплата в один клик) увеличит долю оформленных заказов.

- Период: 06.10.2025 – 16.11.2025 (6 недель), рандомизация пользователей 50/50.
- **Целевая метрика:** конверсия пользователя в покупку за время теста.
- **Метрика, близкая к изменению:** доля сессий с чекаутом, закончившихся покупкой (ratio-метрика, дельта-метод).
- **Guardrail-метрики:** средний чек (AOV) и выручка на пользователя (ARPU).
- α = 0.05, двусторонние тесты.
""")

code("""
ab = q("06_ab_test.sql")
c, t = ab[ab["ab_group"] == "control"], ab[ab["ab_group"] == "treatment"]

# 1) Sample Ratio Mismatch: группы должны быть ~50/50
srm_p = stats.chisquare([len(c), len(t)]).pvalue
print(f"Размеры групп: control={len(c):,}, treatment={len(t):,}; SRM-тест p={srm_p:.3f} "
      f"→ {'дисбаланса нет' if srm_p > 0.01 else 'ВНИМАНИЕ: дисбаланс!'}")

# 2) Баланс по ковариатам до теста (A/A-проверка)
bal = ab.groupby("ab_group").agg(mobile_share=("device", lambda s: (s == "mobile").mean()),
                                 pre_revenue=("pre_revenue", "mean"))
bal
""")

code("""
def prop_test(x_c, n_c, x_t, n_t):
    \"\"\"Z-тест для двух долей + 95% ДИ разницы.\"\"\"
    p_c, p_t = x_c / n_c, x_t / n_t
    p_pool = (x_c + x_t) / (n_c + n_t)
    z = (p_t - p_c) / np.sqrt(p_pool * (1 - p_pool) * (1 / n_c + 1 / n_t))
    se = np.sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    d = p_t - p_c
    return dict(control=p_c, treatment=p_t, diff=d, ci=(d - 1.96 * se, d + 1.96 * se),
                uplift=d / p_c, p_value=2 * stats.norm.sf(abs(z)))

def ratio_delta(num_c, den_c, num_t, den_t):
    \"\"\"Сравнение ratio-метрик (sum(num)/sum(den)) дельта-методом: пользователь — единица рандомизации.\"\"\"
    def mean_var(num, den):
        n = len(num); mx, my = den.mean(), num.mean()
        r = my / mx
        var = (num.var() / mx**2 - 2 * my / mx**3 * np.cov(num, den)[0, 1] + my**2 / mx**4 * den.var()) / n
        return r, var
    r_c, v_c = mean_var(num_c, den_c); r_t, v_t = mean_var(num_t, den_t)
    d, se = r_t - r_c, np.sqrt(v_c + v_t)
    return dict(control=r_c, treatment=r_t, diff=d, ci=(d - 1.96 * se, d + 1.96 * se),
                uplift=d / r_c, p_value=2 * stats.norm.sf(abs(d / se)))

conv = prop_test(c.converted.sum(), len(c), t.converted.sum(), len(t))
ck_c, ck_t = c[c.checkout_sessions > 0], t[t.checkout_sessions > 0]
c2p = ratio_delta(ck_c.orders, ck_c.checkout_sessions, ck_t.orders, ck_t.checkout_sessions)

res = pd.DataFrame({"Конверсия в покупку": conv, "Чекаут → покупка": c2p}).T
show = pd.DataFrame({
    "control": res["control"].map("{:.2%}".format),
    "treatment": res["treatment"].map("{:.2%}".format),
    "uplift": res["uplift"].map("{:+.1%}".format),
    "95% ДИ разницы, п.п.": res["ci"].map(lambda ci: f"[{ci[0]*100:+.2f}; {ci[1]*100:+.2f}]"),
    "p-value": res["p_value"].map("{:.4f}".format),
})
show
""")

code("""
# Guardrails: ARPU (t-тест Уэлча + бутстрэп-ДИ: выручка сильно скошена) и средний чек

def bootstrap_diff(a, b, n_boot=5000, seed=0):
    rng = np.random.default_rng(seed)
    a, b = a.to_numpy(), b.to_numpy()
    diffs = rng.choice(b, (n_boot, len(b))).mean(1) - rng.choice(a, (n_boot, len(a))).mean(1)
    return np.percentile(diffs, [2.5, 97.5])

rows = {}
p = stats.ttest_ind(t.revenue, c.revenue, equal_var=False).pvalue
lo, hi = bootstrap_diff(c.revenue, t.revenue)
rows["ARPU, выручка на пользователя"] = dict(control=c.revenue.mean(), treatment=t.revenue.mean(),
                                            ci_low=lo, ci_high=hi, p_value=p)
aov = ratio_delta(c.loc[c.orders > 0, "revenue"], c.loc[c.orders > 0, "orders"],
                  t.loc[t.orders > 0, "revenue"], t.loc[t.orders > 0, "orders"])
rows["AOV, средний чек"] = dict(control=aov["control"], treatment=aov["treatment"],
                                ci_low=aov["ci"][0], ci_high=aov["ci"][1], p_value=aov["p_value"])
guard = pd.DataFrame(rows).T.round(3)
guard
""")

code("""
# Мощность: сколько пользователей нужно, чтобы увидеть такой uplift конверсии с power = 80%?
def n_per_group(p, mde_rel, alpha=0.05, power=0.8):
    p2 = p * (1 + mde_rel)
    za, zb = stats.norm.ppf(1 - alpha / 2), stats.norm.ppf(power)
    return int(np.ceil((za + zb) ** 2 * (p * (1 - p) + p2 * (1 - p2)) / (p2 - p) ** 2))

need = n_per_group(conv["control"], conv["uplift"])
print(f"Наблюдаемый uplift конверсии: {conv['uplift']:+.1%}. "
      f"Для его надёжного обнаружения нужно ~{need:,} пользователей на группу, "
      f"в тесте было ~{len(ab)//2:,}.")

# Эффект по устройствам (без поправки на множественность — только для генерации гипотез)
by_dev = {}
for dev in ["mobile", "desktop"]:
    s = ab[ab.device == dev]
    sc, st = s[(s.ab_group == "control") & (s.checkout_sessions > 0)], s[(s.ab_group == "treatment") & (s.checkout_sessions > 0)]
    by_dev[dev] = ratio_delta(sc.orders, sc.checkout_sessions, st.orders, st.checkout_sessions)
""")

code("""
fig, axes = plt.subplots(1, 2, figsize=(12, 3.6))
items = [("Конверсия в покупку", conv), ("Чекаут → покупка", c2p),
         ("Чекаут → покупка: mobile", by_dev["mobile"]), ("Чекаут → покупка: desktop", by_dev["desktop"])]
y = np.arange(len(items))[::-1]
for yi, (name, r) in zip(y, items):
    lo, hi = (v / r["control"] * 100 for v in r["ci"])
    color = BLUE if lo > 0 else GRAY
    axes[0].plot([lo, hi], [yi, yi], color=color, lw=2.5, solid_capstyle="round")
    axes[0].plot(r["uplift"] * 100, yi, "o", color=color, ms=8, markeredgecolor="white", markeredgewidth=2)
    axes[0].text(hi + 1, yi, f"{r['uplift']:+.1%}  ({fmt_p(r['p_value'])})", va="center", fontsize=9, color=INK)
axes[0].axvline(0, color=INK2, lw=0.8)
axes[0].set_yticks(y, [n for n, _ in items])
axes[0].xaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
axes[0].set_xlim(-12, 45)
axes[0].grid(axis="x"); axes[0].grid(axis="y", visible=False)
axes[0].set_title("Uplift treatment vs control, 95% ДИ")

daily = pd.read_sql('''
    SELECT a.ab_group, s.session_date AS day,
           SUM(s.max_stage = 'purchase') AS purchases,
           SUM(s.max_stage IN ('checkout','purchase')) AS checkouts
    FROM sessions s JOIN ab_test a USING (user_id)
    WHERE s.session_date BETWEEN a.assigned_at AND '2025-11-16'
    GROUP BY 1, 2 ORDER BY 2
''', con)
daily["day"] = pd.to_datetime(daily["day"])
daily["week"] = daily["day"].dt.to_period("W").dt.start_time
wk = daily.groupby(["week", "ab_group"])[["purchases", "checkouts"]].sum()
wk = (wk["purchases"] / wk["checkouts"]).unstack()
axes[1].plot(wk.index, wk["control"] * 100, color=GRAY, lw=2, marker="o", ms=5, label="control")
axes[1].plot(wk.index, wk["treatment"] * 100, color=BLUE, lw=2, marker="o", ms=5, label="treatment")
axes[1].yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
axes[1].set_ylim(30, 75)
axes[1].set_xticks(wk.index, [f"нед. с {d:%d.%m}" for d in wk.index], fontsize=8)
axes[1].set_title("Чекаут → покупка по неделям теста")
axes[1].legend(loc="lower right")
fig.tight_layout()
fig.savefig(FIG / "06_ab_test.png")
plt.show()

metrics["ab"] = {
    "n_control": int((ab.ab_group == "control").sum()), "n_treatment": int((ab.ab_group == "treatment").sum()),
    "srm_p": float(srm_p),
    "conv": {k: (list(v) if isinstance(v, tuple) else float(v)) for k, v in conv.items()},
    "c2p": {k: (list(v) if isinstance(v, tuple) else float(v)) for k, v in c2p.items()},
    "c2p_mobile": {k: (list(v) if isinstance(v, tuple) else float(v)) for k, v in by_dev["mobile"].items()},
    "c2p_desktop": {k: (list(v) if isinstance(v, tuple) else float(v)) for k, v in by_dev["desktop"].items()},
    "guard": guard.to_dict("index"), "n_needed": need,
}
""")

md("""
**Вывод по A/B-тесту.**

- SRM нет, группы сбалансированы по устройствам и выручке до теста — рандомизации можно доверять.
- Метрика, на которую напрямую влияет изменение (**чекаут → покупка**), выросла статистически значимо.
- Итоговая конверсия пользователя в покупку тоже выше, но эффект «размывается» шумом верхних шагов воронки,
  и на текущей выборке он не значим — тест был недостаточно мощным для этой метрики (см. расчёт выше).
- Guardrails: средний чек и ARPU статистически не изменились — новый чекаут не «покупает» конверсию ценой выручки.
- Эффект сильнее на десктопе; на мобильных он положительный, но не значим. Срез по устройствам —
  разведочный (без поправки на множественные сравнения), поэтому это гипотеза для следующего теста, а не вывод.

**Решение:** раскатывать новый чекаут на 100%, при этом продолжать мониторить конверсию и ARPU
(можно оставить holdout-группу 5%), чтобы подтвердить влияние на итоговую выручку.
Следующий шаг — отдельный тест мобильной версии чекаута: там самый большой разрыв в воронке.
""")

# ---------------------------------------------------------------------------
md("""
## 7. Итоги и рекомендации

Ключевые цифры сохраняются в `reports/metrics.json` и вынесены в README.
""")

code("""
(ROOT / "reports" / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
print(json.dumps({k: metrics[k] for k in ["revenue_total", "ret_m1", "ret_m3", "cr_desktop", "cr_mobile",
                                          "rfm_top_customers_pct", "rfm_top_revenue_pct"]}, ensure_ascii=False, indent=2))
""")


# ---------------------------------------------------------------------------
def run() -> None:
    os.chdir(ROOT)
    ns: dict = {"__name__": "__main__", "matplotlib": matplotlib}
    nb_cells = []
    exec_count = 0
    for kind, src in CELLS:
        lines = [l + "\n" for l in src.split("\n")]
        lines[-1] = lines[-1].rstrip("\n")
        if kind == "markdown":
            nb_cells.append({"cell_type": "markdown", "metadata": {}, "source": lines})
            continue
        exec_count += 1
        outputs = []
        buf = io.StringIO()
        tree = ast.parse(src)
        last_expr = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
        shown_figs = []
        ns["plt"] = plt
        orig_show = plt.show

        def _show(*a, **k):
            for num in plt.get_fignums():
                fig = plt.figure(num)
                b = io.BytesIO()
                fig.savefig(b, format="png", dpi=100, bbox_inches="tight")
                shown_figs.append(base64.b64encode(b.getvalue()).decode())
                plt.close(fig)

        plt.show = _show
        try:
            with contextlib.redirect_stdout(buf):
                exec(compile(tree, f"<cell {exec_count}>", "exec"), ns)
                result = eval(compile(ast.Expression(last_expr.value), f"<cell {exec_count}>", "eval"), ns) \
                    if last_expr is not None else None
        finally:
            plt.show = orig_show
        if buf.getvalue():
            outputs.append({"output_type": "stream", "name": "stdout", "text": buf.getvalue()})
        for img in shown_figs:
            outputs.append({"output_type": "display_data", "metadata": {},
                            "data": {"image/png": img, "text/plain": "<Figure>"}})
        if result is not None:
            data = {"text/plain": repr(result)}
            if isinstance(result, pd.DataFrame):
                data["text/html"] = result.to_html()
            outputs.append({"output_type": "execute_result", "execution_count": exec_count,
                            "metadata": {}, "data": data})
        nb_cells.append({"cell_type": "code", "execution_count": exec_count, "metadata": {},
                         "outputs": outputs, "source": lines})
        print(f"cell {exec_count} ok")

    nb = {"cells": nb_cells, "nbformat": 4, "nbformat_minor": 5,
          "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                       "language_info": {"name": "python", "version": "3.11"}}}
    NB_PATH.parent.mkdir(parents=True, exist_ok=True)
    NB_PATH.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {NB_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    run()
