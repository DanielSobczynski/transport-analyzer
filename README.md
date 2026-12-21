# Transport Analyzer
**Public Transport Accessibility & Mobility Analytics · Kraków, Poland**

How much of the city can a resident reach in 30 minutes, and how does the answer change with the departure time?

Sprint 0.1 provides a Python package, a GTFS time converter and automated tests.
Routing, real feed ingestion and the Web GIS are planned. No datasets are bundled.

## Windows quick start

Open this directory in VS Code. In PowerShell, check that the current folder contains pyproject.toml.
Use Python 3.12 or substitute your installed Python version (3.11 or later).

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\transport-analyzer.exe 23:55:00 24:05:00
```

Select .venv/Scripts/python.exe using **Python: Select Interpreter** in VS Code.
No PowerShell activation script is needed.

## First experiment

Read [the service time converter](src/transport_analyzer/gtfs/time.py) and
[its tests](tests/test_time.py). Predict the difference between 23:55:00 and
24:05:00 before running the last command. The expected offsets are 86100 and 86700.
Replacing 24:05:00 with 00:05:00 moves that event to the beginning of the same
service day. A later stage will match offsets to service dates, including overlapping
trips from the previous day. The converter expects a populated field. The importer
will handle missing times separately.

## Publish from your own GitHub account

With Git and GitHub CLI installed, verify your signed-in account before publishing.
Use gh auth login if necessary. Run these once in a new project directory.
Inspect the staged file list before committing. Keep raw data and secrets local.

```powershell
gh auth status
git init -b main
git add .github .gitignore README.md pyproject.toml config docs src tests
git diff --cached --stat
git commit -m "Initialize Transport Analyzer and test GTFS service-day offsets"
gh repo create DanielSobczynski/transport-analyzer --public --source=. --remote=origin --push
```

Alternatively use VS Code Source Control to initialize the repository, commit the
listed files and publish to GitHub as a public repository.

## Project notes

- [Architecture and sprint acceptance criteria](docs/architecture.md)
- [Feed registry](config/sources.toml)
- [GTFS Schedule reference](https://gtfs.org/documentation/schedule/reference/)
- [ZTP Kraków](https://gtfs.ztp.krakow.pl/) publishes the source schedules under CC BY 4.0.
