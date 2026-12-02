"""
Data Orbit - AWS customer & service usage analysis.

Pipeline:  data (CSV or synthetic) -> SQLite -> SQL queries -> Pandas analysis -> charts + report

Run with built-in sample data:
    python data_orbit.py

Run with your own data:
    python data_orbit.py --customers customers.csv --usage usage.csv

Expected columns
    customers.csv : customer_id, company, industry, region, tier, signup_date
    usage.csv     : customer_id, month (YYYY-MM-01), service, usage_units, cost_usd

Outputs go to ./output  (charts as PNG, tables as CSV, report.md)
"""

import argparse
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # no display needed
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUT = Path("output")
SERVICES = ["EC2", "S3", "RDS", "Lambda", "CloudFront", "DynamoDB"]
INDUSTRIES = ["Fintech", "Retail", "Healthcare", "Media", "SaaS", "Gaming"]
REGIONS = ["us-east-1", "eu-west-1", "ap-south-1", "ap-southeast-1"]
TIERS = ["Startup", "Growth", "Enterprise"]


# ------------------------------------------------------------------ data
def make_sample_data(n_customers=150, months=24, seed=42):
    """Synthetic AWS-style data so the project runs end to end."""
    rng = np.random.default_rng(seed)
    tier = rng.choice(TIERS, n_customers, p=[0.5, 0.35, 0.15])
    customers = pd.DataFrame({
        "customer_id": np.arange(1, n_customers + 1),
        "company": [f"Company_{i:03d}" for i in range(1, n_customers + 1)],
        "industry": rng.choice(INDUSTRIES, n_customers),
        "region": rng.choice(REGIONS, n_customers, p=[0.4, 0.25, 0.25, 0.10]),
        "tier": tier,
    })
    month_index = pd.date_range("2024-01-01", periods=months, freq="MS")
    customers["signup_date"] = [
        month_index[rng.integers(0, months // 2)].date().isoformat() for _ in range(n_customers)
    ]

    scale = {"Startup": 1.0, "Growth": 6.0, "Enterprise": 35.0}
    base_cost = {"EC2": 120, "S3": 40, "RDS": 90, "Lambda": 25, "CloudFront": 30, "DynamoDB": 35}
    rows = []
    for c in customers.itertuples():
        n_services = rng.integers(1, len(SERVICES) + 1)
        owned = rng.choice(SERVICES, n_services, replace=False)
        growth = rng.normal(0.025, 0.03)          # monthly growth rate
        churn_month = rng.integers(14, months) if rng.random() < 0.10 else None
        signup = pd.Timestamp(c.signup_date)
        for m in month_index:
            if m < signup:
                continue
            age = (m.year - signup.year) * 12 + m.month - signup.month
            fade = 1.0
            if churn_month is not None and age > churn_month - 6:
                fade = max(0.1, 1 - 0.18 * (age - (churn_month - 6)))
            for s in owned:
                cost = base_cost[s] * scale[c.tier] * (1 + growth) ** age * fade
                cost *= rng.normal(1, 0.08) * (1.15 if m.month in (11, 12) else 1.0)
                cost = max(cost, 1.0)
                rows.append((c.customer_id, m.date().isoformat(), s,
                             round(cost / 0.05, 1), round(cost, 2)))
    usage = pd.DataFrame(rows, columns=["customer_id", "month", "service", "usage_units", "cost_usd"])
    return customers, usage


def load_data(args):
    if args.customers and args.usage:
        customers = pd.read_csv(args.customers)
        usage = pd.read_csv(args.usage)
        print(f"Loaded {len(customers)} customers, {len(usage)} usage rows from CSV.")
    else:
        customers, usage = make_sample_data()
        print(f"Generated sample data: {len(customers)} customers, {len(usage)} usage rows.")
        print("(Sample data is synthetic. Pass --customers/--usage to analyze real data.)")
    usage["month"] = pd.to_datetime(usage["month"]).dt.strftime("%Y-%m-01")
    return customers, usage


def build_db(customers, usage):
    con = sqlite3.connect(":memory:")
    customers.to_sql("customers", con, index=False)
    usage.to_sql("usage", con, index=False)
    con.execute("CREATE INDEX idx_usage_c ON usage(customer_id)")
    con.execute("CREATE INDEX idx_usage_m ON usage(month)")
    return con


# ------------------------------------------------------------------ SQL
QUERIES = {
    "cost_by_service": """
        SELECT service,
               ROUND(SUM(cost_usd), 2)              AS total_cost,
               COUNT(DISTINCT customer_id)           AS customers,
               ROUND(SUM(cost_usd) * 100.0 /
                     (SELECT SUM(cost_usd) FROM usage), 1) AS pct_of_total
        FROM usage
        GROUP BY service
        ORDER BY total_cost DESC
    """,
    "monthly_cost_by_service": """
        SELECT month, service, ROUND(SUM(cost_usd), 2) AS cost
        FROM usage
        GROUP BY month, service
        ORDER BY month, service
    """,
    "cost_by_industry": """
        SELECT c.industry,
               ROUND(SUM(u.cost_usd), 2)                         AS total_cost,
               COUNT(DISTINCT c.customer_id)                     AS customers,
               ROUND(SUM(u.cost_usd) / COUNT(DISTINCT c.customer_id), 2) AS cost_per_customer
        FROM usage u JOIN customers c USING (customer_id)
        GROUP BY c.industry
        ORDER BY total_cost DESC
    """,
    "cost_by_region_tier": """
        SELECT c.region, c.tier, ROUND(SUM(u.cost_usd), 2) AS total_cost
        FROM usage u JOIN customers c USING (customer_id)
        GROUP BY c.region, c.tier
        ORDER BY c.region, total_cost DESC
    """,
    "top_customers": """
        SELECT c.company, c.industry, c.tier,
               ROUND(SUM(u.cost_usd), 2)          AS total_cost,
               COUNT(DISTINCT u.service)           AS services_used
        FROM usage u JOIN customers c USING (customer_id)
        GROUP BY c.customer_id
        ORDER BY total_cost DESC
        LIMIT 10
    """,
    "mom_growth": """
        WITH monthly AS (
            SELECT month, SUM(cost_usd) AS cost FROM usage GROUP BY month
        )
        SELECT month,
               ROUND(cost, 2) AS cost,
               ROUND((cost - LAG(cost) OVER (ORDER BY month)) * 100.0 /
                     LAG(cost) OVER (ORDER BY month), 2) AS mom_growth_pct
        FROM monthly
        ORDER BY month
    """,
}


def run_sql(con):
    return {name: pd.read_sql_query(q, con) for name, q in QUERIES.items()}


# ------------------------------------------------------------------ pandas analysis
def customer_trends(customers, usage):
    """Recent (last 3 months) vs previous (3 months before) cost per customer."""
    months = sorted(usage["month"].unique())
    recent, prev = months[-3:], months[-6:-3]
    r = usage[usage.month.isin(recent)].groupby("customer_id").cost_usd.sum().rename("recent_cost")
    p = usage[usage.month.isin(prev)].groupby("customer_id").cost_usd.sum().rename("prev_cost")
    df = customers.set_index("customer_id").join([r, p]).fillna({"recent_cost": 0, "prev_cost": 0})
    df = df[df.prev_cost > 0].copy()
    df["change_pct"] = (df.recent_cost - df.prev_cost) / df.prev_cost * 100
    df["services_used"] = usage[usage.month.isin(recent)].groupby("customer_id").service.nunique()
    df["services_used"] = df["services_used"].fillna(0).astype(int)
    return df.reset_index()


def service_adoption(customers, usage):
    """Which services each active customer uses (customers x services, 0/1)."""
    last = sorted(usage["month"].unique())[-3:]
    active = usage[usage.month.isin(last)]
    mat = (active.pivot_table(index="customer_id", columns="service",
                              values="cost_usd", aggfunc="sum").notna().astype(int))
    return mat.reindex(columns=SERVICES, fill_value=0) if set(SERVICES) >= set(mat.columns) else mat


def cross_sell(trends, adoption):
    """Growing customers using few services = best cross-sell targets."""
    t = trends.set_index("customer_id")
    t["services_used"] = adoption.sum(axis=1).reindex(t.index).fillna(0).astype(int)
    pick = t[(t.change_pct > 5) & (t.services_used <= 2)].sort_values("recent_cost", ascending=False)
    # suggest the most popular service the customer doesn't use yet
    popularity = adoption.sum().sort_values(ascending=False)
    suggestions = []
    for cid in pick.index:
        have = set(adoption.columns[adoption.loc[cid] == 1]) if cid in adoption.index else set()
        nxt = next((s for s in popularity.index if s not in have), "")
        suggestions.append(nxt)
    pick = pick.assign(suggested_service=suggestions)
    return pick.reset_index()[["company", "industry", "tier", "recent_cost",
                               "change_pct", "services_used", "suggested_service"]]


# ------------------------------------------------------------------ charts
def style():
    plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.grid": True,
                         "grid.alpha": 0.25, "font.size": 10})


