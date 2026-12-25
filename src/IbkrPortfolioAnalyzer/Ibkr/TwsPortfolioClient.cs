using System.Collections.Concurrent;
using System.Globalization;
using IBApi;
using IbkrPortfolioAnalyzer.Models;

namespace IbkrPortfolioAnalyzer.Ibkr;

/// <summary>
/// Connects to Interactive Brokers TWS or IB Gateway via the socket API,
/// downloads the account portfolio snapshot (positions, cash balances, FX rates),
/// and enriches each contract with sector/industry metadata via reqContractDetails.
/// </summary>
public sealed class TwsPortfolioClient : DefaultEWrapper, IPortfolioDataSource, IDisposable
{
    private readonly EReaderMonitorSignal _signal = new();
    private readonly EClientSocket _clientSocket;
    private readonly ConcurrentBag<string> _warnings = [];
    private readonly ConcurrentDictionary<int, RawPosition> _positionsByConId = new();
    private readonly ConcurrentDictionary<string, decimal> _cashByCurrency = new(StringComparer.OrdinalIgnoreCase);
    private readonly ConcurrentDictionary<string, decimal> _fxRatesToBase = new(StringComparer.OrdinalIgnoreCase);
    private readonly ConcurrentDictionary<int, TaskCompletionSource<ContractDetails?>> _contractDetailsRequests = new();

    private TaskCompletionSource<string[]> _managedAccountsTcs = CreateTcs<string[]>();
    private TaskCompletionSource<int> _nextValidIdTcs = CreateTcs<int>();
    private TaskCompletionSource<bool> _accountDownloadEndTcs = CreateTcs<bool>();

    private string _baseCurrency = "USD";
    private decimal _netLiquidation;
    private decimal _totalCashBase;
    private decimal _grossPositionValueBase;
    private int _nextReqId = 1000;
    private Thread? _readerThread;
    private CancellationTokenSource? _readerCts;
    private bool _disposed;

    public TwsPortfolioClient()
    {
        _clientSocket = new EClientSocket(this, _signal);
    }

    public async Task<PortfolioSnapshot> FetchPortfolioAsync(
        AnalyzerOptions options,
        CancellationToken cancellationToken = default)
    {
        ResetState();
        using var timeoutCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeoutCts.CancelAfter(TimeSpan.FromSeconds(Math.Max(5, options.TimeoutSeconds)));

        Connect(options.Host, options.Port, options.ClientId);

        try
        {
            await WaitWithCancellationAsync(_nextValidIdTcs.Task, timeoutCts.Token,
                $"Timed out waiting for TWS/IB Gateway handshake at {options.Host}:{options.Port}. " +
                "Verify TWS/IB Gateway is running and 'Enable ActiveX and Socket Clients' is enabled.");

            string[] accounts = await WaitWithCancellationAsync(_managedAccountsTcs.Task, timeoutCts.Token,
                "Timed out waiting for managed accounts list from TWS.");

            string targetAccount = ResolveAccount(accounts, options.AccountCode);

            // Request full account & portfolio snapshot (includes marketValue, unrealizedPNL, cash, FX rates)
            _clientSocket.reqAccountUpdates(true, targetAccount);
            try
            {
                await WaitWithCancellationAsync(_accountDownloadEndTcs.Task, timeoutCts.Token,
                    $"Timed out waiting for account portfolio download for account '{targetAccount}'.");
            }
            finally
            {
                _clientSocket.reqAccountUpdates(false, targetAccount);
            }

            List<RawPosition> positions = _positionsByConId.Values
                .Where(p => p.Quantity != 0m)
                .OrderByDescending(p => Math.Abs(p.MarketValueNative))
                .ToList();

            if (!options.SkipContractDetails && positions.Count > 0)
            {
                positions = await EnrichWithContractDetailsAsync(positions, cancellationToken);
            }

            // Ensure base currency always has an FX rate of 1.0
            _fxRatesToBase[_baseCurrency] = 1m;

            return new PortfolioSnapshot
            {
                AccountId = targetAccount,
                BaseCurrency = _baseCurrency,
                AsOfUtc = DateTimeOffset.UtcNow,
                NetLiquidation = _netLiquidation,
                TotalCashValueBase = _totalCashBase,
                GrossPositionValueBase = _grossPositionValueBase,
                Positions = positions,
                CashByCurrency = new Dictionary<string, decimal>(_cashByCurrency, StringComparer.OrdinalIgnoreCase),
                FxRatesToBase = new Dictionary<string, decimal>(_fxRatesToBase, StringComparer.OrdinalIgnoreCase),
                Warnings = _warnings.Distinct().ToList()
            };
        }
        finally
        {
            Disconnect();
        }
    }

