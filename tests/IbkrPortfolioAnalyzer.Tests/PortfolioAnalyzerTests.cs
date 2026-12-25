using IbkrPortfolioAnalyzer.Analysis;
using IbkrPortfolioAnalyzer.Ibkr;
using IbkrPortfolioAnalyzer.Models;

namespace IbkrPortfolioAnalyzer.Tests;

public sealed class PortfolioAnalyzerTests
{
    private readonly PortfolioAnalyzer _analyzer = new();

    [Fact]
    public void Analyze_MultiCurrencyPortfolio_ConvertsToBaseAndReconcilesNav()
    {
        var snapshot = new PortfolioSnapshot
        {
            AccountId = "U1234567",
            BaseCurrency = "USD",
            NetLiquidation = 0m, // let analyzer derive NAV = positions + cash
            FxRatesToBase = new Dictionary<string, decimal>
            {
                ["USD"] = 1.0m,
                ["EUR"] = 1.1m
            },
            CashByCurrency = new Dictionary<string, decimal>
            {
                ["USD"] = 10_000m,
                ["EUR"] = 5_000m // 5,500 USD
            },
            Positions =
            [
                new RawPosition
                {
                    ConId = 1, Symbol = "AAPL", SecType = "STK", Currency = "USD",
                    Quantity = 100m, MarketPrice = 200m, MarketValueNative = 20_000m,
                    UnrealizedPnlNative = 2_000m, StockType = "COMMON", Sector = "Technology"
                },
                new RawPosition
                {
                    ConId = 2, Symbol = "ASML", SecType = "STK", Currency = "EUR",
                    Quantity = 10m, MarketPrice = 1_000m, MarketValueNative = 10_000m, // 11,000 USD
                    UnrealizedPnlNative = 1_000m, StockType = "COMMON", Sector = "Technology"
                },
                new RawPosition
                {
                    ConId = 3, Symbol = "SPY", SecType = "STK", Currency = "USD",
                    Quantity = 50m, MarketPrice = 500m, MarketValueNative = 25_000m,
                    UnrealizedPnlNative = 3_000m, StockType = "ETF", LongName = "SPDR S&P 500 ETF TRUST"
                }
            ]
        };

        PortfolioAnalysisReport report = _analyzer.Analyze(snapshot);

        // Positions: 20,000 + 11,000 + 25,000 = 56,000 USD
        // Cash: 10,000 + 5,500 = 15,500 USD
        // NAV: 71,500 USD
        Assert.Equal(71_500m, report.NetLiquidation);
        Assert.Equal(15_500m, report.TotalCashBase);
        Assert.Equal(56_000m, report.LongExposureBase);
        Assert.Equal(0m, report.ShortExposureBase);
        Assert.Equal(6_100m, report.TotalUnrealizedPnlBase); // 2000 + 1100 + 3000

        // Asset class breakdown sums to 100% of NAV
        Assert.Equal(100m, Math.Round(report.AssetClassAllocation.Sum(b => b.WeightOfNavPercent), 4));
        Assert.Equal(31_000m, report.AssetClassAllocation.Single(b => b.Name == "Equities (Stocks)").MarketValueBase);
        Assert.Equal(25_000m, report.AssetClassAllocation.Single(b => b.Name == "ETFs").MarketValueBase);
        Assert.Equal(15_500m, report.AssetClassAllocation.Single(b => b.Name == "Cash").MarketValueBase);

        // Sector breakdown
        Assert.Equal(31_000m, report.SectorAllocation.Single(b => b.Name == "Technology").MarketValueBase);
        Assert.Equal(25_000m, report.SectorAllocation.Single(b => b.Name == "ETFs / Index Funds").MarketValueBase);

        // Currency exposure includes both positions and cash
        var eur = report.CurrencyExposure.Single(c => c.Currency == "EUR");
        Assert.Equal(11_000m, eur.PositionsValueBase);
        Assert.Equal(5_500m, eur.CashValueBase);
        Assert.Equal(16_500m, eur.TotalExposureBase);

        var usd = report.CurrencyExposure.Single(c => c.Currency == "USD");
        Assert.Equal(45_000m, usd.PositionsValueBase);
        Assert.Equal(10_000m, usd.CashValueBase);
        Assert.Equal(55_000m, usd.TotalExposureBase);
    }

    [Fact]
    public void Analyze_LongAndShortPositions_ComputesGrossNetAndLeverageCorrectly()
    {
        var snapshot = new PortfolioSnapshot
        {
            AccountId = "U9999999",
            BaseCurrency = "USD",
            NetLiquidation = 100_000m,
            TotalCashValueBase = 20_000m,
            Positions =
            [
                new RawPosition
                {
                    ConId = 1, Symbol = "MSFT", SecType = "STK", Currency = "USD",
                    Quantity = 200m, MarketPrice = 500m, MarketValueNative = 100_000m,
                    StockType = "COMMON", Sector = "Technology"
                },
                new RawPosition
                {
                    ConId = 2, Symbol = "QQQ", SecType = "OPT", Currency = "USD",
                    Quantity = -10m, MarketPrice = 20m, MarketValueNative = -20_000m
                }
            ]
        };

        PortfolioAnalysisReport report = _analyzer.Analyze(snapshot);

        Assert.Equal(100_000m, report.LongExposureBase);
        Assert.Equal(-20_000m, report.ShortExposureBase);
        Assert.Equal(120_000m, report.GrossExposureBase);
        Assert.Equal(80_000m, report.NetExposureBase);
        Assert.Equal(1.2m, report.GrossLeverage);
        Assert.Equal(80m, report.NetExposurePercent);
    }

    [Fact]
    public void Analyze_MissingFxRate_RecordsWarningAndDoesNotThrow()
    {
        var snapshot = new PortfolioSnapshot
        {
            AccountId = "U1111111",
            BaseCurrency = "USD",
            NetLiquidation = 10_000m,
            Positions =
            [
                new RawPosition
                {
                    ConId = 1, Symbol = "NESN", SecType = "STK", Currency = "CHF",
                    Quantity = 10m, MarketPrice = 100m, MarketValueNative = 1_000m,
                    StockType = "COMMON", Sector = "Consumer, Non-cyclical"
                }
            ]
        };

        PortfolioAnalysisReport report = _analyzer.Analyze(snapshot);

        Assert.Contains(report.Warnings, w => w.Contains("CHF", StringComparison.OrdinalIgnoreCase));
        Assert.Single(report.Positions);
    }

    [Fact]
    public async Task DemoDataSource_ProducesCompleteReportWithPositiveEffectivePositions()
    {
        var demo = new DemoPortfolioDataSource();
        PortfolioSnapshot snapshot = await demo.FetchPortfolioAsync(new AnalyzerOptions { DemoMode = true });

        PortfolioAnalysisReport report = _analyzer.Analyze(snapshot);

        Assert.True(report.NetLiquidation > 0m);
        Assert.True(report.Positions.Count >= 8);
        Assert.True(report.EffectivePositionCount > 5m);
        Assert.True(report.CurrencyExposure.Count >= 4);
        Assert.Empty(report.Warnings);
    }
}
