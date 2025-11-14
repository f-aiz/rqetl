import pandas as pd

p = "work/cleaned/105f5d2c7ec742559ecde3975a7ddaf3_salesAUG_AR_cleaned.csv"
df = pd.read_csv(p)

df["source_file"] = "105f5d2c7ec742559ecde3975a7ddaf3_salesAUG.xlsx"
df["source_sheet"] = "AR"

df.to_csv(p, index=False)
print("Updated source_file and source_sheet in:", p)
