# Calculs exécutés dans Pyodide sur le dataset actif; df contient déjà les filtres sélectionnés.

# Filtres structurés : []

row_count = int(len(df))

kpis.append({"id": "count:__rows__", "label": "Commandes", "value": row_count, "unit": "", "detail": "Nombre de lignes après filtre", "question": "Nombre de lignes du dataset après filtre", "aggregation": "count", "metric_column": ""})

metric_values = pd.to_numeric(df["Montant"], errors="coerce").dropna()

kpis.append({"id": "sum:Montant", "label": "Chiffre d’affaires", "value": float(metric_values.sum()), "unit": "", "detail": "Somme calculée sur les lignes filtrées", "question": "Somme de Montant", "aggregation": "sum", "metric_column": "Montant"})

kpis.append({"id": "mean:Montant", "label": "Panier moyen", "value": float(metric_values.mean()) if len(metric_values) else 0.0, "unit": "", "detail": "Moyenne calculée sur les valeurs numériques présentes", "question": "Moyenne de Montant", "aggregation": "mean", "metric_column": "Montant"})

kpis.append({"id": "distinct:Region", "label": "Régions actives", "value": int(df["Region"].nunique()), "unit": "", "detail": "Nombre de valeurs distinctes dans Region", "question": "Nombre de valeurs distinctes de Region", "aggregation": "distinct", "metric_column": "Region"})

chart_0 = {"chart_type": "bar", "title": "Chiffre d’affaires par Canal", "x_label": "Canal", "y_label": "Chiffre d’affaires", "unit": ""}
grouped_0 = df.groupby("Canal", dropna=False)["Montant"].sum().reset_index(name="value")
grouped_0 = grouped_0.sort_values("value", ascending=False).head(12)
chart_0["points"] = [{"x": str(row["Canal"]), "y": float(row["value"])} for row in grouped_0.to_dict("records")]
charts.append(chart_0)

chart_1 = {"chart_type": "line", "title": "Chiffre d’affaires dans le temps", "x_label": "Date", "y_label": "Chiffre d’affaires", "unit": ""}
grouped_1 = df.groupby("Date", dropna=False)["Montant"].sum().reset_index(name="value")
grouped_1 = grouped_1.sort_values("Date").tail(24)
chart_1["points"] = [{"x": str(row["Date"]), "y": float(row["value"])} for row in grouped_1.to_dict("records")]
charts.append(chart_1)

chart_2 = {"chart_type": "histogram", "title": "Distribution · Montant", "x_label": "Montant", "y_label": "Chiffre d’affaires", "unit": ""}
values_2 = pd.to_numeric(df["Montant"], errors="coerce").dropna()
bins_2 = pd.cut(values_2, bins=8).value_counts(sort=False)
chart_2["points"] = [{"x": str(label), "y": float(value)} for label, value in zip(bins_2.index.astype(str).tolist(), bins_2.tolist())]
charts.append(chart_2)

chart_3 = {"chart_type": "bar", "title": "Chiffre d’affaires par Region", "x_label": "Region", "y_label": "Chiffre d’affaires", "unit": ""}
grouped_3 = df.groupby("Region", dropna=False)["Montant"].sum().reset_index(name="value")
grouped_3 = grouped_3.sort_values("value", ascending=False).head(12)
chart_3["points"] = [{"x": str(row["Region"]), "y": float(row["value"])} for row in grouped_3.to_dict("records")]
charts.append(chart_3)

result = {"lignes": row_count, "indicateurs": kpis, "graphiques": len(charts)}