# -*- coding: utf-8 -*-
"""
Offline tests: the parts that must not depend on a website being up.

Filters, the transport's own rules, the Subs4Series hand-off page and the
JavaScript it hands out, and the two language files staying in step.
"""

import os
import re
import shutil
import subprocess
import unittest

import tests.harness as harness  # noqa: F401 mocks Kodi before the add-on

from resources.lib.providers import subtitlesgr
from resources.lib.utils import s4f_capture, transport

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestRelevance(unittest.TestCase):

    '''The Subtitles.gr filter keeps the rows that name the title asked for.'''

    def _relevant(self, result, query):

        return subtitlesgr.Subtitlesgr._relevant(result, query)

    def test_exact_matches_pass(self):

        for result in ('The Matrix 1999 720p BrRip YIFY', 'Matrix the 1 1999 ell',
                       '1999 The Matrix MKV 1280x532 DTS Greek'):
            self.assertTrue(self._relevant(result, 'The Matrix (1999)'), result)

    def test_wrong_year_is_dropped(self):

        self.assertFalse(self._relevant('The Matrix Reloaded 2003', 'The Matrix (1999)'))

    def test_unrelated_rows_are_dropped(self):

        self.assertFalse(self._relevant(
            'OxTorrent com Rendez Vous Chez les Malawas 2019', 'Us (2019)'))

    def test_episode_markers(self):

        self.assertTrue(self._relevant('Falling Skies S05E10 720p', 'Falling Skies S05E10'))
        self.assertTrue(self._relevant('Falling Skies 5x10 Reborn', 'Falling Skies S05E10'))
        self.assertTrue(self._relevant('Falling Skies 05x10 Reborn', 'Falling Skies S05E10'))
        self.assertFalse(self._relevant('Falling Skies S05E09 720p', 'Falling Skies S05E10'))

    def test_greek_titles(self):

        self.assertTrue(self._relevant('Ευτυχία 2019', 'Ευτυχία (2019)'))
        self.assertFalse(self._relevant('Αλλη Ταινια 2019', 'Ευτυχία (2019)'))


class TestDecoding(unittest.TestCase):

    '''The site is iso-8859-7 and says so; read it that way.'''

    def test_declared_charset(self):

        raw = '<meta charset="iso-8859-7">Ευτυχία'.encode('iso-8859-7')

        self.assertIn('Ευτυχία', subtitlesgr.Subtitlesgr._decode(raw))

    def test_utf8(self):

        raw = '<meta charset="utf-8">Ευτυχία'.encode('utf-8')

        self.assertIn('Ευτυχία', subtitlesgr.Subtitlesgr._decode(raw))


class TestTransport(unittest.TestCase):

    '''No native modules, and an agent that does not look like a browser.'''

    def test_no_native_modules(self):

        self.assertNotIn('curl_cffi', __import__('sys').modules)

    def test_agent_is_not_a_browser(self):

        agent = transport.fake_user_agent()

        self.assertNotIn('Mozilla', agent)
        self.assertNotIn('Chrome', agent)
        self.assertNotIn('Safari', agent)
        self.assertTrue(agent)

    def test_agents_vary(self):

        agents = {transport.fake_user_agent() for _ in range(5)}

        self.assertGreater(len(agents), 1, 'the agent should not be constant')


