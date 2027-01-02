# AgentWeather · Islamabad

[Islamabad forecast dashboard](https://agentweather-islamabad-aamnagull.streamlit.app/) · [Project report](REPORT.md)

This project predicts six weather and air-quality categories at 33.69° N, 73.04° E. A run issues 24 rows with eight numeric outputs. See the [technical report](REPORT.md) for the validation results and limitations.

## Evaluate without API keys

From the repository root, run `python pipeline.py demo` with Python 3.12. Open `.cache/demo/dashboard.html` or inspect `.cache/demo/forecast.json`. No credentials are needed. The demo does not publish anything, write to Hopsworks or change latest.json.

- **Full replay** uses the dependencies under **Reproduce training**. It trains on the checked-in hourly sample and runs the agents with deterministic reporting. Drift requests are simulated.
- **Saved example** runs with the Python standard library when ML packages are missing. It validates and displays 192 archived predictions and explicitly reports that no new training or inference occurred. Installing requirements.txt alone provides the dashboard dependencies.
- **Automatic selection** applies locally to `python pipeline.py`, `hourly`, `train` and `bootstrap` without either Hopsworks setting. One missing credential is a configuration error. With both set, normal live execution is unchanged. Use `python pipeline.py hourly --live` to require credentials.
- **GitHub Actions** requires live credentials for hourly, train and bootstrap. An evaluator running in CI should explicitly choose `python pipeline.py demo`. Authentication and service failures never switch a live run into a replay.

## Evaluation guide

- [Run 14](https://github.com/AamnaGull-ProjectLab/AgentWeather-Islamabad/actions/runs/52321337176) completed on 28 December 2026. It published 192 forecast values, flagged high AQI and humidity, and completed drift-triggered training. Rainfall, AQI and rain probability received new models for subsequent forecasts.
- **Overview** separates the latest OpenWeather reading from the selected forecast hour. Check the issue date and source details before interpreting a value. CAMS indicates a gridded air estimate.
- **Agents** shows the four LangGraph nodes, their code, alerts, LLM call history and drift decisions. **Explore data** and **Models and SHAP** show historical patterns, model scores and explanations.
- [Run 14 validation data](results/run14_validation.csv) and [alert results](results/run14_alerts.csv) preserve the evaluation behind that forecast. The live snapshot changes on each successful publication.

## Open the dashboard

Use Python 3.12. From this directory on Windows, run the following commands in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The Streamlit viewer checks the public main branch every five minutes while open. It compares complete forecasts by issue time and run number, keeps the newest available session or bundled copy when a fetch fails, and labels the historical example if none is available. A viewer refresh does not run the model. Forks should update the URL in snapshot.py. For a quick offline look, the distribution also includes Islamabad_Dashboard.html in the repository root.

## Reproduce training

In a separate Python 3.12 environment, run the following from the repository root. Python here refers to the environment interpreter. The Torch wheel command targets Windows or Linux CPU.

```bash
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r training.txt
python -m pytest -q
python replay.py
```

The replay uses sample/islamabad.csv.gz, fits the candidates, writes the local champion bundle under .cache and regenerates example.json. Only use --reuse for a trusted fit you created yourself. No API keys are needed for the sample.

## Activate the cloud pipeline

1. Push the repository including .github/workflows/weather.yml to your own GitHub repository. Preserve main as the default branch. Review the code and public data before enabling write access. The workflow commits the dashboard snapshot to its branch. It does not commit credentials or model binaries.
2. Create a [Hopsworks](https://app.hopsworks.ai/) project with Feature Store and Model Registry access. Create [OpenWeather](https://openweathermap.org/api), [AQICN](https://aqicn.org/data-platform/token/) and [Groq](https://console.groq.com/) credentials. Review station terms before displaying data publicly.
3. Under GitHub Settings → Secrets and variables → Actions, add repository secrets HOPSWORKS_PROJECT, HOPSWORKS_API_KEY, OPENWEATHER_KEY, AQICN_TOKEN and GROQ_API_KEY. Add TEAM_WEBHOOK for a team endpoint accepting a JSON text field. Without it drift warnings stay in Actions and the dashboard. Use the optional variable HOPSWORKS_HOST for a custom host. Never put keys in Git, reports or chat.
4. In Actions → Islamabad weather → Run workflow, choose bootstrap once. Check for isb_raw, isb_features and isb_ledger version 1, model islamabad_hourly and a new latest.json. Confirm source attribution in the app and review ingestion fallbacks. If offline reads lag, wait for materialization and rerun. A new project needs bootstrap before hourly or train.
5. Run hourly and train manually. Verify 192 forecast entries, separate baseline and candidate logs, the report and model promotion decisions. Check any provider failures. Then set the Actions repository variable WEATHER_ENABLED to true. Hourly checks run at minutes 07, 27 and 47 with duplicate suppression. See [scheduling and optional independent backup](ops/README.md). Daily training is scheduled for 19:48 UTC (00:48 PKT). Check account quotas. Scheduled runs may start late.
6. Deploy main / app.py on [Streamlit Community Cloud](https://share.streamlit.io/) using Python 3.12. The app uses requirements.txt only. Check the forecast cycle and run number against the latest successful hourly publication. If the old interface persists, verify the app tracks main and app.py, then reboot it.

For local cloud runs install `python -m pip install "hopsworks[python]==5.2.5"` with the training environment, export the same secrets and run `python pipeline.py bootstrap`, `python pipeline.py hourly` or `python pipeline.py train`. These commands write to the configured project.

## Code map

- weather/data.py handles alignment, imputation and labels.
- weather/models.py fits, scores and selects per-output models.
- weather/agents.py implements the four LangGraph nodes.
- weather/analytics.py and weather/evaluation.py produce EDA, explanations and alert checks.
- weather/store.py and pipeline.py persist each run and coordinate retraining.
- app.py is the read-only dashboard. tests/test_pipeline.py covers timing, outages and agent behaviour.

[Run 5](https://github.com/AamnaGull-ProjectLab/AgentWeather-Islamabad/actions/runs/52142949031) produced a forecast with Groq and backup feeds. This is an internship prototype. Follow official warnings for safety decisions.

### Verify an update

After initial setup, use **hourly** for a manual check and **train** for a deliberate training run. Bootstrap is for initial history. Source details shows the provider and why a fallback was selected. Check the Actions summary after the run. A green manual run alone does not verify a schedule. Look for [scheduled executions](https://github.com/AamnaGull-ProjectLab/AgentWeather-Islamabad/actions?query=event%3Aschedule) and check that the hourly snapshot advances.

An HTTP 401 requires checking the corresponding secret and provider account. An invalid AQICN token requires checking AQICN_TOKEN. A delayed station does not require resetting a token. HTTP 429 indicates a provider limit. No raw error body, token or request URL is needed to debug these cases. For public use, review [WAQI terms and attribution](https://aqicn.org/api/), including any applicable notice or permission. Do not publish archived station data.

## Inspect the agents

Open Islamabad_Dashboard.html in a browser, or run Streamlit. The HTML file is a fixed replay. Streamlit renders the same interface with latest.json when available. Run python dashboard.py to regenerate the offline copy. The landscape is an illustration of Islamabad and is independent of the forecast.

Select any row under **Agent activity** and expand **Python implementation**. The viewer extracts the actual functions from weather/agents.py via the Python syntax tree. The graph button shows how LangGraph connects the nodes. These controls inspect the saved run. They do not dispatch a live job.

| Panel | Function | Evidence |
| --- | --- | --- |
| Forecast | predict_node | Individual predictions, model and lead hour |
| Alert | alert_node and alerts | Rule thresholds, audience guidance, validation counts |
| Weather Report | report_node and generate | Report, API or fallback status, prompt, response and failures |
| Drift | monitor_node and drift | KS scores, matched errors and training decision |

The key icon shows secret names and Python paths. Values are never embedded. If Groq is disabled, the reporting node uses its deterministic bulletin. A training request is handled by pipeline.execute in the scheduled pipeline. A historical replay only records the decision.
