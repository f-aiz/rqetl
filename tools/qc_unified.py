# tools/qc_unified.py
import pandas as pd
p = "work/unified/unified_local_run.csv"
df = pd.read_csv(p, parse_dates=["entry_date", "invoice_date"], keep_default_na=True)

print("Rows:", len(df))
print("\nColumns:", df.columns.tolist())

# null counts and percent
nulls = df.isna().sum()
pct = (nulls / len(df) * 100).round(2)
print("\nNull counts and % (showing >0):")
for c in df.columns:
    if nulls[c] > 0:
        print(f"  {c}: {nulls[c]} ({pct[c]}%)")

# invoice amount summary
if "invoice_amount" in df.columns:
    print("\nInvoice amount summary:")
    print(df["invoice_amount"].describe())
    print("Total invoice_amount (sum):", df["invoice_amount"].sum())

# check invoice_number uniqueness and trailing spaces
if "invoice_number" in df.columns:
    print("\ninvoice_number stats:")
    s = df["invoice_number"].astype(str)
    print("  unique:", s.nunique())
    # trailing or leading spaces
    trim_diff = (s != s.str.strip()).sum()
    print("  rows with leading/trailing spaces in invoice_number:", int(trim_diff))

# list top 10 customers by sum(invoice_amount)
if "customer_name" in df.columns and "invoice_amount" in df.columns:
    top = df.groupby("customer_name", dropna=True)["invoice_amount"].sum().sort_values(ascending=False).head(10)
    print("\nTop customers by invoice_amount (top 10):")
    print(top)

# sample rows with odd values: negative amounts or very large
if "invoice_amount" in df.columns:
    negs = df[df["invoice_amount"] < 0]
    if not negs.empty:
        print("\nRows with negative invoice_amount:")
        print(negs.head(5).to_string(index=False))
