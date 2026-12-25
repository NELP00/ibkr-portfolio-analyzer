namespace IbkrPortfolioAnalyzer.Models;

public sealed record PortfolioSnapshot
{
    public required string AccountId { get; init; }
    public required string BaseCurrency { get; init; }
    public DateTimeOffset AsOfUtc { get; init; } = DateTimeOffset.UtcNow;
    public decimal NetLiquidation { get; init; }
    public decimal TotalCashValueBase { get; init; }
    public decimal GrossPositionValueBase { get; init; }
    public IReadOnlyList<RawPosition> Positions { get; init; } = [];
    public IReadOnlyDictionary<string, decimal> CashByCurrency { get; init; } = new Dictionary<string, decimal>(StringComparer.OrdinalIgnoreCase);
    public IReadOnlyDictionary<string, decimal> FxRatesToBase { get; init; } = new Dictionary<string, decimal>(StringComparer.OrdinalIgnoreCase);
    public IReadOnlyList<string> Warnings { get; init; } = [];
}

public sealed record RawPosition
{
    public int ConId { get; init; }
    public required string Symbol { get; init; }
    public string LocalSymbol { get; init; } = string.Empty;
    public required string SecType { get; init; }
    public required string Currency { get; init; }
    public string Exchange { get; init; } = string.Empty;
    public string PrimaryExchange { get; init; } = string.Empty;
    public decimal Quantity { get; init; }
    public decimal MarketPrice { get; init; }
    public decimal MarketValueNative { get; init; }
    public decimal AverageCost { get; init; }
    public decimal UnrealizedPnlNative { get; init; }
    public decimal RealizedPnlNative { get; init; }

    // Enriched from reqContractDetails
    public string LongName { get; init; } = string.Empty;
    public string StockType { get; init; } = string.Empty;
    public string Sector { get; init; } = string.Empty;
    public string Industry { get; init; } = string.Empty;
    public string Subcategory { get; init; } = string.Empty;
}
