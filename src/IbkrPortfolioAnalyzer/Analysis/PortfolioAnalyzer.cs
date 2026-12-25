using IbkrPortfolioAnalyzer.Models;

namespace IbkrPortfolioAnalyzer.Analysis;

public sealed class PortfolioAnalyzer
{
    public PortfolioAnalysisReport Analyze(PortfolioSnapshot snapshot)
    {
        ArgumentNullException.ThrowIfNull(snapshot);

        var warnings = new List<string>(snapshot.Warnings);
        string baseCurrency = string.IsNullOrWhiteSpace(snapshot.BaseCurrency)
            ? "USD"
            : snapshot.BaseCurrency.ToUpperInvariant();

        decimal ResolveFxRate(string currency)
        {
            if (string.IsNullOrWhiteSpace(currency) ||
                string.Equals(currency, baseCurrency, StringComparison.OrdinalIgnoreCase))
            {
                return 1m;
            }

            if (snapshot.FxRatesToBase.TryGetValue(currency, out decimal rate) && rate > 0m)
            {
                return rate;
            }

            string warning = $"Missing FX rate for {currency} -> {baseCurrency}; defaulted to 1.0.";
            if (!warnings.Contains(warning, StringComparer.Ordinal))
            {
                warnings.Add(warning);
            }

            return 1m;
        }

        // Convert raw positions to base currency
        var prelimPositions = new List<(RawPosition Raw, decimal FxRate, decimal MarketValueBase, decimal UnrealizedPnlBase, string AssetClass, string Sector)>(snapshot.Positions.Count);

        foreach (var pos in snapshot.Positions)
        {
            if (pos.Quantity == 0m && pos.MarketValueNative == 0m)
            {
                continue;
            }

            decimal fxRate = ResolveFxRate(pos.Currency);
            decimal mvBase = pos.MarketValueNative * fxRate;
            decimal pnlBase = pos.UnrealizedPnlNative * fxRate;
            string assetClass = ClassifyAssetClass(pos);
            string sector = ClassifySector(pos, assetClass);

            prelimPositions.Add((pos, fxRate, mvBase, pnlBase, assetClass, sector));
        }

        // Cash balances converted to base currency
        var cashBaseByCurrency = new Dictionary<string, (decimal CashBase, decimal FxRate)>(StringComparer.OrdinalIgnoreCase);
        foreach (var (currency, nativeCash) in snapshot.CashByCurrency)
        {
            if (nativeCash == 0m)
            {
                continue;
            }

            decimal fxRate = ResolveFxRate(currency);
            cashBaseByCurrency[currency.ToUpperInvariant()] = (nativeCash * fxRate, fxRate);
        }

        decimal totalCashBase = cashBaseByCurrency.Count > 0
            ? cashBaseByCurrency.Values.Sum(v => v.CashBase)
            : snapshot.TotalCashValueBase;

        decimal longExposureBase = prelimPositions.Where(p => p.MarketValueBase > 0m).Sum(p => p.MarketValueBase);
        decimal shortExposureBase = prelimPositions.Where(p => p.MarketValueBase < 0m).Sum(p => p.MarketValueBase);
        decimal grossExposureBase = longExposureBase + Math.Abs(shortExposureBase);
        decimal netPositionsBase = longExposureBase + shortExposureBase;
        decimal totalUnrealizedPnlBase = prelimPositions.Sum(p => p.UnrealizedPnlBase);

        decimal nav = snapshot.NetLiquidation != 0m
            ? snapshot.NetLiquidation
            : netPositionsBase + totalCashBase;

        // Build final analyzed positions sorted by absolute base market value descending
        var analyzedPositions = prelimPositions
            .OrderByDescending(p => Math.Abs(p.MarketValueBase))
            .Select(p => new AnalyzedPosition
            {
                Symbol = p.Raw.Symbol,
                DisplayName = !string.IsNullOrWhiteSpace(p.Raw.LongName)
                    ? p.Raw.LongName
                    : (!string.IsNullOrWhiteSpace(p.Raw.LocalSymbol) ? p.Raw.LocalSymbol : p.Raw.Symbol),
                SecType = p.Raw.SecType,
                AssetClass = p.AssetClass,
                Sector = p.Sector,
                Industry = string.IsNullOrWhiteSpace(p.Raw.Industry) ? "-" : p.Raw.Industry,
                Currency = p.Raw.Currency.ToUpperInvariant(),
                Quantity = p.Raw.Quantity,
                MarketPriceNative = p.Raw.MarketPrice,
                MarketValueNative = p.Raw.MarketValueNative,
                FxRateToBase = p.FxRate,
                MarketValueBase = p.MarketValueBase,
                UnrealizedPnlBase = p.UnrealizedPnlBase,
                WeightOfNavPercent = nav != 0m ? (p.MarketValueBase / nav) * 100m : 0m,
                WeightOfGrossPercent = grossExposureBase != 0m ? (Math.Abs(p.MarketValueBase) / grossExposureBase) * 100m : 0m
            })
            .ToList();

        // Concentration metrics based on absolute invested position weights
        decimal top5 = analyzedPositions.Take(5).Sum(p => p.WeightOfGrossPercent);
        decimal top10 = analyzedPositions.Take(10).Sum(p => p.WeightOfGrossPercent);
        decimal hhi = grossExposureBase > 0m
            ? analyzedPositions.Sum(p =>
            {
                decimal w = Math.Abs(p.MarketValueBase) / grossExposureBase;
                return w * w;
            })
            : 0m;

        // Asset class allocation (includes Cash bucket)
        var assetClassBuckets = BuildAllocationBuckets(
            analyzedPositions,
            p => p.AssetClass,
            totalCashBase,
            cashBaseByCurrency.Count,
            nav,
            grossExposureBase,
            cashBucketName: "Cash");

        // Sector allocation (includes Cash bucket so NAV weights reconcile to 100%)
        var sectorBuckets = BuildAllocationBuckets(
            analyzedPositions,
            p => p.Sector,
            totalCashBase,
            cashBaseByCurrency.Count,
            nav,
            grossExposureBase,
            cashBucketName: "Cash");

        // Currency exposure (positions + cash per currency)
        var allCurrencies = analyzedPositions.Select(p => p.Currency)
            .Concat(cashBaseByCurrency.Keys)
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();

        if (allCurrencies.Count == 0 && totalCashBase != 0m)
        {
            allCurrencies.Add(baseCurrency);
        }

        var currencyBuckets = allCurrencies
            .Select(ccy =>
            {
                var ccyPositions = analyzedPositions.Where(p => string.Equals(p.Currency, ccy, StringComparison.OrdinalIgnoreCase)).ToList();
                decimal posValBase = ccyPositions.Sum(p => p.MarketValueBase);
                decimal cashValBase = cashBaseByCurrency.TryGetValue(ccy, out var cashInfo)
                    ? cashInfo.CashBase
                    : (cashBaseByCurrency.Count == 0 && string.Equals(ccy, baseCurrency, StringComparison.OrdinalIgnoreCase) ? totalCashBase : 0m);
                decimal fxRate = ResolveFxRate(ccy);
                decimal totalBase = posValBase + cashValBase;

                return new CurrencyExposureBucket
                {
                    Currency = ccy.ToUpperInvariant(),
                    FxRateToBase = fxRate,
                    PositionsValueBase = posValBase,
                    CashValueBase = cashValBase,
                    WeightOfNavPercent = nav != 0m ? (totalBase / nav) * 100m : 0m,
                    PositionCount = ccyPositions.Count
                };
            })
            .OrderByDescending(b => Math.Abs(b.TotalExposureBase))
            .ToList();

        return new PortfolioAnalysisReport
        {
            AccountId = snapshot.AccountId,
            BaseCurrency = baseCurrency,
            AsOfUtc = snapshot.AsOfUtc,
            NetLiquidation = nav,
            TotalCashBase = totalCashBase,
            LongExposureBase = longExposureBase,
            ShortExposureBase = shortExposureBase,
            TotalUnrealizedPnlBase = totalUnrealizedPnlBase,
            Top5ConcentrationPercent = top5,
            Top10ConcentrationPercent = top10,
            HerfindahlIndex = hhi,
            Positions = analyzedPositions,
            AssetClassAllocation = assetClassBuckets,
            SectorAllocation = sectorBuckets,
            CurrencyExposure = currencyBuckets,
            Warnings = warnings
        };
    }

