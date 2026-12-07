import csv
from datetime import UTC, date, datetime
from io import BytesIO, StringIO
from typing import Any
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.dependencies import AdminUserId

router = APIRouter(prefix="/admin/analytics", tags=["Analytics"])


class AnalyticsExport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    orders: dict[str, Any]
    payments: dict[str, Any]
    customers: dict[str, Any] | None = None
    products: dict[str, Any] | None = None


def _rows(report: AnalyticsExport) -> list[tuple[str, str]]:
    orders, payments = report.orders, report.payments
    current = orders.get("current", {})
    customers, products = report.customers or {}, report.products or {}
    buyers = int(current.get("purchasing_customers", 0) or 0)
    repeated = int(current.get("repeat_customers", 0) or 0)
    return [
        ("Report generated", datetime.now(UTC).isoformat()),
        ("Date range", f"{orders.get('start_date', '')} – {orders.get('end_date', '')}"),
        ("Currency", "INR"), ("Timezone", "Asia/Kolkata"),
        ("Gross item sales", str(current.get("gross_items", ""))),
        ("Captured revenue (INR)", f"{payments.get('captured_revenue_paise', 0) / 100:.2f}"),
        ("Completed refunds (INR)", f"{payments.get('completed_refunds_paise', 0) / 100:.2f}"),
        ("Net revenue (INR)", f"{payments.get('net_revenue_paise', 0) / 100:.2f}"),
        ("Paid orders", str(current.get("paid_orders", ""))),
        ("Total orders", str(orders.get("total_orders", ""))),
        ("Average order value (INR)", f"{payments.get('captured_revenue_paise', 0) / 100 / max(current.get('paid_orders', 0), 1):.2f}"),
        ("Discounts", str(current.get("discounts", ""))),
        ("Repeat customers", str(current.get("repeat_customers", ""))),
        ("Repeat purchase rate", f"{(repeated / buyers * 100) if buyers else 0:.1f}%"),
        ("Returning customers", str(current.get("returning_customers", ""))),
        ("Total customers", str(customers.get("total_customers", ""))),
        ("New customers", str(customers.get("new_customers", ""))),
        ("Total products", str(products.get("total_products", ""))),
        ("Low-stock products", str(products.get("low_stock_products", ""))),
        ("Out-of-stock products", str(products.get("out_of_stock_products", ""))),
    ]


