from __future__ import annotations

import os
import requests
import pandas as pd

from .analytics import build_supplier_summary, dashboard_metrics, prepare_orders


def _format_money(value: float) -> str:
    return f"{value:,.0f}"


def rule_based_answer(question: str, suppliers: pd.DataFrame, orders: pd.DataFrame) -> str:
    q = question.lower()
    o = prepare_orders(orders)
    summary = build_supplier_summary(suppliers, orders)
    metrics = dashboard_metrics(orders)

    if any(word in q for word in ["延期", "逾期", "delay", "overdue", "late"]):
        overdue = o[o["is_overdue"]].sort_values("due_date")
        if overdue.empty:
            return "当前数据中没有识别到已逾期且尚未完全收货的采购订单。注意：这只代表当前订单数据，不代表历史准时交付率。"
        lines = [f"当前识别到 {len(overdue)} 笔逾期未完成订单，未收货金额估算约 ¥{_format_money(overdue['unreceived_value_estimate'].sum())}。", "", "优先核查："]
        for _, row in overdue.head(8).iterrows():
            due = row["due_date"].strftime("%Y-%m-%d") if pd.notna(row["due_date"]) else "未设置交期"
            lines.append(f"- {row['order_id']}｜{row['supplier_name']}｜交期 {due}｜已收货 {row['received_pct']:.0f}%")
        lines += ["", "建议：先联系供应商确认剩余数量和可承诺交期，再检查是否有替代供应商或可调整的库存。"]
        return "\n".join(lines)

    if any(word in q for word in ["供应商", "supplier", "哪家"]):
        ranked = summary[summary["open_orders"] > 0].sort_values(["overdue_rate", "overdue_open_orders"], ascending=False)
        if ranked.empty:
            return "当前没有未完成采购订单，暂时无法按在途订单评估供应商风险。"
        lines = ["按当前未完成订单的逾期比例排序（这是规则统计，不是机器学习预测）：", ""]
        for _, row in ranked.head(8).iterrows():
            lines.append(f"- {row['supplier_name']}：未完成 {int(row['open_orders'])} 笔，逾期 {int(row['overdue_open_orders'])} 笔，逾期比例 {row['overdue_rate']:.1f}%")
        lines += ["", "注意：该指标受订单数量影响；要计算真正的历史准时交付率，需要接入 Purchase Receipt 收货明细，并将实际收货日期与承诺交期逐笔匹配。"]
        return "\n".join(lines)

    if any(word in q for word in ["金额", "成本", "采购额", "value", "cost"]):
        return (
            f"当前采购订单总金额约 ¥{_format_money(metrics['total_order_value'])}；"
            f"未完成订单未收货金额估算约 ¥{_format_money(metrics['open_value_estimate'])}；"
            f"其中逾期订单未收货金额估算约 ¥{_format_money(metrics['overdue_value_estimate'])}。\n\n"
            "注意：未收货金额是按订单总额 × (1 - 已收货百分比) 估算，不等同于 ERP 财务账面余额。"
        )

    return (
        f"当前数据概览：{metrics['purchase_orders']} 笔采购订单，{metrics['open_orders']} 笔未完成，"
        f"{metrics['overdue_orders']} 笔逾期。采购订单总金额约 ¥{_format_money(metrics['total_order_value'])}。\n\n"
        "你可以问我：哪些订单逾期了？哪些供应商的未完成订单逾期比例较高？目前未收货金额估算是多少？"
    )


def answer_question(question: str, suppliers: pd.DataFrame, orders: pd.DataFrame) -> tuple[str, str]:
    """Use an optional OpenAI-compatible endpoint; otherwise provide transparent rule-based analysis."""
    base_url = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    if not (base_url and api_key and model):
        return rule_based_answer(question, suppliers, orders), "规则分析模式（未调用外部大模型）"

    o = prepare_orders(orders)
    s = build_supplier_summary(suppliers, orders)
    metrics = dashboard_metrics(orders)
    # Only send aggregate/anonymized information to the LLM, not raw purchase-order rows.
    anonymized_suppliers = []
    for index, row in s.head(8).reset_index(drop=True).iterrows():
        anonymized_suppliers.append({
            "supplier_label": f"Supplier {index + 1}",
            "open_orders": int(row["open_orders"]),
            "overdue_open_orders": int(row["overdue_open_orders"]),
            "overdue_rate_pct": round(float(row["overdue_rate"]), 1),
            "open_value_estimate": round(float(row["open_value_estimate"]), 2),
        })
    context = {
        "dashboard_metrics": metrics,
        "supplier_summary_anonymized": anonymized_suppliers,
        "overdue_order_count": int(o["is_overdue"].sum()) if not o.empty else 0,
        "data_limitations": [
            "This starter estimates unreceived order value from order value and received percentage.",
            "Historical on-time delivery rate is not calculated because actual receipt-item dates are not yet ingested.",
            "Supplier labels are anonymized before sending to the LLM."
        ],
    }
    try:
        response = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0.2,
                "messages": [
                    {"role": "system", "content": "You are a supply-chain analytics assistant. Use only the supplied data. Do not invent metrics. Distinguish observed facts from estimates. State limitations. Respond in Chinese."},
                    {"role": "user", "content": f"分析数据：{context}\n\n问题：{question}"},
                ],
            },
            timeout=45,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return content, f"外部大模型模式（{model}；仅发送聚合/匿名化数据）"
    except Exception as exc:  # keep the app usable if an optional provider is unavailable
        fallback = rule_based_answer(question, suppliers, orders)
        return f"大模型调用失败，已退回规则分析。原因：{exc}\n\n{fallback}", "规则分析回退模式"
