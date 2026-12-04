# -*- coding: utf-8 -*-
"""
The hand-off JavaScript, tested for real.

The userscript the add-on serves is written to disk, the two pages it has to
cope with are fetched from the live site, and the script is then run against
them in node with a small DOM shim. That covers both flows: a page with the
captcha form (the tick) and a page without one (follow the download link).
"""

import os
import shutil
import subprocess
import tempfile
import unittest

import tests.harness as harness  # noqa: F401 mocks Kodi before the add-on

from resources.lib.utils import s4f_capture, transport

HERE = os.path.dirname(os.path.abspath(__file__))

PAGE = 'https://www.subs4series.com/greek-subtitles/s2548a2269a/mobland-s02e05-1080p-hevc-x265-megusta-elite'


class TestUserscript(unittest.TestCase):

    def setUp(self):

        self.directory = tempfile.mkdtemp(prefix='subtitles_gr_js_')

    def tearDown(self):

        shutil.rmtree(self.directory, ignore_errors=True)

    def _script(self, mode):

        return s4f_capture.USERSCRIPT.safe_substitute(
            u='http://127.0.0.1:50199/set?t=TOKEN',
            mode=mode,
            version=s4f_capture.USERSCRIPT_VERSION,
            self='http://127.0.0.1:50199/kodi.user.js',
        )

    def _fetch_pages(self):

        '''The two page shapes the site serves, saved for the shim.

        The site alternates between printing the captcha form and printing a
        download link, and which one it prints changes over time. Both are
        wanted: the form is taken from the live site, and the link shape is
        derived from it when the site is not serving that shape right now, so
        the script's second path is always covered.
        '''

        import re

        session = transport.session(timeout=30)

        try:

            anchor = None
            form = None

            for _attempt in range(6):

                response = session.get(PAGE, headers={'Referer': 'https://www.subs4series.com/'})
                html = response.nodecode(True).content.decode('utf-8', 'replace')

                if 'my_recaptcha_challenge_field' in html and form is None:
                    form = html

                if re.search(r'href=["\']/getSub-', html) and anchor is None:
                    anchor = html

                if anchor and form:
                    break

                harness.wait(3)

            if form is None:
                self.skipTest('the site did not serve the captcha page this time')

            if anchor is None:
                anchor = self._link_shape(form)

            return anchor, form

        finally:
            transport.close(session)

    @staticmethod
    def _link_shape(page):

        '''
        The page as the site prints it when it serves a download link
        instead of the form: the form is gone and a download link is there.
        '''

        import re

        without_form = re.sub(r'<form[^>]*>[\s\S]*?</form>', '', page, flags=re.I)

        link = '<a href="/getSub-tkMTc5MzY5NjE1NjMwMzcxMzM1ODY5OTYyODU4Nzcz.html">Get</a>'

        marker = re.search(r'<div[^>]+class=["\'][^"\']*box_top', without_form, flags=re.I)

        if marker:
            without_form = without_form[:marker.end()] + link + without_form[marker.end():]
        else:
            without_form = link + without_form

        return without_form

    def test_userscript_flows(self):

        node = shutil.which('node')

        if not node:
            self.skipTest('node is not installed')

        anchor, form = self._fetch_pages()

        if not anchor or not form:
            self.skipTest('the site did not serve both page shapes this time')

        with open(os.path.join(self.directory, 's4f_page_anchor.html'), 'w', encoding='utf-8') as handle:
            handle.write(anchor)

        with open(os.path.join(self.directory, 's4f_page_form.html'), 'w', encoding='utf-8') as handle:
            handle.write(form)

        for mode in ('captcha', 'passive'):

            with open(os.path.join(self.directory, 'userscript_{0}.js'.format(mode)), 'w',
                      encoding='utf-8') as handle:
                handle.write(self._script(mode))

        environment = dict(os.environ)
        environment['SUBTITLES_GR_FIXTURES'] = self.directory

        result = subprocess.run(
            [node, os.path.join(HERE, 'userscript_functional_test.js')],
            capture_output=True, text=True, env=environment,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
