# Islamabad · 24-hour weather and air-quality forecasting

## Cloud evaluation · 28 December 2026

[Run 14](https://github.com/AamnaGull-ProjectLab/AgentWeather-Islamabad/actions/runs/52321337176) published the [20:00 PKT forecast](https://github.com/AamnaGull-ProjectLab/AgentWeather-Islamabad/blob/38b0e80/latest.json). The forecast covered 21:00 on 28 December through 20:00 on 29 December. OpenWeather reported 9.82 °C at 20:04. The model predicted 10.31 °C for 21:00. These timestamps differ, so their difference cannot measure forecast error. The AQICN reading was 454 minutes old and the station search found no fresh replacement. CAMS via Open-Meteo provided the AQI input.

### Validation of the models used for this forecast

The last completed evaluation available at forecast time used 6,954 training windows and 1,745 validation windows. All eight incumbent models reduced validation RMSE against the 24-hour persistence baseline. The table uses the incumbent row for each output. The [complete comparison](results/run14_validation.csv) includes each candidate. The validation set informed model selection. Live accuracy still requires matching predictions with later observations.

| Output | Family | Baseline RMSE | Model RMSE | Reduction | MAE | R² |
|---|---|---:|---:|---:|---:|---:|
| temperature | blend | 1.311 | 1.292 | 1.5% | 0.958 | 0.935 |
| humidity | blend | 10.223 | 9.678 | 5.3% | 7.406 | 0.546 |
| rain | forest | 0.694 | 0.491 | 29.2% | 0.142 | -0.014 |
| wind | sarimax | 3.626 | 2.775 | 23.5% | 2.199 | 0.116 |
| bearing | sarimax | 64.133 | 58.231 | 9.2% | 42.018 | 0.158 |
| aqi | sarimax | 21.273 | 20.166 | 5.2% | 16.580 | 0.518 |
| uv | blend | 0.283 | 0.264 | 6.7% | 0.093 | 0.949 |
| wet | sarimax | 0.333 | 0.274 | 17.6% | 0.191 | -0.145 |

Rain is hourly millimetres, wet is rain probability on a 0–1 scale, and bearing is wind direction in degrees. A small temperature gain is sensitive to changing weather. An improvement over persistence can coexist with a low R².

### Agents and operational reliability

- The forecast agent produced 24 distinct target hours for each of eight outputs. Two alert rules fired, for high AQI and high humidity. The report agent reused the earlier bulletin. Its saved Groq call succeeded in 487 ms. The recent log also retained one failed HTTP call. Reusing a bulletin can leave earlier figures visible, so hourly cards take precedence.
- In [hourly alert validation](results/run14_alerts.csv), AQI caught 193 of 429 high hours with 239 warnings (80.8% precision, 45.0% recall). Humidity caught 15 of 82 with 45 warnings (33.3% precision, 18.3% recall). The one heavy rain hour was missed. No positive heat, UV or wind hours were available to estimate recall. The alerts are experimental.
- Temperature data drift reached 0.7525 against a 0.45 threshold. Retraining finished and promoted models for rain, AQI and rain probability. Temperature retained its incumbent. The new models apply after this forecast. All eight model-error checks had zero mature same-version matches. The 24-match requirement prevents an unsupported drift conclusion.
- Scheduled hourly runs 9 and 11 and daily run 10 succeeded. There were multi-hour gaps between scheduled starts. The pipeline backfills missed input hours but cannot recreate an on-time forecast. Scheduled run 12 lost its Hopsworks connection during ledger commit. The revised writer checks for an existing receipt before retrying and the cooldown follows completed drift fits. Recovery was tested with simulated disconnections. Run 14 confirms the complete retraining path, without establishing whether a disconnect occurred again.
- During the deployment check, Streamlit still showed 27 December while GitHub held run 14. The updated viewer polls the public snapshot, validates the hourly grid and retains the newest complete copy. Refreshing an open page cannot compensate for a missed workflow.

The following sections document the original historical replay and earlier cloud checks. Each uses its own evaluation period.

## Data and question

Can yesterday's same-hour value be improved with locally available history? The fixed sample contains 8,496 consecutive UTC hours from 1 January to 20 December 2026 inclusive. The last 24 are reserved for one final forecast. The dashboard labels times in Asia/Karachi. The replay forecasts 05:00 PKT on 20 December to 04:00 on 21 December from a 04:00 PKT issue time.

The sample joins [Open-Meteo historical weather](https://open-meteo.com/en/docs/historical-weather-api) with [Open-Meteo air quality](https://open-meteo.com/en/docs/air-quality-api) at 33.69, 73.04. Weather and Copernicus Atmosphere Monitoring Service (CAMS) air estimates represent grid cells. They are imperfect proxies for ground conditions. Data via [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), extracted, renamed and aligned by hour. The replay uses no private station data. Historical products may be revised and may differ from the values actually available at issue time.

The original scheduled version uses [OpenWeather](https://openweathermap.org/current) for current weather including wind converted from m/s to km/h. [AQICN](https://aqicn.org/api/) supplies current AQI when its timestamp is in the issue hour. Stale or failed responses leave the corresponding Open-Meteo estimate in place and create an ingestion note. UV and PM2.5 use the air feed. Open-Meteo recent weather and air fields can include model estimates. Failure of this underlying feed stops the run rather than publishing invented observations. A station change or switch between products can cause drift.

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
3. Report writes a bulletin once per Pakistan calendar day and when a new hazard category appears. Optional Groq generation rewrites a numeric summary. The ledger stores prompt, response or error class, latency and status. A disabled key or failed call returns the deterministic bulletin. The replay made zero remote calls. A simulated timeout passed the fallback test. See the operational check below for the first successful Groq call. Long-term reliability and factual fidelity remain unmeasured.
4. Drift compares the latest 168 feature hours against a subsample of training values using the two-sample KS statistic. A value over 0.45 requests retraining. Temperature and AQI crossed in replay at 0.776 and 0.552. Seasonal differences can trigger warnings even when accuracy is stable. The model check compares RMSE from at least 24 matured, same-version, full-lead forecasts in the previous 72 hours to validation RMSE. A ratio above 1.5 requests fit. A 12-hour cooldown limits repeats. The replay had no mature ledger, so model drift was tested with injected errors. A simulated hourly execution reached the retraining handler. The live check below covers registry promotion. External webhook delivery remains unverified.

Validation was challenging for alerts. Of 184 AQI alerts, 127 matched 362 actual high hours (69.0% precision, 35.1% recall). Humidity caught 1 of 68 hours with 10 alerts. The only heavy rain hour was missed. Heat, wind and UV had no positive hours in validation, so recall is unknown. These results are inadequate for public warnings. Test event classifiers and calibrate thresholds on a development period before evaluating on a new season.


## Operational check · 27 December 2026

The [deployed dashboard](https://agentweather-islamabad-aamnagull.streamlit.app/) displayed a 22:00 PKT snapshot from [manual run 5](https://github.com/AamnaGull-ProjectLab/AgentWeather-Islamabad/actions/runs/52142949031). The Hopsworks registry showed islamabad_hourly version 1. Training and hourly retrieval succeeded. The data pipeline reads feature groups directly, so there is no explicit Feature View linking the model to the feature catalog.

### Cloud validation

This separate experiment used 6,951 training examples and 1,744 validation examples. Validation began at 01:00 UTC on 15 October. Six outputs beat yesterday's observation and two retained it. These are validation results, not live accuracy estimates. Full unrounded metrics are in results/cloud_validation_dec27.csv.

| Output | Baseline RMSE | Selected family | RMSE |
|---|---:|---|---:|
| Temperature | 1.3039 | Blend | 1.2848 |
| Relative humidity | 10.2160 | Persistence | 10.2160 |
| Rain amount | 0.6939 | Random forest | 0.4913 |
| Wind speed | 3.6292 | SARIMAX | 2.7752 |
| Wind bearing | 64.0650 | SARIMAX | 58.2622 |
| AQI | 21.1429 | SARIMAX | 20.0542 |
| UV | 0.2829 | Persistence | 0.2829 |
| Rain event | 0.3327 | SARIMAX | 0.2732 |

The 24-hour window comprised 192 outputs. The alert agent flagged high humidity. In cloud validation, AQI caught 193 of 425 high hours with 239 warnings. Humidity caught 18 of 82 high hours with 67 warnings. The only heavy rain event was missed. Heat, wind and UV had no positive cases. Thresholds remain research rules with substantial misses. A different season and independent event testing are needed.

The ledger contained an earlier failed Groq call. After replacing the obsolete model, the report agent logged a successful call in 493 ms. Temperature's KS distance was 0.7525 against 0.45. The agent observed the existing cooldown. The same threshold crossing on adjacent runs does not establish that forecast accuracy worsened. Same-version model error monitoring requires 24 distinct matured full-lead timestamps.

### Source handling and follow-up

Run 5 used Open-Meteo recent weather and CAMS air estimates. At 17:12 UTC the station timestamp was 11:30 UTC. A reading 342 minutes old could not stand in for current conditions. OpenWeather returned a generic ValueError in the earlier code. The precise cause is unknown.

The update trims credentials and distinguishes transport, timestamp, provider and measurement errors. It accepts an observation less than 60 minutes old, rejects future timestamps and searches up to two nearby Islamabad station feeds within 25 km after a stale or invalid station reading. These distance and age limits are project choices. When the recent reading crosses an hour boundary, it enters predictors only. Raw current-hour estimates remain available for evaluation and the private ingestion ledger records the override. UV and PM2.5 still come from CAMS. Station outages and mixed source distributions remain limitations.

A focused retrospective comparison added equal-weight forest and persistence candidates for humidity and UV to future cloud fits. In the original sample, humidity validation RMSE improved from 9.9486 to 9.3145, UV from 0.3032 to 0.2877. On the previously inspected last day humidity improved against persistence from 10.9564 to 10.0443, while UV worsened from 0.4823 to 0.5816. This follow-up is exploratory. The original replay preserves its original candidate set. Cloud promotion still requires a validation improvement over both the baseline and incumbent.

The SDK pin now matches the observed 5.2.5 Hopsworks backend. The run history below records the subsequent cloud checks. Repeated same-hour forecasts count once per target in drift evaluation. The workflow currently reads the full ledger, so bounded queries and retention controls will be needed for long deployments.

## Reliability follow-up · 2 January 2027

Scheduled hourly starts 33 and 35 were about 6 hours 47 minutes apart. Backup checks target minutes 07, 27 and 47. A complete forecast for the current hour suppresses repeated scheduled inference. An optional independent timer is documented in ops. Neither delivery cadence nor timer activation is assumed from the configuration.

Run 25 registered model version 8 before a Delta/HDFS read failed while committing the training log. The writer now recognises that specific storage error, checks receipts and retries missing records without repeating registry creation. Run 31 computed 192 forecast values before a humidity SARIMAX convergence failure interrupted drift training. A second optimizer now retries that candidate. If both attempts fail, validation records the exclusion and scores the remaining candidates and incumbent. A failure in the later drift fit remains visible in Actions while the completed forecast can still be published. These safeguards are locally tested. Other historical exit codes require their own tracebacks.