def make_charts(sql, trends, adoption):
    style()
    # 1. stacked monthly cost by service
    m = sql["monthly_cost_by_service"].pivot(index="month", columns="service", values="cost").fillna(0)
    m.index = pd.to_datetime(m.index)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.stackplot(m.index, m.T.values, labels=m.columns, alpha=0.9)
    ax.set_title("Monthly AWS cost by service")
    ax.set_ylabel("Cost (USD)")
    ax.legend(loc="upper left", ncol=3, frameon=False)
    fig.tight_layout(); fig.savefig(OUT / "1_monthly_cost_by_service.png"); plt.close(fig)

    # 2. cost share by service
    s = sql["cost_by_service"]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(s.service[::-1], s.total_cost[::-1])
    for i, (v, p) in enumerate(zip(s.total_cost[::-1], s.pct_of_total[::-1])):
        ax.text(v, i, f"  {p}%", va="center")
    ax.set_title("Total cost by service"); ax.set_xlabel("Cost (USD)")
    fig.tight_layout(); fig.savefig(OUT / "2_cost_by_service.png"); plt.close(fig)

    # 3. cost per customer by industry
    ind = sql["cost_by_industry"].sort_values("cost_per_customer")
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(ind.industry, ind.cost_per_customer)
    ax.set_title("Average cost per customer by industry"); ax.set_xlabel("Cost (USD)")
    fig.tight_layout(); fig.savefig(OUT / "3_cost_per_customer_by_industry.png"); plt.close(fig)

    # 4. service adoption heatmap by tier
    ad = adoption.join(trends.set_index("customer_id")["tier"], how="left").dropna(subset=["tier"])
    rate = ad.groupby("tier")[[c for c in adoption.columns]].mean().reindex(TIERS).dropna(how="all") * 100
    fig, ax = plt.subplots(figsize=(8, 3.2))
    im = ax.imshow(rate.values, cmap="Blues", aspect="auto", vmin=0, vmax=100)
    ax.set_xticks(range(len(rate.columns)), rate.columns)
    ax.set_yticks(range(len(rate.index)), rate.index)
    for i in range(rate.shape[0]):
        for j in range(rate.shape[1]):
            ax.text(j, i, f"{rate.values[i, j]:.0f}%", ha="center", va="center",
                    color="white" if rate.values[i, j] > 55 else "black")
    ax.set_title("Service adoption by customer tier (active customers)"); ax.grid(False)
    fig.colorbar(im, ax=ax, label="% of customers")
    fig.tight_layout(); fig.savefig(OUT / "4_service_adoption_by_tier.png"); plt.close(fig)

    # 5. growth vs spend scatter
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.scatter(trends.recent_cost, trends.change_pct.clip(-100, 150), alpha=0.6, s=18)
    ax.axhline(0, color="gray", lw=1)
    ax.set_xscale("log")
    ax.set_xlabel("Cost, last 3 months (USD, log scale)")
    ax.set_ylabel("Change vs previous 3 months (%)")
    ax.set_title("Customer growth vs spend")
    fig.tight_layout(); fig.savefig(OUT / "5_growth_vs_spend.png"); plt.close(fig)


