// Functional test for the generated hand-off userscript.
//
// The script is the one the add-on serves; the DOM is a small shim built from
// the real pages that were saved from the live site, so the script is
// exercised against the markup the site actually serves.

const fs = require('fs');
const vm = require('vm');

function buildDom(html) {

  const forms = [];
  const anchors = [];

  const formRe = /<form[^>]*action=["']([^"']+)["'][^>]*>([\s\S]*?)<\/form>/gi;
  let match;

  while ((match = formRe.exec(html)) !== null) {

    const action = match[1];
    const body = match[2];
    const fields = [];

    const inputRe = /<input[^>]*name=["']([^"']+)["'][^>]*?value=["']([^"']*)["'][^>]*>/gi;
    let input;

    while ((input = inputRe.exec(body)) !== null) {
      fields.push({name: input[1], value: input[2]});
    }

    forms.push({
      action,
      fields,
      getAttribute(name) {
        if (name === 'action') { return action; }
        return null;
      },
      querySelector(selector) {
        const found = /name=["']([^"']+)["']/.exec(selector);
        if (!found) { return null; }
        return fields.some(f => f.name === found[1]) ? {name: found[1]} : null;
      }
    });
  }

  const anchorRe = /<a[^>]+href=["']([^"']+)["']/gi;

  while ((match = anchorRe.exec(html)) !== null) {
    anchors.push({href: match[1]});
  }

  return {forms, anchors};
}

async function run(scriptPath, html, options) {

  const dom = buildDom(html);
  const posted = [];
  let timer = null;
  let cleared = false;
  let ticks = 0;

  const page = {href: 'https://www.subs4series.com/page'};

  const sandbox = {
    document: {
      forms: dom.forms,
      cookie: options.cookie || 'PHPSESSID=abc123',
      getElementById(id) {
        if (id === 'anubis_challenge' && options.challenge) {
          return {textContent: '{"rules":{"algorithm":"fast"}}'};
        }
        if (id === 'anubis_version' && options.challenge) {
          return {textContent: 'v1.26.2'};
        }
        if (id === 'status' && options.challenge) {
          return {textContent: 'Calculating... Difficulty: 4'};
        }
        return null;
      },
      querySelectorAll(selector) {
        if (selector.indexOf('getSub-') !== -1) {
          return dom.anchors
            .filter(a => a.href.indexOf('getSub-') !== -1)
            .map(a => ({href: a.href}));
        }
        return [];
      }
    },
    location: page,
    grecaptcha: {
      getResponse() {
        return options.tick || '';
      }
    },
    fetch(url, init) {
      posted.push({url: String(url), body: init && init.body ? String(init.body) : null});
      const response = options.responseUrl || 'https://www.subs4series.com/smp/tmp/x_MobLand_1.zip';
      return Promise.resolve({
        url: response,
        headers: {get() { return 'application/zip'; }}
      });
    },
    setInterval(fn) {
      timer = fn;
      return 1;
    },
    clearInterval() {
      cleared = true;
      timer = null;
    },
    URLSearchParams,
    FormData: class {
      constructor(form) {
        this.entries = (form && form.fields ? form.fields : []).map(f => [f.name, f.value]);
      }
      set(k, v) {
        const found = this.entries.find(e => e[0] === k);
        if (found) { found[1] = v; } else { this.entries.push([k, v]); }
      }
      toString() {
        return this.entries.map(e => e[0] + '=' + encodeURIComponent(e[1])).join('&');
      }
    },
    URL,
    console,
    Promise
  };

  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;

  const code = fs.readFileSync(scriptPath, 'utf8');
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, {filename: scriptPath});

  // Drive the interval the way the browser would, and stop as soon as the
  // script clears it.
  const limit = options.ticks || 130;

  for (let i = 0; i < limit && !cleared; i++) {
    ticks += 1;
    if (timer) { timer(); }
  }

  // Let the fetch promises settle, the way the browser would.
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));

  const handedOver = String(page.href).indexOf('/set?t=') !== -1 ? page.href : null;

  return {posted, ticks, handedOver};
}

