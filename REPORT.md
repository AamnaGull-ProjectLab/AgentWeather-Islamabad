# Islamabad · 24-hour weather and air-quality forecasting

## Data and question

Can yesterday's same-hour value be improved with locally available history? The fixed sample contains 8,496 consecutive UTC hours from 1 January to 20 December 2026 inclusive. The last 24 are reserved for one final forecast. The dashboard labels times in Asia/Karachi. The replay forecasts 05:00 PKT on 20 December to 04:00 on 21 December from a 04:00 PKT issue time.

The sample joins [Open-Meteo historical weather](https://open-meteo.com/en/docs/historical-weather-api) with [Open-Meteo air quality](https://open-meteo.com/en/docs/air-quality-api) at 33.69, 73.04. Weather and Copernicus Atmosphere Monitoring Service (CAMS) air estimates represent grid cells. They are imperfect proxies for ground conditions. Data via [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), extracted, renamed and aligned by hour. The replay uses no private station data. Historical products may be revised and may differ from the values actually available at issue time.

The scheduled version uses [OpenWeather](https://openweathermap.org/current) for current weather including wind converted from m/s to km/h. [AQICN](https://aqicn.org/api/) supplies current AQI when its timestamp is in the issue hour. Stale or failed responses leave the corresponding Open-Meteo estimate in place and create an ingestion note. UV and PM2.5 use the air feed. Open-Meteo recent weather and air fields can include model estimates. Failure of this underlying feed stops the run rather than publishing invented observations. A station change or switch between products can cause drift.

## Missing data and exploration

Features are keyed by UTC hour. A gap is filled from the last available reading for up to three hours, then from the median of up to 14 prior same-hour values with at least two available. Remaining incomplete windows are excluded. Targets always use the unfilled series. Missing current features prevent a forecast when no estimate is available. The historical sample has no missing values in the eight input fields. Gap handling was exercised separately by deleting hours in a test.

The table covers the 8,472 hours before the final day. The dashboard also shows daily series, monthly means, hour profiles and correlations. Bearing statistics below are descriptive only because 359° and 1° are close on a compass.

|Output|Mean|Median|95th percentile|Maximum|24 h correlation|
|---|---:|---:|---:|---:|---:|
|temperature|22.1097|23.2|33.8|41.5|0.9646|
|humidity|61.4034|63.0|92.0|100.0|0.8126|
|rain|0.1041|0.0|0.5|10.7|0.0529|
|wind|6.1272|5.6|12.6|32.7|0.2432|
|bearing|198.6889|229.0|347.0|360.0|0.2797|
|aqi|114.3706|109.0|165.0|210.0|0.8345|
|uv|1.3524|0.0|6.6|10.7|0.9546|
|wet|0.1209|0.0|1.0|1.0|0.2045|

Rain was sparse. About 12.1% of hours met the 0.1 mm event definition. Rain persistence was weak, which supports separate predictions for hourly amount and event probability. Temperature and UV have recurring daily cycles. Humidity and AQI vary with the season, making a winter validation period different from much of training. Wind uses sine and cosine for direction, then converts predicted components back to degrees.

## Forecast design

Each input hour t maps to t + 24 hours. At issue time T, rows T−23 through T produce T+1 through T+24. Each output uses its corresponding historical window, so the shortest lead does not incorporate every observation up to T. Calendar features use Pakistan time. Changes and 6/24-hour rolling means include no future rows. The network sees 12 consecutive feature rows. The earliest windows are lost to rolling statistics.

The chronological 80/20 split begins validation on 9 October at 21:00 UTC. A 24-hour embargo prevents any fitted label from reaching the first validation input. There are 6,707 training and 1,683 validation examples. Scalers use training rows only.

- The naive forecast repeats the input hour. For rain probability it repeats yesterday's event as zero or one.
- SARIMAX uses an AR(1) error model with current value and daily and annual harmonics. Inference uses its fitted regression coefficients with future error set to zero. This approximation avoids updating residuals from unrevealed labels.
- Random forests use 50 trees per output with at least seven samples per leaf.
- The PyTorch LSTM shares a 40-unit recurrent layer across outputs. It trains for 12 epochs with standardized targets. Wet-event regression is clipped to [0,1] and is not independently calibrated.
- After inspecting initial validation results, a 50/50 temperature blend of forest and persistence was added. Its small gain needs replication. The final day was excluded from selection.

## Validation results

RMSE in native units. Wet is a probability, so its squared RMSE is the Brier score. Direction uses shortest angular distance and a circular reference for R². Undefined R² is left blank. All validation MAE and R² values and the final day's scores are in the accompanying CSV files.

|Metric|Naive|SARIMAX|Forest|LSTM|Winner|Winning RMSE|
|---|---:|---:|---:|---:|---|---:|
|temperature|1.3158|1.6021|1.3797|3.1147|blend|1.3089|
|humidity|9.9486|14.4121|9.5343|10.1873|forest|9.5343|
|rain|0.6503|0.4606|0.4590|0.4666|forest|0.4590|
|wind|3.5776|2.7260|2.8999|3.0146|sarimax|2.7260|
|bearing|63.5460|56.2042|61.6410|60.5076|sarimax|56.2042|
|aqi|19.9613|20.3152|19.9197|20.1396|forest|19.9197|
|uv|0.3032|0.3142|0.3317|0.5372|naive|0.3032|
|wet|0.3112|0.2451|0.2491|0.2388|lstm|0.2388|

Seven outputs improved on validation. UV stayed with persistence. On the held-out day six improved, UV tied, and wind direction worsened from 96.259° to 96.377° RMSE. AQI improved from 14.271 to 10.541 on this day but its validation improvement was only about 0.04. One day cannot establish generalization. Rolling seasonal backtests and live station comparisons are needed before operational use.

The registry receives a versioned bundle containing only per-output winners. An incumbent is re-evaluated on the current validation period and wins ties. With no improvement there is no new registry version. Baseline and candidate evaluations are separate ledger categories. SHAP values explain the first forecast hour by switching five groups between the training reference mean and the input sequence. They describe model sensitivity. They do not establish cause and effect.

## Agents and audit

1. Forecast emits 24 × 8 entries with issue, target, lead, value, family and version. The feature store ledger saves JSON batches keyed by time and category. Only the most recent state is restored for report reuse and cooldown.
2. Alert applies inclusive thresholds of AQI 151, temperature 40 °C, rain 10 mm/h, humidity 90%, UV 8 and wind 50 km/h. These are illustrative project rules. Advisory wording draws on [AirNow](https://smoke.airnow.gov/aqi/action-days/) and [WHO UV guidance](https://www.who.int/news-room/questions-and-answers/item/radiation-the-ultraviolet-%28uv%29-index). Public, sensitive-group and worker messages remain deterministic.
3. Report writes a bulletin once per Pakistan calendar day and when a new hazard category appears. Optional Groq generation rewrites a numeric summary. The ledger stores prompt, response or error class, latency and status. A disabled key or failed call returns the deterministic bulletin. The replay made zero remote calls. A simulated timeout passed the fallback test. Live reliability and factual fidelity remain unmeasured.
4. Drift compares the latest 168 feature hours against a subsample of training values using the two-sample KS statistic. A value over 0.45 requests retraining. Temperature and AQI crossed in replay at 0.776 and 0.552. Seasonal differences can trigger warnings even when accuracy is stable. The model check compares RMSE from at least 24 matured, same-version, full-lead forecasts in the previous 72 hours to validation RMSE. A ratio above 1.5 requests fit. A 12-hour cooldown limits repeats. The replay had no mature ledger, so model drift was tested with injected errors. A simulated hourly execution reached the retraining handler. External notification and registry promotion still need live verification.

Validation was challenging for alerts. Of 184 AQI alerts, 127 matched 362 actual high hours (69.0% precision, 35.1% recall). Humidity caught 1 of 68 hours with 10 alerts. The only heavy rain hour was missed. Heat, wind and UV had no positive hours in validation, so recall is unknown. These results are inadequate for public warnings. Test event classifiers and calibrate thresholds on a development period before evaluating on a new season.

## Operational status

Local replay, tests, grouped SHAP and Streamlit ran successfully. GitHub Actions, live provider keys, Hopsworks storage, the team webhook and public hosting have not been verified. The workflow reads the full offline ledger, which can become costly as it grows. Use bounded reads and retention policies for long deployments. See README.md for activation and checks.
