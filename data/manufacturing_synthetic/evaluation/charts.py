"""Offline evaluation charts built with the project's existing Plotly dependency."""

from html import escape

import plotly.graph_objects as go
from plotly.io import to_html
from plotly.subplots import make_subplots


def write_charts(path, scores, predictions, replenishment):
    comparison = make_subplots(rows=2, cols=3, subplot_titles=[
        f"{target} · {horizon} week"
        for horizon in (1, 4)
        for target in ("Finished demand", "Actual fulfillment", "Raw consumption")
    ])
    titles = {"finished_demand": 1, "actual_fulfillment": 2, "raw_consumption": 3}
    models = tuple(dict.fromkeys(row["model"] for row in scores))
    for target, column in titles.items():
        for horizon, row_index in ((1, 1), (4, 2)):
            results = [row for row in scores if row["level"] == "unit_overall"
                       and row["target"] == target and row["horizon_weeks"] == horizon]
            for unit in sorted({row["uom"] for row in results}):
                by_model = {row["model"]: row["wape"] for row in results if row["uom"] == unit}
                comparison.add_trace(go.Bar(
                    name=unit, x=models, y=[100 * by_model[m] if by_model[m] is not None else None for m in models],
                    legendgroup=unit, showlegend=target != "actual_fulfillment" and horizon == 1,
                ), row=row_index, col=column)
    comparison.update_yaxes(title_text="WAPE (%)")
    comparison.update_xaxes(tickangle=-32)
    comparison.update_layout(title="Walk-forward forecast error by target and stock unit", height=680, barmode="group")

    rows = [row for row in predictions if row["target"] == "finished_demand"]
    sequence = make_subplots(rows=2, cols=1, subplot_titles=["One-week totals", "Four-week totals per origin"])
    selectors = []
    skus = sorted({row["sku"] for row in rows})
    for n, sku in enumerate(skus):
        for horizon, y in ((1, 1), (4, 2)):
            series = [row for row in rows if row["sku"] == sku and row["horizon_weeks"] == horizon]
            for model in ("Actual", *models):
                selected = [row for row in series if row["model"] == (models[0] if model == "Actual" else model)]
                sequence.add_trace(go.Scatter(
                    x=[row["forecast_origin"] for row in selected],
                    y=[row["actual" if model == "Actual" else "forecast"] for row in selected],
                    name=model, mode="lines+markers", legendgroup=model, showlegend=y == 1,
                    visible=n == 0, line={"dash": "solid" if model == "Actual" else "dot"},
                ), row=y, col=1)
        selectors.append({"label": sku.rsplit("-", 2)[-2] + "-" + sku.rsplit("-", 1)[-1], "method": "update",
                          "args": [{"visible": [i // (2 * (len(models) + 1)) == n
                                                for i in range(len(skus) * 2 * (len(models) + 1))]},
                                   {"title": f"Finished demand · {sku}"}]})
    sequence.update_yaxes(title_text="Nos")
    sequence.update_xaxes(title_text="Forecast origin", row=2, col=1)
    sequence.update_layout(title=f"Finished demand · {skus[0]}", height=690,
                           updatemenus=[{"buttons": selectors, "x": 1, "y": 1.12}])

    stock = make_subplots(rows=1, cols=3, subplot_titles=[
        "Stockout rate (%)", "Macro SKU fill rate (%)", "Average on-hand value (USD)",
    ])
    policies = [row["policy"] for row in replenishment]
    for column, (key, scale) in enumerate((
        ("stockout_rate", 100), ("macro_sku_fill_rate", 100), ("average_on_hand_value_usd", 1),
    ), 1):
        stock.add_trace(go.Bar(x=policies, y=[row[key] * scale for row in replenishment], showlegend=False),
                        row=1, col=column)
    stock.update_xaxes(tickangle=-17)
    stock.update_layout(title="Paired raw-material replenishment simulation", height=400)

    sections = [
        ("comparison", comparison), ("actual-predicted", sequence), ("replenishment", stock),
    ]
    for _, figure in sections:
        figure.update_layout(template="plotly_white", font={"family": "Arial, sans-serif"})
    html = "".join(to_html(fig, full_html=False, include_plotlyjs=i == 0, div_id=identifier)
                   for i, (identifier, fig) in enumerate(sections))
    path.write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Linvanta forecasting evaluation</title><style>body{font:16px system-ui;margin:2rem;max-width:1400px}'
        'p{color:#596477}</style><h1>Linvanta forecasting evaluation</h1>'
        f'<p>{escape("SYNTHETIC dataset · chronological holdout and paired supply trials")}</p>{html}</html>',
        encoding="utf-8",
    )
