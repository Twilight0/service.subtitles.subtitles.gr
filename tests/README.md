# Subtitles.gr test suite

Two kinds of tests, both runnable from the add-on's own directory:

```bash
cd service.subtitles.subtitles.gr

# offline: filters, transport rules, the hand-off page, the language files
python3 -m unittest tests.test_units -v

# live: every provider, against the real sites
python3 -m unittest tests.test_live_providers -v

# the hand-off JavaScript, run in node against pages saved from the live site
python3 -m unittest tests.test_userscript -v

# everything
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## What the tests are

`tests/harness.py` mocks Kodi's own C bindings (`xbmc`, `xbmcgui`,
`xbmcplugin`, `xbmcvfs`, `xbmcaddon`) and nothing else: tulip, netclient,
domparsers, unicache and fuzzywuzzy are the real modules from the local
libraries repository, so the code under test is the code that ships.

| File | Covers |
|---|---|
| `test_units.py` | the Subtitles.gr relevance filter, the page charset, the transport's rules, the hand-off page and the userscript it serves, the two language files staying in step, and curl_cffi being gone for good |
| `test_live_providers.py` | every provider's search against its live site, the downloads, and the transport end to end |
| `test_userscript.py` | the hand-off JavaScript, executed in node against the two page shapes the site serves (with the captcha form, and with only a download link) |
| `userscript_functional_test.js` | the node side of that test |

## Notes

- The live tests hit the network on purpose and retry: these sites rate-limit,
  and a burst of requests is answered with 429 or a read timeout.
- A download whose archive holds a nested `.rar` cannot be unpacked outside
  Kodi, because that needs Kodi's `rar://` virtual filesystem. The test says
  so and skips instead of failing.
- The userscript test needs `node`; it skips itself when node is missing.
- `tests/` is excluded from the release package (see `exclude_dirs` in
  `addons_dir/config.json`).
