# Goal-Based Portfolio Diversification Simulator

Available also in [Italiano](README_IT.md).

A Streamlit application for goal-based portfolio simulation using Monte Carlo
methods. It allows users to build an allocation, compare strategies, optimize
weights, and plan objectives, income streams, and expenses.

## Windows startup

To automatically create the virtual environment and install dependencies:

```bat
run.bat
```

Alternatively:

```bat
"Windows venv setup.bat"
.venv\Scripts\activate
streamlit run app_portafoglio.py
```

The server can also run in headless mode:

```bat
.venv\Scripts\python.exe -m streamlit run app_portafoglio.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```

The `.venv` folder is created locally and should not be distributed.

## Dependencies

Python dependencies are listed in `requirements.txt`:

```text
streamlit
numpy
pandas
```

## Disclaimer

The results are simulations based on configurable assumptions and do not
constitute market forecasts or financial advice.

## License

This project is distributed under the
[GNU Affero General Public License v3 (AGPLv3)](https://www.gnu.org/licenses/agpl-3.0.html).

You may use, modify, and distribute the code, including for commercial purposes,
provided that the terms of AGPLv3 are followed. Modified versions made available
through a network service must also provide their corresponding source code.
