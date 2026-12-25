using System.Text.Json;
using IbkrPortfolioAnalyzer.Analysis;
using IbkrPortfolioAnalyzer.Ibkr;
using IbkrPortfolioAnalyzer.Models;
using IbkrPortfolioAnalyzer.Reporting;

namespace IbkrPortfolioAnalyzer;

public static class Program
{
    public static async Task<int> Main(string[] args)
    {
        if (args.Any(a => a is "-h" or "--help"))
        {
            PrintUsage();
            return 0;
        }

        AnalyzerOptions options;
        try
        {
            options = ParseArgs(args);
        }
        catch (ArgumentException ex)
        {
            Console.Error.WriteLine($"Argument error: {ex.Message}");
            Console.Error.WriteLine();
            PrintUsage();
            return 1;
        }

        using var cts = new CancellationTokenSource();
        Console.CancelKeyPress += (_, e) =>
        {
            e.Cancel = true;
            cts.Cancel();
        };

        try
        {
            PortfolioSnapshot snapshot;
            if (options.DemoMode)
            {
                Console.WriteLine("Running in --demo mode with sample multi-currency portfolio...");
                IPortfolioDataSource demoSource = new DemoPortfolioDataSource();
                snapshot = await demoSource.FetchPortfolioAsync(options, cts.Token);
            }
            else
            {
                Console.WriteLine($"Connecting to IBKR TWS / IB Gateway at {options.Host}:{options.Port} (clientId={options.ClientId})...");
                using var twsClient = new TwsPortfolioClient();
                snapshot = await twsClient.FetchPortfolioAsync(options, cts.Token);
            }

            var analyzer = new PortfolioAnalyzer();
            PortfolioAnalysisReport report = analyzer.Analyze(snapshot);

            var consoleRenderer = new ConsoleReportRenderer();
            Console.WriteLine();
            Console.Write(consoleRenderer.Render(report, options.TopHoldingsCount));

            if (!string.IsNullOrWhiteSpace(options.ExportCsvPath))
            {
                new CsvReportExporter().ExportPositions(report, options.ExportCsvPath);
                Console.WriteLine($"Exported CSV report to: {Path.GetFullPath(options.ExportCsvPath)}");
            }

            if (!string.IsNullOrWhiteSpace(options.ExportJsonPath))
            {
                string json = JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true });
                string? dir = Path.GetDirectoryName(Path.GetFullPath(options.ExportJsonPath));
                if (!string.IsNullOrEmpty(dir))
                {
                    Directory.CreateDirectory(dir);
                }
                await File.WriteAllTextAsync(options.ExportJsonPath, json, cts.Token);
                Console.WriteLine($"Exported JSON report to: {Path.GetFullPath(options.ExportJsonPath)}");
            }

            if (!string.IsNullOrWhiteSpace(options.ExportHtmlPath))
            {
                new HtmlReportExporter().Export(report, options.ExportHtmlPath);
                Console.WriteLine($"Exported HTML dashboard to: {Path.GetFullPath(options.ExportHtmlPath)}");
            }

            return 0;
        }
        catch (OperationCanceledException)
        {
            Console.Error.WriteLine("Operation canceled.");
            return 2;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"Error: {ex.Message}");
            return 1;
        }
    }

    private static AnalyzerOptions ParseArgs(string[] args)
    {
        var options = new AnalyzerOptions();

        for (int i = 0; i < args.Length; i++)
        {
            string arg = args[i];
            switch (arg)
            {
                case "--host":
                    options = options with { Host = RequireValue(args, ref i, arg) };
                    break;
                case "--port":
                    options = options with { Port = ParseInt(RequireValue(args, ref i, arg), arg) };
                    break;
                case "--client-id":
                    options = options with { ClientId = ParseInt(RequireValue(args, ref i, arg), arg) };
                    break;
                case "--account":
                    options = options with { AccountCode = RequireValue(args, ref i, arg) };
                    break;
                case "--timeout":
                    options = options with { TimeoutSeconds = ParseInt(RequireValue(args, ref i, arg), arg) };
                    break;
                case "--top":
                    options = options with { TopHoldingsCount = ParseInt(RequireValue(args, ref i, arg), arg) };
                    break;
                case "--skip-details":
                    options = options with { SkipContractDetails = true };
                    break;
                case "--demo":
                    options = options with { DemoMode = true };
                    break;
                case "--export-csv":
                    options = options with { ExportCsvPath = RequireValue(args, ref i, arg) };
                    break;
                case "--export-json":
                    options = options with { ExportJsonPath = RequireValue(args, ref i, arg) };
                    break;
                case "--export-html":
                    options = options with { ExportHtmlPath = RequireValue(args, ref i, arg) };
                    break;
                default:
                    throw new ArgumentException($"Unknown option '{arg}'.");
            }
        }

        return options;
    }

    private static string RequireValue(string[] args, ref int index, string option)
    {
        if (index + 1 >= args.Length)
        {
            throw new ArgumentException($"Option '{option}' requires a value.");
        }

        return args[++index];
    }

    private static int ParseInt(string value, string option)
    {
        if (!int.TryParse(value, out int parsed))
        {
            throw new ArgumentException($"Option '{option}' expects an integer, got '{value}'.");
        }

        return parsed;
    }

    private static void PrintUsage()
    {
        Console.WriteLine("""
            IBKR Portfolio Analyzer (TWS / IB Gateway Socket API)

            Usage:
              dotnet run --project src/IbkrPortfolioAnalyzer -- [options]

            Connection Options:
              --host <ip>           TWS / IB Gateway host (default: 127.0.0.1)
              --port <port>         API port (default: 7497)
                                      7497 = TWS Paper, 7496 = TWS Live
                                      4002 = IB Gateway Paper, 4001 = IB Gateway Live
              --client-id <id>      Unique API client ID (default: 1)
              --account <code>      Specific IBKR account code (optional; defaults to first account)
              --timeout <sec>       Connection/download timeout in seconds (default: 20)
              --skip-details        Skip reqContractDetails sector/industry enrichment (faster)

            Output Options:
              --top <n>             Number of top holdings to display in console (default: 15)
              --export-csv <path>   Export full analyzed positions to CSV
              --export-json <path>  Export full analysis report to JSON
              --export-html <path>  Export self-contained HTML dashboard report
              --demo                Run offline with a realistic multi-currency sample portfolio
              -h, --help            Show this help message
            """);
    }
}
