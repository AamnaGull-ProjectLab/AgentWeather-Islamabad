# Hourly delivery

GitHub Actions runs the pipeline on main. At minutes 07, 27 and 47 the workflow checks the forecast issue hour after acquiring the queue slot. If that UTC hour already has a complete publication, installation and inference are skipped. An ordinary manual hourly dispatch forces a refresh. Daily training remains scheduled at 00:48 Pakistan time. Scheduled checks require WEATHER_ENABLED=true. Backup checks use runner minutes, especially after outages. The scheduler may delay or drop triggers. A delayed job forecasts from its actual execution hour. Missed input rows are backfilled, missed predictions are never fabricated.

## Optional independent timer

Use this if GitHub cron delivery is unreliable. It runs on Google's infrastructure, separate from GitHub scheduling. It does not require a laptop to stay on. The timer only requests this workflow. Training and weather credentials remain in GitHub Actions.

1. First push this update. Check that the workflow shows the new watchdog checkbox. Test a regular manual hourly run with the box clear.
2. In [GitHub token settings](https://github.com/settings/personal-access-tokens/new), create an expiring fine-grained token for only AgentWeather-Islamabad with Actions read/write and Contents read. No contents write permission is needed for this token. It can manage Actions in this repository. Keep it private.
3. In [Google Apps Script](https://script.google.com/home), create a private standalone project. Replace Code.gs with the contents of [HourlyBackup.gs](HourlyBackup.gs). In Project Settings, Script properties, set WEATHER_DISPATCH_TOKEN to the token. Never put the token in code, screenshots or the repository. Keep the project unshared because editors can read project properties.
4. Save, select installWeatherBackup and run once. Review the Google permission prompt. Check Triggers for checkWeather and Executions for any errors. No web app deployment is required.
5. From minute 12 onward, the timer checks every ten minutes. If the current hour is missing and no recent job is active, it requests an hourly run. It limits requests to two per hour at least 20 minutes apart. The GitHub event is workflow_dispatch and the updated dashboard labels it automatic.
6. Run stopWeatherBackup and revoke the token to remove the backup. Renew an expired token in Script properties. If the repository is renamed, update the script URL.

Neither timer guarantees a specific completion minute. Verify the issue time in latest.json, not just a green Actions check. A skipped duplicate is also green. Look for the first error annotation on a failed run. The scheduled job can publish a validated, already logged forecast while still reporting a subsequent training error.