    private static List<AllocationBucket> BuildAllocationBuckets(
        IReadOnlyList<AnalyzedPosition> positions,
        Func<AnalyzedPosition, string> keySelector,
        decimal totalCashBase,
        int cashCurrencyCount,
        decimal nav,
        decimal grossExposureBase,
        string cashBucketName)
    {
        var buckets = positions
            .GroupBy(keySelector, StringComparer.OrdinalIgnoreCase)
            .Select(g =>
            {
                decimal netVal = g.Sum(p => p.MarketValueBase);
                decimal longVal = g.Where(p => p.MarketValueBase > 0m).Sum(p => p.MarketValueBase);
                decimal shortVal = g.Where(p => p.MarketValueBase < 0m).Sum(p => p.MarketValueBase);
                decimal grossVal = longVal + Math.Abs(shortVal);

                return new AllocationBucket
                {
                    Name = g.Key,
                    MarketValueBase = netVal,
                    LongValueBase = longVal,
                    ShortValueBase = shortVal,
                    WeightOfNavPercent = nav != 0m ? (netVal / nav) * 100m : 0m,
                    WeightOfGrossPercent = grossExposureBase != 0m ? (grossVal / grossExposureBase) * 100m : 0m,
                    ItemCount = g.Count()
                };
            })
            .ToList();

        if (totalCashBase != 0m)
        {
            buckets.Add(new AllocationBucket
            {
                Name = cashBucketName,
                MarketValueBase = totalCashBase,
                LongValueBase = totalCashBase > 0m ? totalCashBase : 0m,
                ShortValueBase = totalCashBase < 0m ? totalCashBase : 0m,
                WeightOfNavPercent = nav != 0m ? (totalCashBase / nav) * 100m : 0m,
                WeightOfGrossPercent = 0m,
                ItemCount = Math.Max(1, cashCurrencyCount)
            });
        }

        return buckets
            .OrderByDescending(b => Math.Abs(b.MarketValueBase))
            .ToList();
    }