# ------------------------------------------------------------------ report
def usd(x):
    return f"${x:,.0f}"


def write_report(sql, trends, cross, adoption):
    svc, ind, mom, top = sql["cost_by_service"], sql["cost_by_industry"], sql["mom_growth"], sql["top_customers"]
    total = svc.total_cost.sum()
    avg_growth = mom.mom_growth_pct.dropna().mean()
    first, last = mom.cost.iloc[0], mom.cost.iloc[-1]
    at_risk = trends[trends.change_pct < -30].sort_values("prev_cost", ascending=False)
    growing = trends[trends.change_pct > 15]
    top3_share = top.total_cost.head(3).sum() / total * 100
    least_adopted = adoption.mean().sort_values().index[0]

    L = []
    L.append("# Data Orbit - AWS usage insights\n")
    L.append(f"- **Total spend:** {usd(total)} across {len(trends)} active customers and {len(svc)} services.")
    L.append(f"- **Trend:** monthly cost moved from {usd(first)} to {usd(last)} "
             f"({(last / first - 1) * 100:+.0f}%), averaging {avg_growth:+.1f}% month over month.")
    L.append(f"- **Biggest service:** {svc.service.iloc[0]} at {svc.pct_of_total.iloc[0]}% of spend; "
             f"smallest is {svc.service.iloc[-1]} at {svc.pct_of_total.iloc[-1]}%.")
    L.append(f"- **Best industry by cost per customer:** {ind.sort_values('cost_per_customer').industry.iloc[-1]} "
             f"({usd(ind.cost_per_customer.max())} each).")
    L.append(f"- **Concentration:** the top 3 customers account for {top3_share:.1f}% of spend.")
    L.append(f"- **Growing accounts:** {len(growing)} customers grew more than 15% over the last quarter.")
    L.append(f"- **Churn risk:** {len(at_risk)} customers cut spend by more than 30%, "
             f"{usd(at_risk.prev_cost.sum() - at_risk.recent_cost.sum())} lost per quarter.")
    L.append(f"- **Cross-sell:** {len(cross)} growing customers use 2 or fewer services. "
             f"Least adopted service overall: {least_adopted}.\n")
    L.append("## Top 10 customers\n")
    L.append(top.to_string(index=False))
    L.append("\n## Churn-risk customers (top 10)\n")
    cols = ["company", "tier", "prev_cost", "recent_cost", "change_pct"]
    L.append(at_risk[cols].head(10).round(1).to_string(index=False))
    L.append("\n## Cross-sell targets (top 10)\n")
    L.append(cross.head(10).round(1).to_string(index=False))
    (OUT / "report.md").write_text("\n".join(L), encoding="utf-8")
    return "\n".join(L[:9])


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="Data Orbit - AWS usage analysis")
    ap.add_argument("--customers", help="customers CSV")
    ap.add_argument("--usage", help="usage CSV")
    args = ap.parse_args()

    OUT.mkdir(exist_ok=True)
    customers, usage = load_data(args)
    con = build_db(customers, usage)

    sql = run_sql(con)
    for name, df in sql.items():
        df.to_csv(OUT / f"{name}.csv", index=False)

    trends = customer_trends(customers, usage)
    adoption = service_adoption(customers, usage)
    cross = cross_sell(trends, adoption)
    trends.to_csv(OUT / "customer_trends.csv", index=False)
    cross.to_csv(OUT / "cross_sell_targets.csv", index=False)

    make_charts(sql, trends, adoption)
    summary = write_report(sql, trends, cross, adoption)
    print("\n" + summary)
    print(f"\nSaved charts, CSVs and report.md to {OUT.resolve()}")


if __name__ == "__main__":
    main()
