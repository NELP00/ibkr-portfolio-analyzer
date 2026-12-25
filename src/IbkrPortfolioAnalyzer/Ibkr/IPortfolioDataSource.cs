using IbkrPortfolioAnalyzer.Models;

namespace IbkrPortfolioAnalyzer.Ibkr;

public interface IPortfolioDataSource
{
    Task<PortfolioSnapshot> FetchPortfolioAsync(AnalyzerOptions options, CancellationToken cancellationToken = default);
}
