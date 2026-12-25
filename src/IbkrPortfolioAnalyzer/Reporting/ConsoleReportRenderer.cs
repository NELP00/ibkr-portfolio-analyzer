using System.Globalization;
using System.Text;
using IbkrPortfolioAnalyzer.Models;

namespace IbkrPortfolioAnalyzer.Reporting;

public sealed class ConsoleReportRenderer
{
    private const int BarWidth = 24;

    public string Render(PortfolioAnalysisReport report, int topHoldingsCount = 15)
    {
        var sb = new StringBuilder();
        string ccy = report.BaseCurrency;

        sb.AppendLine("================================================================================");
        sb.AppendLine($" IBKR PORTFOLIO ALLOCATION & EXPOSURE REPORT");
        sb.AppendLine($" Account: {report.AccountId}   |   Base Currency: {ccy}   |   As Of: {report.AsOfUtc:yyyy-MM-dd HH:mm:ss} UTC");
        sb.AppendLine("================================================================================");
        sb.AppendLine();

        // 1. Portfolio Summary
        sb.AppendLine("PORTFOLIO SUMMARY");
        sb.AppendLine("--------------------------------------------------------------------------------");
        sb.AppendLine($"  Net Liquidation (NAV):   {FormatMoney(report.NetLiquidation, ccy),18}");
        sb.AppendLine($"  Total Cash:              {FormatMoney(report.TotalCashBase, ccy),18}   ({SafePercent(report.TotalCashBase, report.NetLiquidation),6:F2}% of NAV)");
        sb.AppendLine($"  Long Exposure:           {FormatMoney(report.LongExposureBase, ccy),18}   ({SafePercent(report.LongExposureBase, report.NetLiquidation),6:F2}% of NAV)");
        sb.AppendLine($"  Short Exposure:          {FormatMoney(report.ShortExposureBase, ccy),18}   ({SafePercent(report.ShortExposureBase, report.NetLiquidation),6:F2}% of NAV)");
        sb.AppendLine($"  Gross Exposure:          {FormatMoney(report.GrossExposureBase, ccy),18}   (Gross Leverage: {report.GrossLeverage:F2}x)");
        sb.AppendLine($"  Net Exposure:            {FormatMoney(report.NetExposureBase, ccy),18}   ({report.NetExposurePercent,6:F2}% of NAV)");
        sb.AppendLine($"  Total Unrealized P&L:    {FormatSignedMoney(report.TotalUnrealizedPnlBase, ccy),18}");
        sb.AppendLine($"  Positions:               {report.Positions.Count,18}   (Top 5: {report.Top5ConcentrationPercent:F1}%, Top 10: {report.Top10ConcentrationPercent:F1}%, Eff. N: {report.EffectivePositionCount:F1})");
        sb.AppendLine();

        // 2. Asset Class Allocation
        RenderAllocationSection(sb, "ASSET CLASS ALLOCATION", report.AssetClassAllocation, ccy);

        // 3. Sector Allocation
        RenderAllocationSection(sb, "SECTOR ALLOCATION", report.SectorAllocation, ccy);

        // 4. Currency Exposure
        sb.AppendLine("CURRENCY EXPOSURE (POSITIONS + CASH)");
        sb.AppendLine("--------------------------------------------------------------------------------");
        sb.AppendLine($"  {"CCY",-6} {"FX Rate",10} {"Positions",14} {"Cash",14} {"Total",14} {"% NAV",8}  Distribution");
        sb.AppendLine("  " + new string('-', 92));
        foreach (var bucket in report.CurrencyExposure)
        {
            string bar = BuildBar(bucket.WeightOfNavPercent);
            sb.AppendLine(
                $"  {bucket.Currency,-6} {bucket.FxRateToBase,10:F4} " +
                $"{FormatCompact(bucket.PositionsValueBase),14} {FormatCompact(bucket.CashValueBase),14} " +
                $"{FormatCompact(bucket.TotalExposureBase),14} {bucket.WeightOfNavPercent,7:F2}%  {bar}");
        }
        sb.AppendLine();

        // 5. Top Holdings
        int displayCount = Math.Min(Math.Max(1, topHoldingsCount), report.Positions.Count);
        sb.AppendLine($"TOP {displayCount} HOLDINGS (BY ABSOLUTE {ccy} VALUE)");
        sb.AppendLine("--------------------------------------------------------------------------------");
        sb.AppendLine($"  {"Symbol",-8} {"Class",-18} {"Sector",-20} {"CCY",-4} {"Value (" + ccy + ")",14} {"% NAV",8} {"Unrl P&L",13}");
        sb.AppendLine("  " + new string('-', 92));

        foreach (var pos in report.Positions.Take(displayCount))
        {
            sb.AppendLine(
                $"  {Truncate(pos.Symbol, 8),-8} " +
                $"{Truncate(pos.AssetClass, 18),-18} " +
                $"{Truncate(pos.Sector, 20),-20} " +
                $"{pos.Currency,-4} " +
                $"{FormatCompact(pos.MarketValueBase),14} " +
                $"{pos.WeightOfNavPercent,7:F2}% " +
                $"{FormatSignedCompact(pos.UnrealizedPnlBase),13}");
        }

        if (report.Positions.Count > displayCount)
        {
            sb.AppendLine($"  ... and {report.Positions.Count - displayCount} more positions (use --top N or --export-csv for full list).");
        }

        if (report.Warnings.Count > 0)
        {
            sb.AppendLine();
            sb.AppendLine("WARNINGS");
            sb.AppendLine("--------------------------------------------------------------------------------");
            foreach (string warning in report.Warnings)
            {
                sb.AppendLine($"  [!] {warning}");
            }
        }

        return sb.ToString();
    }

