# Project Wiki

Welcome to the project wiki for the Goal-Based Portfolio Diversification
Simulator, a Streamlit application that uses Monte Carlo simulations to explore
portfolio allocations and financial goals.

## Contents

- [Project overview](#project-overview)
- [Getting started](#getting-started)
- [Application guide](#application-guide)
- [Project files](#project-files)
- [Model and limitations](#model-and-limitations)
- [License](#license)

## Project overview

The application lets you build a portfolio, compare preset strategies, optimize
asset weights, and explore how changes to goals affect simulated outcomes. It
also includes a multi-goal planning section for income, spending, and capital
targets.

## Getting started

See the [README](../README.md) for Windows setup, dependency, and run
instructions. The [Italian README](../README_IT.md) is also available.

## Application guide

The application is organized into these sections:

1. Define goal inputs in the sidebar.
2. Build and adjust a portfolio.
3. Review simulation results.
4. Compare preset strategies.
5. Optimize the strategy.
6. Explore changes to goals and contributions.
7. Build a multi-goal plan.
8. Review model assumptions and download data.

Open the [application source](../app_portafoglio.py) to explore its implementation.

## Project files

- [`app_portafoglio.py`](../app_portafoglio.py) — Streamlit application and
  simulation logic.
- [`requirements.txt`](../requirements.txt) — Python dependencies.
- [`run.bat`](../run.bat) — Windows startup script.
- [`Windows venv setup.bat`](../Windows%20venv%20setup.bat) — Windows virtual
  environment setup.
- [`Run instructions.txt`](../Run%20instructions.txt) — additional run
  instructions.

## Model and limitations

Simulation results depend on configurable assumptions and random scenarios.
They are illustrative, not forecasts or financial advice. Review the
assumptions in the application's final section before interpreting results.

## License

The project is licensed under the
[GNU Affero General Public License v3 (AGPLv3)](https://www.gnu.org/licenses/agpl-3.0.html).
See the [license section in the README](../README.md#license).
