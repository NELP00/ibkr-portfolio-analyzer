using System.Globalization;
using System.Net;
using System.Text;
using IbkrPortfolioAnalyzer.Models;

namespace IbkrPortfolioAnalyzer.Reporting;

public sealed class HtmlReportExporter
{
    public void Export(PortfolioAnalysisReport report, string filePath)
    {
        string ccy = WebUtility.HtmlEncode(report.BaseCurrency);
        var sb = new StringBuilder();

        sb.AppendLine("<!DOCTYPE html>");
        sb.AppendLine("<html lang=\"en\">");
        sb.AppendLine("<head>");
        sb.AppendLine("  <meta charset=\"utf-8\" />");
        sb.AppendLine("  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />");
        sb.AppendLine($"  <title>IBKR Portfolio Analysis - {WebUtility.HtmlEncode(report.AccountId)}</title>");
        sb.AppendLine("  <style>");
        sb.AppendLine("    :root { --bg:#0f172a; --card:#1e293b; --text:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8; --green:#4ade80; --red:#f87171; --border:#334155; }");
        sb.AppendLine("    * { box-sizing: border-box; }");
        sb.AppendLine("    body { margin:0; padding:24px; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--text); }");
        sb.AppendLine("    .container { max-width:1200px; margin:0 auto; }");
        sb.AppendLine("    h1 { margin:0 0 6px; font-size:24px; }");
        sb.AppendLine("    .subtitle { color:var(--muted); font-size:14px; margin-bottom:20px; }");
        sb.AppendLine("    .kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:14px; margin-bottom:24px; }");
        sb.AppendLine("    .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; }");
        sb.AppendLine("    .kpi-label { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:0.05em; }");
        sb.AppendLine("    .kpi-val { font-size:22px; font-weight:700; margin-top:6px; }");
        sb.AppendLine("    .kpi-sub { color:var(--muted); font-size:12px; margin-top:4px; }");
        sb.AppendLine("    .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(350px,1fr)); gap:16px; margin-bottom:24px; }");
        sb.AppendLine("    h2 { margin:0 0 12px; font-size:16px; color:var(--accent); }");
        sb.AppendLine("    .bar-row { margin-bottom:10px; }");
        sb.AppendLine("    .bar-head { display:flex; justify-content:space-between; font-size:13px; margin-bottom:4px; }");
        sb.AppendLine("    .bar-track { height:8px; background:#0f172a; border-radius:4px; overflow:hidden; }");
        sb.AppendLine("    .bar-fill { height:100%; background:var(--accent); border-radius:4px; }");
        sb.AppendLine("    .bar-fill.neg { background:var(--red); }");
        sb.AppendLine("    table { width:100%; border-collapse:collapse; font-size:13px; }");
        sb.AppendLine("    th, td { padding:9px 10px; border-bottom:1px solid var(--border); text-align:left; }");
        sb.AppendLine("    th { color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; }");
        sb.AppendLine("    td.num, th.num { text-align:right; font-variant-numeric:tabular-nums; }");
        sb.AppendLine("    .pos { color:var(--green); }");
        sb.AppendLine("    .neg { color:var(--red); }");
        sb.AppendLine("  </style>");
        sb.AppendLine("</head>");
        sb.AppendLine("<body>");
        sb.AppendLine("<div class=\"container\">");
        sb.AppendLine($"  <h1>IBKR Portfolio Allocation &amp; Exposure</h1>");
        sb.AppendLine($"  <div class=\"subtitle\">Account: {WebUtility.HtmlEncode(report.AccountId)} &middot; Base Currency: {ccy} &middot; As Of: {report.AsOfUtc:yyyy-MM-dd HH:mm:ss} UTC</div>");

        // KPI Cards
        sb.AppendLine("  <div class=\"kpis\">");
        AppendKpi(sb, "Net Liquidation (NAV)", $"{FormatNum(report.NetLiquidation)} {ccy}", $"{report.Positions.Count} open positions");
        AppendKpi(sb, "Net / Gross Exposure", $"{report.NetExposurePercent:F1}% / {report.GrossLeverage:F2}x", $"Long {FormatNum(report.LongExposureBase)} | Short {FormatNum(report.ShortExposureBase)}");
        AppendKpi(sb, "Total Cash", $"{FormatNum(report.TotalCashBase)} {ccy}", $"{(report.NetLiquidation != 0m ? (report.TotalCashBase / report.NetLiquidation) * 100m : 0m):F1}% of NAV");
        AppendKpi(sb, "Unrealized P&L", $"{(report.TotalUnrealizedPnlBase >= 0m ? "+" : "")}{FormatNum(report.TotalUnrealizedPnlBase)} {ccy}", $"Top 5 Conc: {report.Top5ConcentrationPercent:F1}% | Eff. N: {report.EffectivePositionCount:F1}", report.TotalUnrealizedPnlBase >= 0m ? "pos" : "neg");
        sb.AppendLine("  </div>");

        // Allocation charts
        sb.AppendLine("  <div class=\"grid\">");
        AppendAllocationCard(sb, "Asset Class Allocation", report.AssetClassAllocation, ccy);
        AppendAllocationCard(sb, "Sector Allocation", report.SectorAllocation, ccy);
        AppendCurrencyCard(sb, "Currency Exposure", report.CurrencyExposure, ccy);
        sb.AppendLine("  </div>");

        // Positions Table
        sb.AppendLine("  <div class=\"card\">");
        sb.AppendLine("    <h2>All Holdings</h2>");
        sb.AppendLine("    <table>");
        sb.AppendLine($"      <thead><tr><th>Symbol</th><th>Name</th><th>Asset Class</th><th>Sector</th><th>CCY</th><th class=\"num\">Qty</th><th class=\"num\">Value ({ccy})</th><th class=\"num\">% NAV</th><th class=\"num\">Unrl P&amp;L ({ccy})</th></tr></thead>");
        sb.AppendLine("      <tbody>");
        foreach (var p in report.Positions)
        {
            string pnlClass = p.UnrealizedPnlBase >= 0m ? "pos" : "neg";
            sb.AppendLine(
                $"        <tr><td><strong>{WebUtility.HtmlEncode(p.Symbol)}</strong></td>" +
                $"<td>{WebUtility.HtmlEncode(p.DisplayName)}</td>" +
                $"<td>{WebUtility.HtmlEncode(p.AssetClass)}</td>" +
                $"<td>{WebUtility.HtmlEncode(p.Sector)}</td>" +
                $"<td>{WebUtility.HtmlEncode(p.Currency)}</td>" +
                $"<td class=\"num\">{p.Quantity.ToString("N2", CultureInfo.InvariantCulture)}</td>" +
                $"<td class=\"num\">{FormatNum(p.MarketValueBase)}</td>" +
                $"<td class=\"num\">{p.WeightOfNavPercent:F2}%</td>" +
                $"<td class=\"num {pnlClass}\">{(p.UnrealizedPnlBase >= 0m ? "+" : "")}{FormatNum(p.UnrealizedPnlBase)}</td></tr>");
        }
        sb.AppendLine("      </tbody>");
        sb.AppendLine("    </table>");
        sb.AppendLine("  </div>");
        sb.AppendLine("</div>");
        sb.AppendLine("</body>");
        sb.AppendLine("</html>");

        string? dir = Path.GetDirectoryName(Path.GetFullPath(filePath));
        if (!string.IsNullOrEmpty(dir))
        {
            Directory.CreateDirectory(dir);
        }

        File.WriteAllText(filePath, sb.ToString(), Encoding.UTF8);
    }