    private static void RenderAllocationSection(
        StringBuilder sb,
        string title,
        IReadOnlyList<AllocationBucket> buckets,
        string ccy)
    {
        sb.AppendLine(title);
        sb.AppendLine("--------------------------------------------------------------------------------");
        sb.AppendLine($"  {"Category",-26} {"Items",5} {"Value (" + ccy + ")",15} {"% NAV",8}  Distribution");
        sb.AppendLine("  " + new string('-', 86));

        foreach (var bucket in buckets)
        {
            string bar = BuildBar(bucket.WeightOfNavPercent);
            sb.AppendLine(
                $"  {Truncate(bucket.Name, 26),-26} {bucket.ItemCount,5} " +
                $"{FormatCompact(bucket.MarketValueBase),15} {bucket.WeightOfNavPercent,7:F2}%  {bar}");
        }

        sb.AppendLine();
    }

    private static string BuildBar(decimal percent)
    {
        decimal clamped = Math.Clamp(Math.Abs(percent), 0m, 100m);
        int filled = (int)Math.Round((clamped / 100m) * BarWidth, MidpointRounding.AwayFromZero);
        if (clamped > 0m && filled == 0)
        {
            filled = 1;
        }

        char fillChar = percent < 0m ? '-' : '#';
        return "[" + new string(fillChar, filled) + new string(' ', BarWidth - filled) + "]";
    }

    private static decimal SafePercent(decimal value, decimal total) =>
        total != 0m ? (value / total) * 100m : 0m;

    private static string FormatMoney(decimal amount, string ccy) =>
        $"{amount.ToString("N2", CultureInfo.InvariantCulture)} {ccy}";

    private static string FormatSignedMoney(decimal amount, string ccy) =>
        $"{(amount >= 0m ? "+" : "")}{amount.ToString("N2", CultureInfo.InvariantCulture)} {ccy}";

    private static string FormatCompact(decimal amount) =>
        amount.ToString("N2", CultureInfo.InvariantCulture);

    private static string FormatSignedCompact(decimal amount) =>
        $"{(amount >= 0m ? "+" : "")}{amount.ToString("N2", CultureInfo.InvariantCulture)}";

    private static string Truncate(string text, int maxLen) =>
        text.Length <= maxLen ? text : text[..(maxLen - 1)] + ".";
}
