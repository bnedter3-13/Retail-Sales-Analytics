"""Retail Sales Analytics: analytical engine and presentation helpers for the Streamlit dashboard.

Layers
------
* Data: ``config`` (paths and the approved dataset identity), ``taxonomy``, ``schema`` (data contract)
  and ``data_loader`` (synthetic-only, fail-closed loading).
* Analytics: ``filters``, ``metrics``, ``aggregations``, ``temporal`` and ``insights``.
* Presentation: ``formatting``, ``charts`` (Plotly figures), ``url_state`` and ``ui`` (Streamlit).

Only ``retail_analytics.ui`` imports Streamlit.
"""

__version__ = "1.0.0"
