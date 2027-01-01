# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    Moviesubtitles.org provider. Movies only, Greek only.

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

import re
import sys
import traceback
from urllib.error import HTTPError

from resources.lib.utils.files import fetch, steady, unpack
from resources.lib.utils.match import relevant, title_key
from resources.lib.utils.tools import Cancelled, cache_duration, cache_method, failed, randomagent
from tulip import kodi as control
from netclient import Net
from tulip.cleantitle import replaceHTMLCodes
from urllib.parse import quote_plus, unquote_plus, urlencode
from urllib.request import urlopen, Request
from tulip.log import log as log_debug


class Moviesubs:

    def __init__(self):

        self.list = []
        # This site serves a self-signed certificate, so https cannot be
        # verified and the provider is useless over TLS. Its own pages link
        # to each other over plain http, and that is what is used here.
        self.base_link = 'http://www.moviesubtitles.org/'
        self.search_link = self.base_link + 'search.php'
        self.user_agent = (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/120.0 Safari/537.36'
        )

    @staticmethod
    def _split(query):

        query = str(query)

        if '/imdb=' in query:
            query, _imdb = query.split('/imdb=', 1)

        return query.strip()

    def _search(self, title, timeout):

        # The search answers a GET: a POST is served the front page instead of
        # the results, which looks like "no subtitles for this movie".
        url = '{0}?{1}'.format(self.search_link, urlencode({'q': title}))

        req = Request(url)
        req.add_header('User-Agent', self.user_agent)
        req.add_header('Referer', self.base_link)

        try:
            data = urlopen(req, timeout=timeout).read()
        except HTTPError as e:
            # search answers 500 but still carries the results
            data = e.read()

        return data.decode('utf-8', errors='replace')

    @cache_method(cache_duration(440))
    def get(self, query, language='gr'):

        self.list = []
        query = asked = self._split(query)

        try:

            query = ' '.join(unquote_plus(re.sub(r'%\w\w', ' ', quote_plus(query))).split())
            timeout = int(control.setting('timeout'))

            match = re.findall(r'^(?P<title>.+)[\s+\(|\s+](?P<year>\d{4})', query)

            if len(match) == 0:
                log_debug('Moviesubs offers subtitles for movies only')
                return self.list

            title, year = match[0][0].strip(), match[0][1]

            page = self._search(title, timeout)

            movies = re.findall(
                r'<a href="/(movie-\d+[^"]*)">([^<]+?)\s*\((\d{4})\)</a>', page, flags=re.I
            )

            # the title as it was asked: the query above has lost its signs
            title = re.sub(r'\s*\(?\d{4}\)?\s*$', '', asked)
            films = [(href, replaceHTMLCodes(name)) for href, name, y in movies if y == year]

            movie = next(
                (href for href, name in films if title_key(name) == title_key(title)), None
            ) or next(
                (href for href, name in films if relevant(name, title)), None
            )

            if movie is None:
                log_debug('Moviesubs did not provide any results')
                return self.list

            page = Net(user_agent=self.user_agent, timeout=timeout).http_GET(
                self.base_link + movie
            ).nodecode(True).content.decode('utf-8', errors='replace')

            if isinstance(page, bytes):
                page = page.decode('utf-8', errors='replace')

            blocks = re.findall(
                r'<a href="/(subtitle-\d+\.html)"[^>]*>([\s\S]*?)</a>', page, flags=re.I
            )
            # Greek subtitles only (English when called for translation)
            blocks = [(href, body) for href, body in blocks if 'flags/{0}.gif'.format(language) in body]

            if not blocks:
                log_debug('Moviesubs did not provide any results')
                return self.list

        except Cancelled:

            log_debug('Moviesubs download cancelled by user')


            return

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            failed('moviesubs', e)

            return

        for href, block in blocks:

            try:

                name = re.search(r'<b>([\s\S]*?)</b>', block, flags=re.I).groups()[0]
                name = re.sub(r'<.+?>', '', name).strip()
                name = replaceHTMLCodes(name)

                try:
                    downloads = re.search(
                        r'downloads\.png[\s\S]{0,200}?<td[^>]*>\s*(\d+)\s*</td>', block, flags=re.I
                    ).groups()[0]
                except (AttributeError, IndexError):
                    downloads = '0'

                downloads = re.sub('[^0-9]', '', downloads) or '0'

                try:
                    bad, good = re.search(
                        r'color:red">(\d+)</span>\s*/\s*<span[^>]*color:green">(\d+)',
                        block, flags=re.I
                    ).groups()
                    total = int(bad) + int(good)
                    rating = max(1, round(5 * int(good) / total)) if total else 5
                except (AttributeError, IndexError, ValueError):
                    rating = 5

                self.list.append(
                    {
                        'name': name, 'url': self.base_link + href,
                        'source': 'moviesubs_tr' if language != 'gr' else 'moviesubs',
                        'rating': rating, 'title': name, 'downloads': downloads
                    }
                )

            except Exception as e:

                log_debug('Moviesubs failed at self.list formation function, reason: ' + str(e))

                continue

        return self.list

    def download(self, path, url):

        try:

            timeout = int(control.setting('timeout'))
            headers = {'User-Agent': self.user_agent, 'Referer': url}

            page = steady(lambda: Net(user_agent=self.user_agent, timeout=timeout).http_GET(
                url, headers={'Referer': url}
            ).nodecode(True).content).decode('utf-8', errors='replace')

            wait_id = re.search(r'href="(download-\d+\.html)"', page, flags=re.I).groups()[0]

            req = Request(self.base_link + wait_id)
            req.add_header('User-Agent', randomagent())
            req.add_header('Referer', url)

            data = fetch(lambda: urlopen(req, timeout=timeout).read())

            filename = unquote_plus(wait_id.replace('.html', '.zip'))
            filename = re.sub(r'[\\/:*?"<>|]', '_', filename)

            return unpack(path, filename, data)

        except Cancelled:

            log_debug('Moviesubs download cancelled by user')

            raise

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            log_debug('Moviesubs subtitle download failed for the following reason: ' + str(e))

            return
