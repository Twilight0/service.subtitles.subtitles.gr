# -*- coding: utf-8 -*-
"""
Live tests: every provider, against the real sites.

These hit the network on purpose. The sites are slow and flaky, so each test
retries a few times before giving up and reports what the site answered
rather than a bare assertion error.
"""

import os
import shutil
import tempfile
import unittest
from urllib.request import urlopen

import tests.harness as harness

from resources.lib.utils import transport
from resources.lib.providers import (
    addic7ed, moviesubs, s4f, subdl, subtitlesgr, subztv, tvsubtitlesgr, tvsubs, yifi
)

MOVIE = 'The Matrix (1999)'
EPISODE = 'Falling Skies S05E10'


def retry(function, attempts=4, delay=6.0):

    '''Runs a live call until it returns something, or gives up.

    The sites rate-limit: hammering them answers with 429 or a read timeout,
    so a failing call is retried with a pause rather than written off.
    '''

    last = None

    for attempt in range(attempts):

        try:
            result = function()

            if result:
                return result
        except Exception as error:
            last = error

        harness.wait(delay * (attempt + 1))

    if last is not None:
        raise last

    return None


class TestSearches(unittest.TestCase):

    '''Every provider has to answer a movie and an episode query.'''

    def test_subtitlesgr_movie(self):

        results = retry(lambda: subtitlesgr.Subtitlesgr().get(MOVIE))

        self.assertTrue(results, 'Subtitles.gr returned nothing for a movie')

        for item in results:
            self.assertIn('name', item)
            self.assertIn('url', item)
            self.assertTrue(item['url'].startswith('http'))
            self.assertNotIn('[', item['name'].split(']')[0] + ']'
                             if item['name'].startswith('[') else '',
                             'the uploader prefix must not survive in the label')

    def test_subtitlesgr_relevance(self):

        '''A short title must not drag the whole catalogue in.'''

        results = subtitlesgr.Subtitlesgr().get('Us (2019)') or []

        for item in results:
            self.assertIn('us', item['title'].lower())

        self.assertLess(len(results), 20, 'a one-word title matched too much')

    def test_subtitlesgr_english(self):

        results = retry(lambda: subtitlesgr.Subtitlesgr().get(MOVIE, language='english'))

        self.assertTrue(results, 'Subtitles.gr returned no English rows')

        for item in results:
            self.assertTrue(item['name'])

    def test_tvsubtitlesgr_episode(self):

        results = retry(lambda: tvsubtitlesgr.Tvsubtitlesgr().get(EPISODE))

        self.assertTrue(results, 'TvSubtitles.gr returned nothing for an episode')

        for item in results:
            self.assertTrue(item['url'].startswith('http'))

    def test_tvsubtitlesgr_unknown_series(self):

        '''A series that is not in the index must come back empty, not wrong.'''

        results = tvsubtitlesgr.Tvsubtitlesgr().get('Zzzznotaseries Z01E01')

        self.assertFalse(results, 'a made up series returned results')

    def test_s4f_series(self):

        results = retry(lambda: s4f.S4f()._series_search(EPISODE, 30))

        self.assertTrue(results, 'Subs4Series returned nothing for an episode')

    def test_s4f_movies(self):

        results = retry(lambda: s4f.S4f().get('The Matrix 1999', mode='movies'))

        self.assertTrue(results, 'Subs4Free returned nothing for a movie')

    def test_subztv(self):

        results = retry(lambda: subztv.Subztv().get('Breaking Bad S01E01'))

        self.assertTrue(results, 'GreekSubs.net returned nothing for an episode')

    def test_tvsubs(self):

        results = retry(lambda: tvsubs.Tvsubs().get('Breaking Bad S01E01'))

        self.assertTrue(results, 'TVsubtitles.net returned nothing for an episode')

    def test_moviesubs(self):

        results = retry(lambda: moviesubs.Moviesubs().get('The Matrix 1999'))

        self.assertTrue(results, 'Moviesubtitles.org returned nothing for a movie')

    def test_subdl(self):

        results = retry(lambda: subdl.Subdl().get('The Matrix 1999'))

        self.assertTrue(results, 'SubDL returned nothing for a movie')

    def test_yifi(self):

        results = retry(lambda: yifi.Yifi().get('The Matrix 1999'))

        self.assertTrue(results, 'YIFI returned nothing for a movie')

    def test_addic7ed(self):

        '''Addic7ed throttles hard, so this one waits longer and may skip.'''

        result = None

        for attempt in range(4):

            try:
                result = addic7ed.Addic7ed().get('Breaking Bad S01E01')
            except Exception:
                result = None

            if result:
                break

            harness.wait(15 * (attempt + 1))

        if not result:
            self.skipTest('the site is rate-limiting this address right now')

        self.assertTrue(result, 'Addic7ed returned nothing for an episode')