    public static string ClassifyAssetClass(RawPosition pos)
    {
        string secType = (pos.SecType ?? string.Empty).Trim().ToUpperInvariant();
        string stockType = (pos.StockType ?? string.Empty).Trim().ToUpperInvariant();
        string longName = (pos.LongName ?? string.Empty).Trim().ToUpperInvariant();

        return secType switch
        {
            "STK" when stockType.Contains("ETF") || stockType.Contains("ETN") || longName.Contains(" ETF") => "ETFs",
            "STK" when stockType.Contains("REIT") => "REITs",
            "STK" when stockType.Contains("CLOSED-END") => "Closed-End Funds",
            "STK" => "Equities (Stocks)",
            "OPT" or "FOP" => "Options",
            "BOND" or "BILL" => "Fixed Income / Bonds",
            "FUT" => "Futures",
            "FUND" => "Mutual Funds",
            "CRYPTO" => "Crypto",
            "CASH" => "FX / Cash",
            "CFD" => "CFDs",
            "WAR" or "IOPT" => "Warrants",
            _ => string.IsNullOrWhiteSpace(secType) ? "Other" : secType
        };
    }

    public static string ClassifySector(RawPosition pos, string assetClass)
    {
        if (!string.IsNullOrWhiteSpace(pos.Sector))
        {
            return pos.Sector.Trim();
        }

        return assetClass switch
        {
            "ETFs" => "ETFs / Index Funds",
            "Options" or "Futures" or "Warrants" => "Derivatives",
            "Fixed Income / Bonds" => "Fixed Income",
            "Mutual Funds" or "Closed-End Funds" => "Funds",
            "Crypto" => "Digital Assets",
            "FX / Cash" => "Cash / FX",
            _ => "Unclassified"
        };
    }
}
