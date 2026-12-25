using IbkrPortfolioAnalyzer.Models;

namespace IbkrPortfolioAnalyzer.Ibkr;

/// <summary>
/// Generates a realistic multi-currency, multi-asset, multi-sector sample IBKR portfolio
/// so you can test the analytics and reports offline without TWS running.
/// </summary>
public sealed class DemoPortfolioDataSource : IPortfolioDataSource
{
    public Task<PortfolioSnapshot> FetchPortfolioAsync(
        AnalyzerOptions options,
        CancellationToken cancellationToken = default)
    {
        var fxRates = new Dictionary<string, decimal>(StringComparer.OrdinalIgnoreCase)
        {
            ["USD"] = 1.0000m,
            ["EUR"] = 1.0850m,
            ["HKD"] = 0.1285m,
            ["JPY"] = 0.0066m,
            ["GBP"] = 1.2700m
        };

        var positions = new List<RawPosition>
        {
            new()
            {
                ConId = 265598, Symbol = "AAPL", SecType = "STK", Currency = "USD", Exchange = "SMART",
                Quantity = 180m, MarketPrice = 228.50m, MarketValueNative = 41130.00m, AverageCost = 182.40m,
                UnrealizedPnlNative = 8298.00m, LongName = "APPLE INC", StockType = "COMMON",
                Sector = "Technology", Industry = "Computers", Subcategory = "Computers"
            },
            new()
            {
                ConId = 272093, Symbol = "MSFT", SecType = "STK", Currency = "USD", Exchange = "SMART",
                Quantity = 85m, MarketPrice = 442.00m, MarketValueNative = 37570.00m, AverageCost = 365.00m,
                UnrealizedPnlNative = 6545.00m, LongName = "MICROSOFT CORP", StockType = "COMMON",
                Sector = "Technology", Industry = "Software", Subcategory = "Enterprise Software/Serv"
            },
            new()
            {
                ConId = 756733, Symbol = "SPY", SecType = "STK", Currency = "USD", Exchange = "ARCA",
                Quantity = 95m, MarketPrice = 592.00m, MarketValueNative = 56240.00m, AverageCost = 510.00m,
                UnrealizedPnlNative = 7790.00m, LongName = "SPDR S&P 500 ETF TRUST", StockType = "ETF",
                Sector = string.Empty, Industry = string.Empty, Subcategory = string.Empty
            },
            new()
            {
                ConId = 1520593, Symbol = "JPM", SecType = "STK", Currency = "USD", Exchange = "NYSE",
                Quantity = 120m, MarketPrice = 238.00m, MarketValueNative = 28560.00m, AverageCost = 195.00m,
                UnrealizedPnlNative = 5160.00m, LongName = "JPMORGAN CHASE & CO", StockType = "COMMON",
                Sector = "Financial", Industry = "Banks", Subcategory = "Diversified Banking Inst"
            },
            new()
            {
                ConId = 412889032, Symbol = "ASML", SecType = "STK", Currency = "EUR", Exchange = "AEB",
                Quantity = 32m, MarketPrice = 715.00m, MarketValueNative = 22880.00m, AverageCost = 640.00m,
                UnrealizedPnlNative = 2400.00m, LongName = "ASML HOLDING NV", StockType = "COMMON",
                Sector = "Technology", Industry = "Semiconductors", Subcategory = "Semiconductor Equipment"
            },
            new()
            {
                ConId = 15124833, Symbol = "700", LocalSymbol = "700", SecType = "STK", Currency = "HKD", Exchange = "SEHK",
                Quantity = 400m, MarketPrice = 412.00m, MarketValueNative = 164800.00m, AverageCost = 345.00m,
                UnrealizedPnlNative = 26800.00m, LongName = "TENCENT HOLDINGS LTD", StockType = "COMMON",
                Sector = "Communications", Industry = "Internet", Subcategory = "Internet Content-Entmnt"
            },
            new()
            {
                ConId = 13825, Symbol = "7203", LocalSymbol = "7203", SecType = "STK", Currency = "JPY", Exchange = "TSEJ",
                Quantity = 800m, MarketPrice = 2850.00m, MarketValueNative = 2280000.00m, AverageCost = 2450.00m,
                UnrealizedPnlNative = 320000.00m, LongName = "TOYOTA MOTOR CORP", StockType = "COMMON",
                Sector = "Consumer, Cyclical", Industry = "Auto Manufacturers", Subcategory = "Auto-Cars/Light Trucks"
            },
            new()
            {
                ConId = 459530964, Symbol = "TLT", SecType = "STK", Currency = "USD", Exchange = "NASDAQ",
                Quantity = 240m, MarketPrice = 91.50m, MarketValueNative = 21960.00m, AverageCost = 96.00m,
                UnrealizedPnlNative = -1080.00m, LongName = "ISHARES 20+ YEAR TREASURY BOND ETF", StockType = "ETF",
                Sector = string.Empty, Industry = string.Empty, Subcategory = string.Empty
            },
            new()
            {
                ConId = 58201944, Symbol = "UNH", SecType = "STK", Currency = "USD", Exchange = "NYSE",
                Quantity = 35m, MarketPrice = 548.00m, MarketValueNative = 19180.00m, AverageCost = 515.00m,
                UnrealizedPnlNative = 1155.00m, LongName = "UNITEDHEALTH GROUP INC", StockType = "COMMON",
                Sector = "Consumer, Non-cyclical", Industry = "Healthcare-Services", Subcategory = "Medical-HMO"
            },
            new()
            {
                ConId = 88990011, Symbol = "QQQ", LocalSymbol = "QQQ   270319P00480000", SecType = "OPT", Currency = "USD", Exchange = "SMART",
                Quantity = -2m, MarketPrice = 11.40m, MarketValueNative = -2280.00m, AverageCost = 14.20m,
                UnrealizedPnlNative = 560.00m, LongName = "INVESCO QQQ TRUST (Put Option)", StockType = string.Empty,
                Sector = string.Empty, Industry = string.Empty, Subcategory = string.Empty
            }
        };

        var cashByCurrency = new Dictionary<string, decimal>(StringComparer.OrdinalIgnoreCase)
        {
            ["USD"] = 24500.00m,
            ["EUR"] = 6200.00m,
            ["HKD"] = 35000.00m
        };

        decimal totalCashBase = cashByCurrency.Sum(kv => kv.Value * fxRates[kv.Key]);
        decimal netPositionsBase = positions.Sum(p => p.MarketValueNative * fxRates[p.Currency]);
        decimal grossPositionsBase = positions.Sum(p => Math.Abs(p.MarketValueNative * fxRates[p.Currency]));

        var snapshot = new PortfolioSnapshot
        {
            AccountId = "DU1234567 (Demo)",
            BaseCurrency = "USD",
            AsOfUtc = DateTimeOffset.UtcNow,
            NetLiquidation = netPositionsBase + totalCashBase,
            TotalCashValueBase = totalCashBase,
            GrossPositionValueBase = grossPositionsBase,
            Positions = positions,
            CashByCurrency = cashByCurrency,
            FxRatesToBase = fxRates,
            Warnings = []
        };

        return Task.FromResult(snapshot);
    }
}
