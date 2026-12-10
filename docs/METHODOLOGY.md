# Analytical Methodology

All calculations are implemented in the `retail_analytics` package (no Streamlit code) and are tested against
independent reference calculations written with the Python standard library (`tests/reference.py`).

## KPIs

| KPI | Definition |
|---|---|
| Total Sales | Sum of `sales` (net of discount) of the selected order lines |
| Total Profit | Sum of `profit`; losses are negative and are never excluded |
| Orders | Number of distinct `order_id` values among the selected lines |
| Total Quantity | Sum of `quantity` |
| Profit Margin | Total profit ÷ total sales × 100 (a ratio of sums, never an average of line margins) |
| Average Order Value | Total sales of the selected lines ÷ distinct orders among them |

When a filter selects only some lines of an order (for example one category), Average Order Value is based on the
selected lines only. Orders are not additive across groups, because one order can contain several categories.
Undefined values (a margin without sales, an average without orders) are shown as **N/A**, never as 0.

## Filters

- Dimensions: date range (inclusive), region, state, category, subcategory and customer segment.
- An empty filter means *All*. Several values in one filter combine with OR; different filters combine with AND.
- State options follow the selected regions and subcategory options follow the selected categories. When a parent
  selection changes, incompatible child selections are removed and a notice explains the change.
- A valid combination without matching lines produces an empty result (totals 0, ratios N/A). The application never
  falls back to showing all data.
- Every filtered view uses the same filtered data, computed once per interaction.

## Links

The browser address records the view and filters, for example
`?view=discounts&start=2023-01-01&end=2023-12-31&region=West`. Parameters: `view`, `start`, `end`, `region`,
`state`, `category`, `subcategory`, `segment`. Links cannot select a data source: other parameters are ignored and
only their number is reported. Invalid values (an unknown region, an impossible date, an end before the start) are
reported and no results are shown until the user accepts the valid part of the link or resets the filters.

## Time comparisons

- **Levels** (sales, profit and the other KPIs per month or year) use only the selected dates.
- **Comparison context:** month-over-month (MoM), year-over-year (YoY), the 3-month moving average and annual growth
  may use up to 12 months before the selected start, with the same non-date filters. These months are used only as
  baselines and are never added to the totals.
- **Month status:** a month is *complete* when it lies entirely inside the selected dates, *partial* when only part of
  it is selected. Partial months show their actual values but receive no growth rate or moving average. Values are
  never annualized or extrapolated.
- **Growth rates** require a complete current period and a complete baseline period inside the data coverage
  (January 2021 to December 2024). Otherwise they are N/A (for example, the first month has no MoM value and 2021 has
  no YoY values).
- **Baselines:** sales growth is N/A when the baseline is 0. Profit growth is N/A when the baseline profit is zero or
  negative, because a percentage change from a loss is misleading; the absolute profit change is still reported.
- **3-month moving average:** the mean of the current and the two previous months' sales, available only when all
  three months are complete and inside the coverage.
- **Seasonality:** the heatmap shows sales by month and year for complete months only.
- **Annual growth:** for calendar years entirely inside the selection, compared with the previous calendar year when
  that year lies inside the coverage and the comparison window.

## Group summaries and rankings

- Category, subcategory, region, segment and state summaries report sales, profit, margin, orders, lines, quantity,
  average order value and shares of the total.
- The state ranking lists every state with matching records, ordered by profit, sales or margin; loss-making states
  are marked. It replaces a geographic map, so no map geometry has to be downloaded.
- Product rankings are keyed by product ID; ties are broken by product ID, and no minimum-volume threshold is
  applied, so products with few lines can rank highly.

## Discounts and correlation

- **Discount bands:** No discount = 0; Low = above 0 up to 10 %; Medium = above 10 % up to 25 %; High = above 25 %.
  Each band reports lines, sales, profit, margin, loss-making lines and the share of loss-making lines.
- **Correlation:** Pearson (linear) and Spearman (rank, with average ranks for ties) coefficients between line
  discount and line profit for the current selection. They are N/A with fewer than two lines or without variation.
  In this synthetic data the negative association between discount and profit is a designed property of the
  generator; in any case, correlation describes association, not causation.

## Key observations

The overview lists short, factual statements derived from the current selection (totals, the highest month,
the strongest and weakest category). They are descriptive and make no causal claims or forecasts.
