using System.Globalization;
using System.Text;
using IbkrPortfolioAnalyzer.Models;

namespace IbkrPortfolioAnalyzer.Reporting;

public sealed class CsvReportExporter
{
    public void ExportPositions(PortfolioAnalysisReport report, string filePath)
    {
        var sb = new StringBuilder();
        sb.AppendLine(
            "Symbol,DisplayName,SecType,AssetClass,Sector,Industry,Currency,Quantity," +
            $"MarketPriceNative,MarketValueNative,FxRateTo{report.BaseCurrency}," +
            $"MarketValue{report.BaseCurrency},UnrealizedPnl{report.BaseCurrency},WeightOfNavPercent,WeightOfGrossPercent");

        foreach (var p in report.Positions)
        {
            sb.AppendLine(string.Join(",",
                Escape(p.Symbol),
                Escape(p.DisplayName),
                Escape(p.SecType),
                Escape(p.AssetClass),
                Escape(p.Sector),
                Escape(p.Industry),
                Escape(p.Currency),
                p.Quantity.ToString(CultureInfo.InvariantCulture),
                p.MarketPriceNative.ToString("F4", CultureInfo.InvariantCulture),
                p.MarketValueNative.ToString("F2", CultureInfo.InvariantCulture),
                p.FxRateToBase.ToString("F6", CultureInfo.InvariantCulture),
                p.MarketValueBase.ToString("F2", CultureInfo.InvariantCulture),
                p.UnrealizedPnlBase.ToString("F2", CultureInfo.InvariantCulture),
                p.WeightOfNavPercent.ToString("F4", CultureInfo.InvariantCulture),
                p.WeightOfGrossPercent.ToString("F4", CultureInfo.InvariantCulture)));
        }

        string? dir = Path.GetDirectoryName(Path.GetFullPath(filePath));
        if (!string.IsNullOrEmpty(dir))
        {
            Directory.CreateDirectory(dir);
        }

        File.WriteAllText(filePath, sb.ToString(), Encoding.UTF8);
    }

    private static string Escape(string value)
    {
        if (value.Contains(',') || value.Contains('"') || value.Contains('\n') || value.Contains('\r'))
        {
            return "\"" + value.Replace("\"", "\"\"") + "\"";
        }

        return value;
    }
}