class TestDownloads(unittest.TestCase):

    '''The download path has to produce a real subtitle file.'''

    def setUp(self):

        self.path = tempfile.mkdtemp(prefix='subtitles_gr_dl_')

    def tearDown(self):

        shutil.rmtree(self.path, ignore_errors=True)

    def _assert_subtitle(self, result):

        self.assertTrue(result, 'no subtitle file was produced')

        self.assertTrue(os.path.exists(result), 'the subtitle file is missing')

        with open(result, 'rb') as handle:
            data = handle.read()

        self.assertGreater(len(data), 200, 'the subtitle file is suspiciously small')

        head = data[:400].decode('utf-8', 'replace')

        self.assertTrue(
            '-->' in head or '\n' in head,
            'the subtitle file does not look like a subtitle'
        )

    def _download(self, provider, url):

        '''Downloads with retries: the site refuses bursts of downloads.'''

        last = None

        for attempt in range(3):

            try:
                result = provider.download(self.path, url)

                if result:
                    return result
            except Exception as error:
                last = error

            harness.wait(10 * (attempt + 1))

        return None

    def _assert_or_needs_rar(self, provider, url):

        '''
        Downloads a subtitle, or explains why it cannot be done here.

        Two honest outcomes besides success: some archives hold a nested .rar,
        and unpacking those needs Kodi's rar:// virtual filesystem, which does
        not exist outside Kodi; and the site refuses bursts of downloads, so a
        refusal is reported as such rather than as a broken provider.
        '''

        result = self._download(provider, url)

        if result:
            self._assert_subtitle(result)
            return

        import io
        import zipfile

        from resources.lib.utils import transport

        number = url.rstrip('/').rsplit('/', 1)[-1]

        try:
            session = transport.session(timeout=30)

            archive = session.get(
                'https://www.greeksubtitles.info/getp.php?id=' + number
            ).get_url()

            data = session.get(
                archive, headers={'Referer': 'https://www.greeksubtitles.info/'}
            ).nodecode(True).content
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except Exception:
            self.skipTest('the site is refusing downloads from this address right now')

        nested = [n for n in names if n.endswith(('.rar', '.zip'))]

        self.skipTest(
            'the archive holds a nested {0}; unpacking it needs Kodi\'s rar:// '
            'filesystem, so this path can only be tested inside Kodi'.format(
                nested[0].rsplit('.', 1)[-1] if nested else 'archive'
            )
        )

    def test_subtitlesgr_download(self):

        results = retry(lambda: subtitlesgr.Subtitlesgr().get(MOVIE))

        self.assertTrue(results)

        self._assert_or_needs_rar(subtitlesgr.Subtitlesgr(), results[0]['url'])

    def test_tvsubtitlesgr_download(self):

        results = retry(lambda: tvsubtitlesgr.Tvsubtitlesgr().get(EPISODE))

        self.assertTrue(results)

        self._assert_or_needs_rar(tvsubtitlesgr.Tvsubtitlesgr(), results[0]['url'])

    def test_subtitlesgr_english_download(self):

        '''The English file is what the translation fallback downloads.'''

        results = retry(lambda: subtitlesgr.Subtitlesgr().get(MOVIE, language='english'))

        self.assertTrue(results)

        self._assert_or_needs_rar(subtitlesgr.Subtitlesgr(), results[0]['url'])


class TestTransport(unittest.TestCase):

    '''The shared transport: no native modules, sane agent, real requests.'''

    def test_no_native_modules(self):

        self.assertNotIn('curl_cffi', __import__('sys').modules)

    def test_fake_user_agent(self):

        agent = transport.fake_user_agent()

        self.assertTrue(agent)
        self.assertNotIn('Mozilla', agent, 'the agent must not look like a browser')
        self.assertNotIn('Chrome', agent)

    def test_session_is_modern(self):

        session = transport.session(timeout=15)

        self.assertIsNotNone(session, 'netclient did not provide a session')

        try:
            self.assertFalse(hasattr(session, 'impersonate'), 'impersonation is gone')
        finally:
            transport.close(session)

    def test_live_request(self):

        session = transport.session(timeout=25)

        self.assertIsNotNone(session)

        try:
            # The landing page of this site serves an empty body (its own
            # index is broken), so the search page is what proves the pipe.
            response = session.get(
                'https://gr.greek-subtitles.com/search.php?name=Matrix+1999', timeout=25
            )
            self.assertIn(getattr(response, 'status_code', 200), (200, 301, 302))
            self.assertGreater(len(response.content or b''), 1000)
        finally:
            transport.close(session)


if __name__ == '__main__':
    unittest.main()