    private void Connect(string host, int port, int clientId)
    {
        _clientSocket.eConnect(host, port, clientId);
        if (!_clientSocket.IsConnected())
        {
            throw new InvalidOperationException(
                $"Could not connect to IBKR TWS / IB Gateway at {host}:{port}. " +
                "Ensure TWS or IB Gateway is running, API socket connections are enabled, and the port matches " +
                "(7497=TWS Paper, 7496=TWS Live, 4002=Gateway Paper, 4001=Gateway Live).");
        }

        var reader = new EReader(_clientSocket, _signal);
        reader.Start();

        _readerCts = new CancellationTokenSource();
        var token = _readerCts.Token;
        _readerThread = new Thread(() =>
        {
            while (_clientSocket.IsConnected() && !token.IsCancellationRequested)
            {
                _signal.waitForSignal();
                if (!token.IsCancellationRequested)
                {
                    reader.processMsgs();
                }
            }
        })
        {
            IsBackground = true,
            Name = "IBKR-TWS-EReader"
        };
        _readerThread.Start();
    }

    private void Disconnect()
    {
        try
        {
            _readerCts?.Cancel();
            if (_clientSocket.IsConnected())
            {
                _clientSocket.eDisconnect();
            }
            _signal.issueSignal();
        }
        catch
        {
            // Ignore shutdown errors
        }
    }

    private async Task<List<RawPosition>> EnrichWithContractDetailsAsync(
        List<RawPosition> positions,
        CancellationToken cancellationToken)
    {
        var enriched = new List<RawPosition>(positions.Count);

        foreach (var position in positions)
        {
            cancellationToken.ThrowIfCancellationRequested();

            // Skip contract detail lookups for CASH / FX pairs
            if (string.Equals(position.SecType, "CASH", StringComparison.OrdinalIgnoreCase))
            {
                enriched.Add(position);
                continue;
            }

            ContractDetails? details = await RequestContractDetailsSafeAsync(position, cancellationToken);
            if (details is not null)
            {
                enriched.Add(position with
                {
                    LongName = details.LongName ?? string.Empty,
                    StockType = details.StockType ?? string.Empty,
                    Sector = details.Industry ?? string.Empty,
                    Industry = details.Category ?? string.Empty,
                    Subcategory = details.Subcategory ?? string.Empty
                });
            }
            else
            {
                enriched.Add(position);
            }

            // Respect IBKR pacing limits
            await Task.Delay(40, cancellationToken);
        }

        return enriched;
    }

    private async Task<ContractDetails?> RequestContractDetailsSafeAsync(
        RawPosition position,
        CancellationToken cancellationToken)
    {
        int reqId = Interlocked.Increment(ref _nextReqId);
        var tcs = CreateTcs<ContractDetails?>();
        _contractDetailsRequests[reqId] = tcs;

        try
        {
            var contract = new Contract
            {
                ConId = position.ConId,
                Exchange = !string.IsNullOrWhiteSpace(position.Exchange)
                    ? position.Exchange
                    : (!string.IsNullOrWhiteSpace(position.PrimaryExchange) ? position.PrimaryExchange : "SMART")
            };

            _clientSocket.reqContractDetails(reqId, contract);

            using var perRequestCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            perRequestCts.CancelAfter(TimeSpan.FromSeconds(4));

            try
            {
                return await tcs.Task.WaitAsync(perRequestCts.Token);
            }
            catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
            {
                _warnings.Add($"Timed out fetching contract details (sector/industry) for {position.Symbol} (ConId {position.ConId}).");
                return null;
            }
        }
        finally
        {
            _contractDetailsRequests.TryRemove(reqId, out _);
        }
    }

    private static string ResolveAccount(string[] accounts, string? requestedAccount)
    {
        if (!string.IsNullOrWhiteSpace(requestedAccount))
        {
            string? matched = accounts.FirstOrDefault(a =>
                string.Equals(a, requestedAccount.Trim(), StringComparison.OrdinalIgnoreCase));

            if (matched is not null)
            {
                return matched;
            }

            throw new InvalidOperationException(
                $"Requested account '{requestedAccount}' was not found in managed accounts: {string.Join(", ", accounts)}.");
        }

        if (accounts.Length == 0)
        {
            throw new InvalidOperationException("TWS returned an empty managed accounts list.");
        }

        return accounts[0];
    }

    private void ResetState()
    {
        _warnings.Clear();
        _positionsByConId.Clear();
        _cashByCurrency.Clear();
        _fxRatesToBase.Clear();
        _contractDetailsRequests.Clear();
        _managedAccountsTcs = CreateTcs<string[]>();
        _nextValidIdTcs = CreateTcs<int>();
        _accountDownloadEndTcs = CreateTcs<bool>();
        _baseCurrency = "USD";
        _netLiquidation = 0m;
        _totalCashBase = 0m;
        _grossPositionValueBase = 0m;
    }

    #region EWrapper Callbacks

    public override void nextValidId(int orderId)
    {
        _nextValidIdTcs.TrySetResult(orderId);
    }

    public override void managedAccounts(string accountsList)
    {
        string[] accounts = (accountsList ?? string.Empty)
            .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        _managedAccountsTcs.TrySetResult(accounts);
    }

