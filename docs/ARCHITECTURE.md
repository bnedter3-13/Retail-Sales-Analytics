# Architecture

## Overview

```
data/demo/*.csv + manifest
        │  data_loader: size and SHA-256 check, manifest check, parse verified bytes
        ▼
schema.validate  ──►  validated DataFrame (cached by checksum)
        │
        ▼
filters.apply_filters(frame, FilterSpec, FilterDomain)
        │  visible rows (selected dates)  +  comparison context (up to 12 earlier months)
        ▼
metrics / aggregations / temporal / insights      (pure pandas, no Streamlit)
        │
        ▼
charts (Plotly figures)  ──►  ui/views (Streamlit)  ◄──  ui/state (session state, URL sync)
```

`app.py` runs this flow once per interaction: load and verify the data, initialize the session from the link on the
first run, render navigation and filters, apply the filters once, compute the KPIs once, render the active view and
write the canonical link.

## Modules

| Module | Responsibility |
|---|---|
| `config.py` | Project root, approved dataset identity (ID and SHA-256), schema version, size limit, titles |
| `data_loader.py` | Locate the dataset inside the project, refuse symbolic links and files outside `data/demo/`, verify size, checksum and manifest, parse, validate and cache |
| `schema.py` | Column contract, value domains, relationships and financial consistency checks; derived date columns |
| `taxonomy.py` | Categories, subcategories, segments, regions, state codes, discount bands |
| `filters.py` | `FilterSpec`, available options, dependent-filter resolution, validation, reporting period, filtered data |
| `metrics.py` | KPIs, safe division, Pearson and Spearman correlation, reason codes for unavailable comparisons |
| `aggregations.py` | Group summaries with shares and ranks, state summary, product rankings, discount bands, correlation |
| `temporal.py` | Monthly series with MoM/YoY growth and moving average, annual, seasonal and quarterly summaries |
| `insights.py` | Short descriptive observations for the overview |
| `formatting.py` | Currency, percentage and date formatting (Unicode minus sign, N/A for undefined values) |
| `url_state.py` | Parsing, validation and serialization of link parameters |
| `charts.py` | Plotly figure builders (no external resources, no identifiers in chart data) |
| `ui/layout.py`, `ui/state.py`, `ui/views/` | Page layout helpers, session state and sidebar filters, the six views |

## Trust boundary and failure behavior

- The only data source is `data/demo/` inside the project folder. The loader reads no environment variables and the
  link parser has no data-source parameter; the application has no upload.
- The dataset must match the approved SHA-256 checksum and its manifest. The verified bytes are parsed, so a file
  cannot change between the check and parsing. The cache is keyed by the checksum.
- Missing, empty, oversized, altered or invalid data stops the application with a short message (file name only,
  no paths or stack traces). Unexpected errors are shown without details (`client.showErrorDetails = "none"`).
- `app.py` stops if the `retail_analytics` package was imported from a location other than the project folder.

## Frontend and network

- No raw HTML rendering (`unsafe_allow_html`, `st.html`, custom components), no math rendering, no maps.
- Text derived from links is escaped before display.
- Charts are built locally with Plotly; the dashboard makes no requests to external services and uses no external
  fonts, images or map tiles.

## Configuration

`.streamlit/config.toml` (read from the working directory) binds the server to `127.0.0.1:8501`, keeps CORS and XSRF
protection enabled, limits uploads to 1 MB (the app has no upload), disables usage statistics and hides error details.

## Testing

`tests/` contains:

| File | Focus |
|---|---|
| `reference.py` | Independent standard-library reference calculations (no pandas, no package code) |
| `test_generator.py` | Determinism, seeds, no network, standard-library only, safe file handling |
| `test_dataset.py` | Manifest, contract, financial consistency, coverage |
| `test_data_isolation.py` | Fail-closed loading, environment overrides ignored, symbolic links, size limit, cache |
| `test_analytics_reference.py` | KPIs, groups, states, products, bands, correlations, monthly and annual comparisons against the reference |
| `test_filters_and_url.py` | Filter semantics, dependent filters, link parsing and injection handling |
| `test_presentation.py` | Formatting, chart payloads, state ranking, insights |
| `test_app.py` | All views headless (`streamlit.testing`), notices, empty and blocked states, safe error messages, configuration |
| `test_import_isolation.py` | Independent copies started in separate interpreters, conflicting `PYTHONPATH`, foreign packages |
| `test_privacy.py` | No personal paths, e-mail addresses or secrets in project files |

Run all tests with `python -m pytest` from the project folder.