    private static void AppendKpi(StringBuilder sb, string label, string value, string sub, string valClass = "")
    {
        sb.AppendLine("    <div class=\"card\">");
        sb.AppendLine($"      <div class=\"kpi-label\">{WebUtility.HtmlEncode(label)}</div>");
        sb.AppendLine($"      <div class=\"kpi-val {valClass}\">{WebUtility.HtmlEncode(value)}</div>");
        sb.AppendLine($"      <div class=\"kpi-sub\">{WebUtility.HtmlEncode(sub)}</div>");
        sb.AppendLine("    </div>");
    }

    private static void AppendAllocationCard(StringBuilder sb, string title, IReadOnlyList<AllocationBucket> buckets, string ccy)
    {
        sb.AppendLine("    <div class=\"card\">");
        sb.AppendLine($"      <h2>{WebUtility.HtmlEncode(title)}</h2>");
        foreach (var b in buckets)
        {
            decimal width = Math.Clamp(Math.Abs(b.WeightOfNavPercent), 0m, 100m);
            string fillClass = b.WeightOfNavPercent < 0m ? "neg" : "";
            sb.AppendLine("      <div class=\"bar-row\">");
            sb.AppendLine($"        <div class=\"bar-head\"><span>{WebUtility.HtmlEncode(b.Name)}</span><span>{FormatNum(b.MarketValueBase)} {ccy} ({b.WeightOfNavPercent:F1}%)</span></div>");
            sb.AppendLine($"        <div class=\"bar-track\"><div class=\"bar-fill {fillClass}\" style=\"width:{width.ToString("F1", CultureInfo.InvariantCulture)}%\"></div></div>");
            sb.AppendLine("      </div>");
        }
        sb.AppendLine("    </div>");
    }

    private static void AppendCurrencyCard(StringBuilder sb, string title, IReadOnlyList<CurrencyExposureBucket> buckets, string ccy)
    {
        sb.AppendLine("    <div class=\"card\">");
        sb.AppendLine($"      <h2>{WebUtility.HtmlEncode(title)}</h2>");
        foreach (var b in buckets)
        {
            decimal width = Math.Clamp(Math.Abs(b.WeightOfNavPercent), 0m, 100m);
            string fillClass = b.WeightOfNavPercent < 0m ? "neg" : "";
            sb.AppendLine("      <div class=\"bar-row\">");
            sb.AppendLine($"        <div class=\"bar-head\"><span>{WebUtility.HtmlEncode(b.Currency)} (FX {b.FxRateToBase:F4})</span><span>{FormatNum(b.TotalExposureBase)} {ccy} ({b.WeightOfNavPercent:F1}%)</span></div>");
            sb.AppendLine($"        <div class=\"bar-track\"><div class=\"bar-fill {fillClass}\" style=\"width:{width.ToString("F1", CultureInfo.InvariantCulture)}%\"></div></div>");
            sb.AppendLine("      </div>");
        }
        sb.AppendLine("    </div>");
    }

    private static string FormatNum(decimal amount) =>
        amount.ToString("N2", CultureInfo.InvariantCulture);
}
