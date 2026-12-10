# MES data sources (checked 9 Dec 2026)

| Source | Historical 1m | Live | Cost | Main catch |
|---|---|---|---|---|
| **Massive Futures Basic** | 2 years | No, 8+ hours old | Free | 5 calls a minute |
| **Databento** | MES since 2019 | Yes | History: pay per download, $125 new-user credit. Live: $199/mo | Live is expensive for this project |
| **TopstepX API** | Yes, depth not stated | Yes | $29/mo, $14.50 with their code | Needs an active Topstep account. Trading from a server is banned; non-order uses such as logging are allowed |
| **IBKR** | 2 years past a contract's expiry | Yes | CME level 1 is $1.55/mo (non-pro) | Needs a brokerage account and its software running |
| **FirstRate Data** | MES since May 2019 | No | Price not shown; updates $99.95/yr | CSV only |
| **Tradovate API** | Yes | Yes | $25/mo plus a CME licence, ~$290+/mo | Excludes prop accounts |

**Choice:** Massive's free plan for history, with Databento as the paid upgrade for more years. For
live, TopstepX if you trade there, otherwise IBKR.

Licensed data can't be republished, so `data/` is in `.gitignore`.

Sources: [Massive plans](https://massive.com/futures) ·
[Massive candles](https://massive.com/docs/rest/futures/aggregates) ·
[Databento MES](https://databento.com/catalog/cme/GLBX.MDP3/futures/MES) ·
[Databento pricing summary](https://www.quantvps.com/blog/databento-review) ·
[Topstep API](https://help.topstep.com/en/articles/11187768) ·
[Topstep fees](https://help.topstep.com/en/articles/8284213-topstepx-commissions-and-fees) ·
[IBKR data fees](https://investors.interactivebrokers.com/en/pricing/market-data-pricing.php) ·
[IBKR expired futures](https://www.interactivebrokers.com/docs/general/contracts/futures/expired-futures) ·
[FirstRate MES](https://firstratedata.com/i/futures/MES) ·
[Tradovate API](https://crosstrade.io/blog/tradovate-api-add-on-fee-cme-license-webhook/)
