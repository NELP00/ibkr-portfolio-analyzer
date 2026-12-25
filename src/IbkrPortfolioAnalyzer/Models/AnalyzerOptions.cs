namespace IbkrPortfolioAnalyzer.Models;

public sealed record AnalyzerOptions
{
    public string Host { get; init; } = "127.0.0.1";
    public int Port { get; init; } = 7497;
    public int ClientId { get; init; } = 1;
    public string? AccountCode { get; init; }
    public int TimeoutSeconds { get; init; } = 20;
    public bool SkipContractDetails { get; init; }
    public bool DemoMode { get; init; }
    public int TopHoldingsCount { get; init; } = 15;
    public string? ExportCsvPath { get; init; }
    public string? ExportJsonPath { get; init; }
    public string? ExportHtmlPath { get; init; }
}