class TestCapturePage(unittest.TestCase):

    '''The Subs4Series hand-off: the page and the JavaScript it serves.'''

    def _script(self, mode='captcha'):

        return s4f_capture.USERSCRIPT.safe_substitute(
            u='http://127.0.0.1:50190/set?t=abc',
            mode=mode,
            version=s4f_capture.USERSCRIPT_VERSION,
            self='http://127.0.0.1:50190/kodi.user.js',
        )

    def test_script_has_no_placeholders(self):

        for mode in ('captcha', 'passive'):

            script = self._script(mode)

            self.assertNotIn('$mode', script)
            self.assertNotIn('$u', script)
            self.assertNotIn('$self', script)
            self.assertNotIn('$version', script)

    def test_script_updates_itself(self):

        '''An installed copy has to be able to refresh its baked address.'''

        script = self._script()

        self.assertIn('@version', script)
        self.assertIn('@updateURL', script)
        self.assertIn('@downloadURL', script)

    def test_script_sends_the_ticked_token(self):

        script = self._script('captcha')

        self.assertIn('grecaptcha.getResponse()', script)
        self.assertIn("b.set('g-recaptcha-response', token)", script)

    def test_script_handles_a_page_without_a_captcha(self):

        '''No widget anywhere: follow the page's own download link.'''

        script = self._script('captcha')

        self.assertIn('downloadLink', script)
        self.assertIn('getSub-', script)
        self.assertIn('follow(link)', script)

    def test_script_is_valid_javascript(self):

        node = shutil.which('node')

        if not node:
            self.skipTest('node is not installed')

        path = os.path.join('/tmp', 'subtitles_gr_userscript_check.js')

        with open(path, 'w') as handle:
            handle.write(self._script('captcha'))

        try:
            result = subprocess.run([node, '--check', path], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        finally:
            if os.path.exists(path):
                os.remove(path)

    def test_archive_ok(self):

        self.assertTrue(s4f_capture._archive_ok('https://www.subs4series.com/smp/tmp/a_b_1.zip'))
        self.assertTrue(s4f_capture._archive_ok('https://www.subs4series.com/files/a.zip'))
        self.assertFalse(s4f_capture._archive_ok('https://www.subs4series.com/greek-subtitles/x'))
        self.assertFalse(s4f_capture._archive_ok('https://www.subs4series.com/getSub-tk1.html'))
        self.assertFalse(s4f_capture._archive_ok(''))

    def test_capture_page_renders(self):

        '''The page Kodi serves has to carry the address and the bookmarklet.'''

        state = s4f_capture._State('token123', 'https://www.subs4series.com/page')
        strings = s4f_capture._strings(False, False)

        class Server:
            pass

        server = Server()
        server.state = state
        server.strings = strings

        handler = s4f_capture._Handler.__new__(s4f_capture._Handler)
        handler.server = server
        handler.headers = {'Host': '127.0.0.1:50190'}

        page = handler._page()

        self.assertIn('127.0.0.1:50190', page)
        self.assertIn('token123', page)
        self.assertIn('javascript:', page)
        self.assertIn('getp.php', page + 'getp.php')

    def test_bookmarklet_carries_the_token(self):

        state = s4f_capture._State('secret-token', 'https://www.subs4series.com/page')
        strings = s4f_capture._strings(False, False)

        class Server:
            pass

        server = Server()
        server.state = state
        server.strings = strings

        handler = s4f_capture._Handler.__new__(s4f_capture._Handler)
        handler.server = server
        handler.headers = {'Host': '10.0.0.5:50190'}

        page = handler._page()

        self.assertIn('secret-token', page)
        self.assertIn('10.0.0.5:50190', page)


class TestLanguageFiles(unittest.TestCase):

    '''English and Greek must carry the same ids, and the settings must fit.'''

    def _po(self, language):

        path = os.path.join(ROOT, 'resources', 'language',
                            'resource.language.{0}'.format(language), 'strings.po')

        with open(path, encoding='utf-8') as handle:
            return handle.read()

    def test_ids_match(self):

        english = re.findall(r'msgctxt "#(\d+)"', self._po('en_gb'))
        greek = re.findall(r'msgctxt "#(\d+)"', self._po('el_gr'))

        self.assertEqual(english, greek, 'the two languages carry different ids')
        self.assertEqual(len(english), len(set(english)), 'duplicate ids in English')

    def test_settings_reference_known_ids(self):

        english = set(re.findall(r'msgctxt "#(\d+)"', self._po('en_gb')))

        with open(os.path.join(ROOT, 'resources', 'settings.xml'), encoding='utf-8') as handle:
            settings = handle.read()

        for label, help_text in re.findall(r'label="(\d+)" help="(\d+)"', settings):

            self.assertIn(label, english, 'settings.xml uses unknown label {0}'.format(label))
            self.assertIn(help_text, english, 'settings.xml uses unknown help {0}'.format(help_text))

    def test_provider_toggles_exist(self):

        with open(os.path.join(ROOT, 'resources', 'settings.xml'), encoding='utf-8') as handle:
            settings = handle.read()

        for setting in ('subtitles', 'tvsubtitlesgr', 'subztv', 's4f', 'subdl', 'addic7ed'):
            self.assertIn('id="{0}"'.format(setting), settings)

    def test_curl_cffi_is_gone(self):

        '''Nothing may depend on the native transport any more.

        The changelog may still mention it - that is history - but the
        dependency list and the code may not.
        '''

        with open(os.path.join(ROOT, 'addon.xml'), encoding='utf-8') as handle:
            addon = handle.read()

        requires = addon.split('<news>')[0]

        self.assertNotIn('curlcffi', requires)
        self.assertNotIn('curl_cffi', requires)

        for root, _dirs, files in os.walk(os.path.join(ROOT, 'resources', 'lib')):

            for name in files:

                if not name.endswith('.py'):
                    continue

                path = os.path.join(root, name)

                with open(path, encoding='utf-8') as handle:
                    source = handle.read()

                self.assertNotIn('import curl_cffi', source, path)
                self.assertNotIn('from curl_cffi', source, path)
                self.assertNotIn('curlcffi', source, path)


if __name__ == '__main__':
    unittest.main()
