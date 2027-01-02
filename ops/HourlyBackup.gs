// Copy to a private, unshared Apps Script project. No web deployment needed.
const repo = 'https://api.github.com/repos/AamnaGull-ProjectLab/AgentWeather-Islamabad';
const workflow = '/actions/workflows/weather.yml';

function github(path, payload) {
  const secret = PropertiesService.getScriptProperties().getProperty('WEATHER_DISPATCH_TOKEN');
  if (!secret) throw new Error('Set WEATHER_DISPATCH_TOKEN in project properties');
  const options = {
    method: payload ? 'post' : 'get',
    headers: {Authorization: 'Bearer ' + secret, Accept: 'application/vnd.github+json'},
    followRedirects: false, muteHttpExceptions: true
  };
  if (payload) {
    options.contentType = 'application/json';
    options.payload = JSON.stringify(payload);
  }
  const response = UrlFetchApp.fetch(repo + path, options);
  const status = response.getResponseCode();
  if (status < 200 || status >= 300) throw new Error('GitHub HTTP ' + status);
  return payload ? null : JSON.parse(response.getContentText());
}

function checkWeather() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  try {
    const now = new Date();
    if (now.getUTCMinutes() < 12) return;
    const hour = now.toISOString().slice(0, 13);
    const props = PropertiesService.getScriptProperties();
    const attempts = JSON.parse(props.getProperty('attempts') || '[]')
      .filter(t => new Date(t).toISOString().slice(0, 13) === hour);
    if (attempts.length >= 2 || attempts.some(t => now.getTime() - t < 1200000)) return;
    const file = github('/contents/latest.json?ref=main');
    const data = JSON.parse(Utilities.newBlob(Utilities.base64Decode(file.content.replace(/\s/g, ''))).getDataAsString());
    const issued = new Date(data.issued.replace(' ', 'T'));
    if (issued.toISOString().slice(0, 13) === hour && data.state.ledger.length === 192) return;
    const runs = github(workflow + '/runs?branch=main&per_page=10').workflow_runs;
    if (runs.some(run => run.status !== 'completed')) return;
    github(workflow + '/dispatches', {ref:'main', inputs:{mode:'hourly', watchdog:true}});
    props.setProperty('attempts', JSON.stringify(attempts.concat(now.getTime())));
  } finally {
    lock.releaseLock();
  }
}

function stopWeatherBackup() {
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === 'checkWeather')
    .forEach(t => ScriptApp.deleteTrigger(t));
}

function installWeatherBackup() {
  github(workflow);
  stopWeatherBackup();
  ScriptApp.newTrigger('checkWeather').timeBased().everyMinutes(10).create();
}