// The fixtures and the scripts are produced by the python test that runs
// this file, so that the script under test is the one the add-on serves.
const dir = process.env.SUBTITLES_GR_FIXTURES || '/tmp';

const formPage = fs.readFileSync(dir + '/s4f_page_form.html', 'utf8');
const anchorPage = fs.readFileSync(dir + '/s4f_page_anchor.html', 'utf8');

const scriptCaptcha = dir + '/userscript_captcha.js';
const scriptPassive = dir + '/userscript_passive.js';

let failures = 0;

function check(label, condition, detail) {
  if (condition) {
    console.log('  ok   ' + label);
  } else {
    failures += 1;
    console.log('  FAIL ' + label + (detail ? ' :: ' + detail : ''));
  }
}

async function main() {

  console.log('captcha mode, page with the form, token ticked:');
  {
    const r = await run(scriptCaptcha, formPage, {tick: 'TOKEN-123'});
    check('the form was posted', r.posted.length === 1, JSON.stringify(r.posted).slice(0, 200));
    check('the ticked token was sent',
          r.posted.length === 1 && r.posted[0].body.indexOf('TOKEN-123') !== -1,
          r.posted.length ? r.posted[0].body : 'no post');
    check('the hand-over happened', !!r.handedOver, String(r.handedOver));
    check('the hand-over carries the archive', !!r.handedOver && r.handedOver.indexOf('&z=') !== -1,
          String(r.handedOver));
    check('the hand-over carries the cookie', !!r.handedOver && r.handedOver.indexOf('&c=') !== -1,
          String(r.handedOver));
  }

  console.log('captcha mode, no token ticked:');
  {
    const r = await run(scriptCaptcha, formPage, {tick: ''});
    check('nothing was posted', r.posted.length === 0);
    check('nothing was handed over', !r.handedOver);
    check('it kept waiting', r.ticks > 100, 'ticks: ' + r.ticks);
  }

  console.log('passive mode, page without a form but with a download link:');
  {
    const r = await run(scriptPassive, anchorPage, {tick: ''});
    check('the download link was fetched', r.posted.length === 1, JSON.stringify(r.posted).slice(0, 200));
    check('the archive was handed over', !!r.handedOver && r.handedOver.indexOf('&z=') !== -1,
          String(r.handedOver));
    check('the hand-over carries the cookie', !!r.handedOver && r.handedOver.indexOf('&c=') !== -1,
          String(r.handedOver));
  }

  console.log('passive mode, page with a form (falls back to the captcha path):');
  {
    const r = await run(scriptPassive, formPage, {tick: 'TOKEN-999'});
    check('the form was posted', r.posted.length === 1, JSON.stringify(r.posted).slice(0, 200));
    check('the token was sent', r.posted.length === 1 && r.posted[0].body.indexOf('TOKEN-999') !== -1);
    check('the hand-over happened', !!r.handedOver);
  }

  console.log('a proof-of-work check in progress (the real page is on its way):');
  {
    const r = await run(scriptPassive, formPage, {tick: '', challenge: true});
    check('nothing was handed over', !r.handedOver, String(r.handedOver));
    check('nothing was posted', r.posted.length === 0);
    check('it kept waiting', r.ticks > 100, 'ticks: ' + r.ticks);
  }

  console.log('a proof-of-work check in progress, captcha mode:');
  {
    const r = await run(scriptCaptcha, formPage, {tick: '', challenge: true});
    check('nothing was handed over', !r.handedOver, String(r.handedOver));
    check('nothing was posted', r.posted.length === 0);
  }

  console.log(failures === 0 ? 'USERSCRIPT TESTS OK' : failures + ' FAILURES');
  process.exit(failures === 0 ? 0 : 1);
}

main();