@router.post("/export")
async def export_analytics(
    report: AnalyticsExport,
    _admin: AdminUserId,
    format: str = Query(pattern="^(csv|xlsx|pdf)$"),
) -> Response:
    start, end = report.orders.get("start_date"), report.orders.get("end_date")
    if not isinstance(start, str) or not isinstance(end, str) or start > end:
        raise HTTPException(status_code=422, detail="The report date range is invalid.")
    try:
        parsed_start, parsed_end = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="The report dates must use YYYY-MM-DD.") from error
    if (parsed_end - parsed_start).days > 365 or report.payments.get("start_date") != start or report.payments.get("end_date") != end:
        raise HTTPException(status_code=422, detail="The report range is inconsistent or too large.")
    rows = _rows(report)
    filename = f"sales-analytics-{start}-{end}.{format}"
    if format == "csv":
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(("Metric", "Value"))
        writer.writerows(rows)
        writer.writerow(())
        writer.writerow(("Product", "Units", "Sales INR"))
        for item in report.orders.get("top_products", [])[:100]:
            writer.writerow((str(item.get("name", ""))[:200], item.get("quantity", 0), item.get("sales", 0)))
        writer.writerow(())
        writer.writerow(("Daily trend", "Captured INR", "Refunded INR", "Net INR", "Payments"))
        for item in report.payments.get("daily", []):
            writer.writerow((item.get("date", ""), int(item.get("captured_paise", 0)) / 100,
                             int(item.get("refund_paise", 0)) / 100,
                             (int(item.get("captured_paise", 0)) - int(item.get("refund_paise", 0))) / 100,
                             item.get("payments", 0)))
        writer.writerow(())
        writer.writerow(("Order status", "Orders"))
        for item in report.orders.get("order_statuses", []):
            writer.writerow((str(item.get("status", "")), item.get("orders", 0)))
        writer.writerow(())
        writer.writerow(("Coupon", "Redemptions", "Discount INR"))
        for item in report.orders.get("coupons", []):
            writer.writerow((str(item.get("code", "")), item.get("redemptions", 0), item.get("discount", 0)))
        payload, content_type = output.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8"
    elif format == "xlsx":
        from openpyxl import Workbook
        workbook = Workbook()
        summary = workbook.active
        summary.title = "Summary"
        summary.append(("Metric", "Value"))
        for row in rows:
            summary.append(row)
        detail = workbook.create_sheet("Products")
        detail.append(("Product", "Units", "Sales INR"))
        for item in report.orders.get("top_products", [])[:100]:
            detail.append((str(item.get("name", ""))[:200], int(item.get("quantity", 0)), float(item.get("sales", 0))))
        trends = workbook.create_sheet("Daily trend")
        trends.append(("Date", "Captured INR", "Refunded INR", "Net INR", "Payments"))
        for item in report.payments.get("daily", []):
            captured, refunded = int(item.get("captured_paise", 0)), int(item.get("refund_paise", 0))
            trends.append((item.get("date", ""), captured / 100, refunded / 100, (captured - refunded) / 100, item.get("payments", 0)))
        statuses = workbook.create_sheet("Order statuses")
        statuses.append(("Status", "Orders"))
        for item in report.orders.get("order_statuses", []):
            statuses.append((str(item.get("status", "")), int(item.get("orders", 0))))
        coupons = workbook.create_sheet("Coupons")
        coupons.append(("Code", "Redemptions", "Discount INR"))
        for item in report.orders.get("coupons", []):
            coupons.append((str(item.get("code", "")), int(item.get("redemptions", 0)), float(item.get("discount", 0))))
        output = BytesIO()
        workbook.save(output)
        payload, content_type = output.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
        output = BytesIO()
        doc = SimpleDocTemplate(output, pagesize=A4, title="JebicksonShop Sales Analytics")
        story: list[Any] = [Paragraph("JebicksonShop · Sales Analytics", getSampleStyleSheet()["Title"]),
                            Paragraph(f"Period: {escape(start)} – {escape(end)} · INR · Asia/Kolkata", getSampleStyleSheet()["Normal"]), Spacer(1, 16)]
        story.append(Table([[escape(key), escape(value)] for key, value in rows], colWidths=[190, 300], repeatRows=1,
                           style=TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7eee5")),
                                             ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#cdd6cb")),
                                             ("VALIGN", (0, 0), (-1, -1), "TOP")])))
        story.extend([Spacer(1, 18), Paragraph("Daily trend", getSampleStyleSheet()["Heading2"]),
                      Table([["Date", "Captured INR", "Refunded INR", "Net INR", "Payments"]] + [[
                          str(item.get("date", "")), f"{int(item.get('captured_paise', 0)) / 100:.2f}",
                          f"{int(item.get('refund_paise', 0)) / 100:.2f}",
                          f"{(int(item.get('captured_paise', 0)) - int(item.get('refund_paise', 0))) / 100:.2f}",
                          str(item.get("payments", 0))] for item in report.payments.get("daily", [])], repeatRows=1)])
        story.extend([Spacer(1, 18), Paragraph("Order status distribution", getSampleStyleSheet()["Heading2"]),
                      Table([["Status", "Orders"]] + [[escape(str(item.get("status", ""))), str(item.get("orders", 0))] for item in report.orders.get("order_statuses", [])], repeatRows=1)])
        story.extend([Spacer(1, 18), Paragraph("Best-selling products", getSampleStyleSheet()["Heading2"]),
                      Table([["Product", "Units", "Sales INR"]] + [[escape(str(item.get("name", ""))[:200]), str(item.get("quantity", 0)), str(item.get("sales", 0))] for item in report.orders.get("top_products", [])[:100]], repeatRows=1)])
        story.extend([Spacer(1, 18), Paragraph("Coupon performance", getSampleStyleSheet()["Heading2"]),
                      Table([["Coupon", "Uses", "Discount INR"]] + [[escape(str(item.get("code", ""))), str(item.get("redemptions", 0)), str(item.get("discount", 0))] for item in report.orders.get("coupons", [])], repeatRows=1)])
        doc.build(story)
        payload, content_type = output.getvalue(), "application/pdf"
    return Response(payload, media_type=content_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "private, no-store"})
