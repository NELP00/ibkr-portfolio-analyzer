namespace IbkrPortfolioAnalyzer.Models;

public sealed record PortfolioAnalysisReport
{
    public required string AccountId { get; init; }
    public required string BaseCurrency { get; init; }
    public DateTimeOffset AsOfUtc { get; init; }

    // High-level summary (in BaseCurrency)
    public decimal NetLiquidation { get; init; }
    public decimal TotalCashBase { get; init; }
    public decimal LongExposureBase { get; init; }
    public decimal ShortExposureBase { get; init; }
    public decimal GrossExposureBase => LongExposureBase + Math.Abs(ShortExposureBase);
    public decimal NetExposureBase => LongExposureBase + ShortExposureBase;
    public decimal TotalUnrealizedPnlBase { get; init; }
    public decimal GrossLeverage => NetLiquidation > 0m ? GrossExposureBase / NetLiquidation : 0m;
    public decimal NetExposurePercent => NetLiquidation > 0m ? (NetExposureBase / NetLiquidation) * 100m : 0m;

    // Concentration metrics (based on absolute invested position weights)
    public decimal Top5ConcentrationPercent { get; init; }
    public decimal Top10ConcentrationPercent { get; init; }
    public decimal HerfindahlIndex { get; init; }
    public decimal EffectivePositionCount => HerfindahlIndex > 0m ? 1m / HerfindahlIndex : 0m;

    public IReadOnlyList<AnalyzedPosition> Positions { get; init; } = [];
    public IReadOnlyList<AllocationBucket> AssetClassAllocation { get; init; } = [];
    public IReadOnlyList<AllocationBucket> SectorAllocation { get; init; } = [];
    public IReadOnlyList<CurrencyExposureBucket> CurrencyExposure { get; init; } = [];
    public IReadOnlyList<string> Warnings { get; init; } = [];
}

public sealed record AnalyzedPosition
{
    public required string Symbol { get; init; }
    public required string DisplayName { get; init; }
    public required string SecType { get; init; }
    public required string AssetClass { get; init; }
    public required string Sector { get; init; }
    public required string Industry { get; init; }
    public required string Currency { get; init; }
    public decimal Quantity { get; init; }
    public decimal MarketPriceNative { get; init; }
    public decimal MarketValueNative { get; init; }
    public decimal FxRateToBase { get; init; }
    public decimal MarketValueBase { get; init; }
    public decimal UnrealizedPnlBase { get; init; }
    public decimal WeightOfNavPercent { get; init; }
    public decimal WeightOfGrossPercent { get; init; }
}

public sealed record AllocationBucket
{
    public required string Name { get; init; }
    public decimal MarketValueBase { get; init; }
    public decimal LongValueBase { get; init; }
    public decimal ShortValueBase { get; init; }
    public decimal WeightOfNavPercent { get; init; }
    public decimal WeightOfGrossPercent { get; init; }
    public int ItemCount { get; init; }
}

public sealed record CurrencyExposureBucket
{
    public required string Currency { get; init; }
    public decimal FxRateToBase { get; init; }
    public decimal PositionsValueBase { get; init; }
    public decimal CashValueBase { get; init; }
    public decimal TotalExposureBase => PositionsValueBase + CashValueBase;
    public decimal WeightOfNavPercent { get; init; }
    public int PositionCount { get; init; }
}