    public override void updateAccountValue(string key, string value, string currency, string accountName)
    {
        if (string.IsNullOrWhiteSpace(key) || string.IsNullOrWhiteSpace(value))
        {
            return;
        }

        if (!decimal.TryParse(value, NumberStyles.Any, CultureInfo.InvariantCulture, out decimal parsedValue))
        {
            return;
        }

        bool isBase = string.Equals(currency, "BASE", StringComparison.OrdinalIgnoreCase);

        switch (key)
        {
            case "NetLiquidation":
                if (!isBase && !string.IsNullOrWhiteSpace(currency))
                {
                    _baseCurrency = currency.ToUpperInvariant();
                    _netLiquidation = parsedValue;
                }
                else if (_netLiquidation == 0m)
                {
                    _netLiquidation = parsedValue;
                }
                break;

            case "TotalCashBalance":
                if (isBase)
                {
                    _totalCashBase = parsedValue;
                }
                break;

            case "TotalCashValue":
                if (!isBase && _totalCashBase == 0m)
                {
                    _totalCashBase = parsedValue;
                }
                break;

            case "GrossPositionValue":
                if (!isBase)
                {
                    _grossPositionValueBase = parsedValue;
                }
                break;

            case "CashBalance":
                if (!isBase && !string.IsNullOrWhiteSpace(currency))
                {
                    _cashByCurrency[currency.ToUpperInvariant()] = parsedValue;
                }
                break;

            case "ExchangeRate":
                if (!isBase && !string.IsNullOrWhiteSpace(currency) && parsedValue > 0m)
                {
                    _fxRatesToBase[currency.ToUpperInvariant()] = parsedValue;
                }
                break;
        }
    }

    public override void updatePortfolio(
        Contract contract,
        double position,
        double marketPrice,
        double marketValue,
        double averageCost,
        double unrealizedPNL,
        double realizedPNL,
        string accountName)
    {
        if (contract is null)
        {
            return;
        }

        var raw = new RawPosition
        {
            ConId = contract.ConId,
            Symbol = contract.Symbol ?? string.Empty,
            LocalSymbol = contract.LocalSymbol ?? string.Empty,
            SecType = contract.SecType ?? "UNKNOWN",
            Currency = string.IsNullOrWhiteSpace(contract.Currency) ? _baseCurrency : contract.Currency.ToUpperInvariant(),
            Exchange = contract.Exchange ?? string.Empty,
            PrimaryExchange = contract.PrimaryExch ?? string.Empty,
            Quantity = SafeDecimal(position),
            MarketPrice = SafeDecimal(marketPrice),
            MarketValueNative = SafeDecimal(marketValue),
            AverageCost = SafeDecimal(averageCost),
            UnrealizedPnlNative = SafeDecimal(unrealizedPNL),
            RealizedPnlNative = SafeDecimal(realizedPNL)
        };

        _positionsByConId[contract.ConId] = raw;
    }

    public override void accountDownloadEnd(string account)
    {
        _accountDownloadEndTcs.TrySetResult(true);
    }

    public override void contractDetails(int reqId, ContractDetails contractDetails)
    {
        if (_contractDetailsRequests.TryGetValue(reqId, out var tcs))
        {
            tcs.TrySetResult(contractDetails);
        }
    }

    public override void contractDetailsEnd(int reqId)
    {
        if (_contractDetailsRequests.TryGetValue(reqId, out var tcs))
        {
            tcs.TrySetResult(null);
        }
    }

    public override void error(int id, int errorCode, string errorMsg)
    {
        // Informational TWS connectivity messages (2100-2199) are not errors
        if (errorCode is >= 2100 and <= 2199)
        {
            return;
        }

        if (_contractDetailsRequests.TryGetValue(id, out var tcs))
        {
            _warnings.Add($"Contract details lookup (req {id}) returned error {errorCode}: {errorMsg}");
            tcs.TrySetResult(null);
            return;
        }

        _warnings.Add($"TWS API message [{errorCode}] (id={id}): {errorMsg}");
    }

    public override void error(Exception e)
    {
        _warnings.Add($"TWS API exception: {e.Message}");
    }

    public override void error(string str)
    {
        _warnings.Add($"TWS API error: {str}");
    }

    #endregion

    private static decimal SafeDecimal(double value)
    {
        if (double.IsNaN(value) || double.IsInfinity(value) || Math.Abs(value) > 1e24)
        {
            return 0m;
        }

        return (decimal)value;
    }

    private static TaskCompletionSource<T> CreateTcs<T>() =>
        new(TaskCreationOptions.RunContinuationsAsynchronously);

    private static async Task<T> WaitWithCancellationAsync<T>(
        Task<T> task,
        CancellationToken cancellationToken,
        string timeoutMessage)
    {
        try
        {
            return await task.WaitAsync(cancellationToken);
        }
        catch (OperationCanceledException)
        {
            throw new TimeoutException(timeoutMessage);
        }
    }

    public void Dispose()
    {
        if (_disposed)
        {
            return;
        }

        _disposed = true;
        Disconnect();
        _readerCts?.Dispose();
    }
}
