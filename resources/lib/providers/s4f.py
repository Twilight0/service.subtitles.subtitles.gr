# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    Subs4Free / Subs4Series provider, ported from
    service.subtitles.greeksubs by Bugatsinho and rewritten to tulip idioms.

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

import os
import re
import sys
import traceback
import zipfile
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, build_opener

from resources.lib.utils.tools import Cancelled, Gated, NeedsPass, pick, cache_method, cache_duration, randomagent
from resources.lib.utils import transport
from tulip import kodi as control
from netclient import Net
from domparsers import parseDOM
from tulip.cleantitle import replaceHTMLCodes
from urllib.parse import quote_plus, quote, unquote_plus, urlencode
from urllib.request import urlopen, Request
from io import BytesIO
from tulip.log import log as log_debug


class S4f:

    def __init__(self):

        self.list = []
        self.base_link = 'https://www.subs4free.club'
        self.base_tv_link = 'https://www.subs4series.com'
        self.search = 'search_report.php?search={0}&searchType=1'
        self.user_agent = 'curl/8.14.1'

    @staticmethod
    def _split(query):

        query = str(query)

        if '/imdb=' in query:
            query, imdb = query.split('/imdb=', 1)
        else:
            imdb = '0'

        return query.strip(), imdb.strip()

    def _series_search(self, keyword, timeout):

        '''
        Series search goes through the modern stdlib transport: subs4series
        sits behind Cloudflare plus Anubis, and the Chrome150-ordered
        handshake is what passes the modern-client checks. No native modules
        involved, so this runs on every Kodi box including Android.
        Returns a list of (url, title, downloads) tuples.
        '''

        from netclient import modern_session

        sess = modern_session(timeout=timeout)

        url = '/'.join([self.base_tv_link, self.search.format(quote_plus(keyword))])

        try:
            response = sess.get(url, headers={'Referer': self.base_tv_link + '/'}, timeout=timeout)
        except Exception as e:
            log_debug('S4f series search request failed: ' + str(e))
            return []
        finally:
            sess.close()

        result = response.text

        if 'not a bot' in result.lower() or 'Attention Required' in result or self._captcha(result):
            log_debug('S4f series search was challenged despite impersonation')
            try:
                ray = re.search(r'Ray ID:?\s*([0-9a-f]+)', result)
                shown_ip = re.search(r'Your IP:\s*.*?([0-9]{1,3}(?:\.[0-9]{1,3}){3})', result)
                log_debug('S4f block identifiers: ray={0} ip={1}'.format(
                    ray.group(1) if ray else '?',
                    shown_ip.group(1) if shown_ip else '?'
                ))
                dump = control.join(
                    control.transPath('special://temp'), 's4f_challenge.html'
                )
                with open(dump, 'w', encoding='utf-8') as handle:
                    handle.write('<!-- {0} -->\n{1}'.format(url, result))
                log_debug('S4f challenge body dumped for inspection')
            except Exception as error:
                log_debug('S4f challenge dump failed: {0}'.format(error))
            return []

        entries = re.findall(
            r'<a href="(/greek-subtitles/[^"]+)"[^>]*title="([^"]+)"', result, flags=re.I
        )

        urls = []

        for href, name in entries:
            try:
                downloads = self._series_downloads(result, href)
            except Exception:
                downloads = '0'

            urls.append(
                (
                    self._absolute(self.base_tv_link, href),
                    re.sub(r'^Greek subtitles for\s+', '', name).strip(),
                    downloads,
                )
            )

        return urls

    @staticmethod
    def _series_downloads(result, href):

        '''Picks the <B>N</B>DLs count belonging to one search row.'''

        index = result.find(href)

        if index < 0:
            return '0'

        window = result[index:index + 2500]
        found = re.findall(r'<B>(\d+)</B>DLs', window, flags=re.I)

        return found[0] if found else '0'

    @cache_method(cache_duration(440))
    def get(self, query, mode=None):

        '''
        mode selects the catalogue: 'movies' for Subs4Free, 'series' for
        Subs4Series. None keeps the old auto behaviour (title plus year means
        movies, SxxExx means series) and exists for anything still calling
        without a mode.
        '''

        self.list = []
        query, _imdb = self._split(query)

        try:

            query = ' '.join(unquote_plus(re.sub(r'%\w\w', ' ', quote_plus(query))).split())
            query = re.sub(r'\bS(\d{1,2})\s+E(\d{1,2})\b', r'S\1E\2', query, flags=re.I)

            match = re.findall(r'^(?P<title>.+)[\s+\(|\s+](?P<year>\d{4})', query)

            headers = {'User-Agent': self.user_agent}
            timeout = int(control.setting('timeout'))
            is_series = False

            if mode in (None, 'movies') and len(match) > 0:

                title, year = match[0][0], match[0][1]

                headers['Referer'] = 'https://www.subs4free.info/'

                url = '/'.join([self.base_link, self.search.format(quote_plus('{0} {1}'.format(title, year)))])

                result = Net(user_agent=self.user_agent, timeout=timeout).http_GET(
                    url, headers={'Referer': headers['Referer']}
                ).nodecode(True).content.decode('utf-8', errors='replace')
                result = self._text(result)

                divs = parseDOM(result, 'div', attrs={'class': 'movie-download'})
                divs = [i for i in divs if '/subtitles-in-greek' in i]

                urls = [
                    (
                        parseDOM(i, 'a', ret='href')[0],
                        parseDOM(i, 'a', ret='title')[0],
                        re.findall(r'<b>(\d+)</b>DLs', i, flags=re.I)[0]
                    )
                    for i in divs if i
                ]

                urls = [
                    (self._absolute(self.base_link, i[0]), i[1].split('for ', 1)[1], i[2])
                    for i in urls if i
                ]

            else:

                if mode == 'movies':
                    log_debug('S4f movies needs a title plus year query, got: {0}'.format(query))
                    return self.list

                is_series = True

                tv_match = re.findall(r'^(?P<title>.+)\s+(?P<hdlr>S\d+E\d+)', query, flags=re.I)

                if not tv_match:
                    log_debug('S4f needs an SxxExx query for series, got: {0}'.format(query))
                    return self.list

                title, hdlr = tv_match[0]

                urls = self._series_search(
                    '{0} {1}'.format(title, hdlr), timeout
                )

        except Cancelled:

            log_debug('S4f download cancelled by user')


            return

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            log_debug('S4f failed at get function, reason: ' + str(e))

            return

        for i in urls:

            try:

                name = i[1].replace('_', '').replace('%20', '.')
                name = replaceHTMLCodes(name)
                downloads = re.sub('[^0-9]', '', i[2]) or '0'

                self.list.append(
                    {
                        'name': name, 'url': i[0],
                        'source': 's4f_series' if is_series else 's4f',
                        'rating': self._rating(downloads),
                        'title': name, 'downloads': downloads
                    }
                )

            except Cancelled:

                log_debug('S4f download cancelled by user')


                return

            except Exception as e:

                _, __, tb = sys.exc_info()

                traceback.print_tb(tb)

                log_debug('S4f failed at self.list formation function, reason: ' + str(e))

                continue

        return self.list

    @staticmethod
    def _text(result):

        try:
            return result.decode('utf-8', errors='replace')
        except AttributeError:
            return result

    @staticmethod
    def _absolute(base, href):

        href = replaceHTMLCodes(href)

        if href.startswith('http'):
            return href

        return base + href if href.startswith('/') else '/'.join([base, href])

    def _rating(self, downloads):

        try:

            rating = int(downloads)

        except Exception:

            rating = 0

        if rating < 100:
            rating = 1
        elif 100 <= rating < 200:
            rating = 2
        elif 200 <= rating < 300:
            rating = 3
        elif 300 <= rating < 400:
            rating = 4
        elif rating >= 400:
            rating = 5

        return rating

    def download(self, path, url):

        try:

            timeout = int(control.setting('timeout'))
            is_series = 'subs4series' in url

            jar = CookieJar()
            opener = build_opener(HTTPCookieProcessor(jar))

            if is_series:

                return self._series_download(path, url, timeout)

            else:

                headers = {
                    'User-Agent': self.user_agent, 'Accept': '*/*', 'Referer': url, 'Origin': self.base_link
                }

                page = self._open(opener, url, headers, timeout)
                control.sleep(3000)

                pos = parseDOM(page, 'div', attrs={'class': 'download-btn'})[0]
                pos = parseDOM(pos, 'input', ret='value', attrs={'name': 'id'})[0]

                post_url = self.base_link + '/getSub.php'
                post = {'id': pos, 'x': '107', 'y': '35'}

                surl = self._post_url(opener, post_url, post, headers, timeout)
                data = self._read(opener, surl, headers, timeout)

            filename = unquote_plus(surl.rpartition('/')[2].split('?')[0]) or 'subtitle.zip'
            filename = re.sub(r'[\\/:*?"<>|]', '_', filename)

            return self._extract(path, filename, data, timeout)

        except Cancelled:

            log_debug('S4f download cancelled by user')


            return

        except Gated:

            # Raised on purpose: the caller runs the browser hand-off, which
            # needs the download dialog out of the way first.
            raise

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            log_debug('S4f subtitle download failed for the following reason: ' + str(e))

            return

    def _series_download(self, path, url, timeout):

        '''
        Series download honours a user-supplied session cookie (subs4series
        rate-limits downloads behind a reCAPTCHA, which the user clears in
        their own browser and hands over via the 's4f.session' setting).

        Each usable transport is tried in turn: the same page can gate one
        fingerprint while waving another through, so a challenged response is
        worth one retry through the other transport before the user is asked
        to open a browser. Only when every transport is gated does the hand
        off run - captcha first, proof-of-work pass second.

        The gate comes back in shapes: the subtitle page links to
        /getSub-<token>, it embeds the reCAPTCHA form itself, or it answers
        with an Anubis proof-of-work that this client cannot compute. The
        first two are followed here, and when only the form is served its own
        hidden fields are replayed once, so a session that was already vetted
        in a browser is not discarded just because the form is still printed.
        '''

        last_error = None
        last_gate = None

        for name, sess in transport.sessions(
            cookie=control.setting('s4f.session'), timeout=timeout
        ):
            try:
                page = sess.get(url, headers={'Referer': self.base_tv_link + '/'}, timeout=timeout)
                # The body can be read only once: reading it a second time
                # hands back an empty response.
                data = page.nodecode(True).content
                html = data.decode('utf-8', errors='replace')
            except Exception as e:
                log_debug('S4f series download page failed ({0}): {1}'.format(name, e))
                last_error = e
                transport.close(sess)
                continue

            try:
                post_url = url

                if data[:4] != b'PK\x03\x04' and not self._captcha(html):

                    links = re.findall(r'''href=["'](/getSub-.+?)["']''', html, flags=re.I | re.S)

                    if links:
                        post_url = self._absolute(self.base_tv_link, links[0])

                        try:
                            response = sess.get(
                                post_url, headers={'Referer': url}, timeout=timeout
                            )
                        except Exception as e:
                            log_debug('S4f series download request failed: ' + str(e))
                            last_error = e
                            continue

                        # Read once: a second read of the body is empty.
                        data = response.nodecode(True).content
                        html = data.decode('utf-8', errors='replace')

                if data[:4] != b'PK\x03\x04':
                    # The page answered with the download form instead of the
                    # archive. Replay it as printed; the captcha response is not
                    # fabricated, so this only completes for a vetted session.
                    data = self._series_form(sess, html, post_url, timeout)

                if data and data[:4] == b'PK\x03\x04':

                    filename = unquote_plus(post_url.rpartition('/')[2].split('?')[0]) or 'subtitle.zip'
                    filename = re.sub(r'[\\/:*?"<>|]', '_', filename)

                    return self._extract(path, filename, data, timeout)

                if self._captcha(html):

                    # Gated on this transport, but the other one may pass: the
                    # same page gates fingerprints independently, and a browser
                    # elsewhere may see no challenge at all. Record and retry.
                    log_debug('S4f series download captcha gated on {0}, trying next transport'.format(name))
                    last_gate = 'captcha'

                elif self._anubis(html):

                    # Proof-of-work with no captcha widget to tick: worth one
                    # retry through the other transport for the same reason, then
                    # the browser only has to load the page and wait out the check
                    # while the worker picks up the download address it lands on.
                    log_debug('S4f series download Anubis gated on {0}, trying next transport'.format(name))
                    last_gate = 'pass'

                else:

                    # A clean page answers for every transport: nothing left to
                    # escalate, even if an earlier leg was gated.
                    last_gate = None
                    log_debug('S4f series download returned no archive')
            finally:
                transport.close(sess)

        # Escalate on the last gated leg: an earlier gate that a later
        # transport sailed through is stale, not a verdict.
        if last_gate == 'captcha':

            # The token that clears this is minted per request and answers
            # only the page it was solved on, so it cannot be replayed or
            # bought with a cookie: the browser has to produce the file.
            log_debug('S4f series download is captcha gated everywhere, asking for the browser hand-off')

            raise Gated()

        if last_gate == 'pass':

            log_debug('S4f series download is Anubis gated everywhere, asking for a browser pass')

            raise NeedsPass(url)

        if last_error is not None:
            log_debug('S4f series download failed: {0}'.format(last_error))

        return

    def _series_form(self, sess, html, referer, timeout):

        '''Replays the download form the page serves, hidden fields as-is.'''

        match = re.search(
            r'<form[^>]+action=["\'](/getSub-[^"\']+)["\'][^>]*>(.*?)</form>',
            html, flags=re.I | re.S
        )

        if not match:
            return None

        fields = dict(
            re.findall(
                r'<input[^>]+name=["\']([^"\']+)["\'][^>]*?value=["\']([^"\']*)["\']',
                match.group(2), flags=re.I
            )
        )

        try:
            response = sess.post(
                self._absolute(self.base_tv_link, match.group(1)),
                data=fields or {'my_recaptcha_challenge_field': 'manual_challenge'},
                headers={'Referer': referer}, timeout=timeout
            )
        except Exception as e:
            log_debug('S4f series download form post failed: ' + str(e))
            return None

        return response.content

    @staticmethod
    def _anubis(html):

        if isinstance(html, bytes):
            html = html.decode('utf-8', errors='replace')

        return 'anubis_challenge' in html or 'not a bot' in html.lower()

    @staticmethod
    def _captcha(html):

        if isinstance(html, bytes):
            html = html.decode('utf-8', errors='replace')

        return 'g-recaptcha' in html or 'not a bot' in html.lower() or 'Attention Required' in html

    def _extract(self, path, filename, data, timeout):

        '''Unpacks an archive, falling back to rar extraction.'''

        if filename.lower().endswith('.rar'):
            return self._save_rar(path, filename, data, timeout)

        try:

            zip_file = zipfile.ZipFile(BytesIO(data))
            files = zip_file.namelist()
            subs = [i for i in files if i.endswith(('.srt', '.sub'))]

            if not subs:
                raise zipfile.BadZipFile('no subtitles inside archive')

            subtitle = pick(subs)
            zip_file.extract(subtitle, path)

            return control.join(path, subtitle)

        except zipfile.BadZipFile:

            return self._save_rar(path, filename, data, timeout)

    def _open(self, opener, url, headers, timeout):

        req = Request(url)
        req.add_header('User-Agent', headers.get('User-Agent', randomagent()))

        for key, value in headers.items():
            if key != 'User-Agent':
                req.add_header(key, value)

        response = opener.open(req, timeout=timeout)
        data = response.read()

        try:
            return data.decode('utf-8', errors='replace')
        except Exception:
            return data

    def _read(self, opener, url, headers, timeout):

        req = Request(url)
        req.add_header('User-Agent', headers.get('User-Agent', randomagent()))

        return opener.open(req, timeout=timeout).read()

    def _post_url(self, opener, url, post, headers, timeout):

        req = Request(url, data=urlencode(post).encode('utf-8'))
        req.add_header('User-Agent', headers.get('User-Agent', randomagent()))

        for key, value in headers.items():
            if key != 'User-Agent':
                req.add_header(key, value)

        return opener.open(req, timeout=timeout).geturl()

    def _last_url(self, opener, url, headers, timeout):

        # page was already fetched with _open, just resolve the final url
        req = Request(url)
        req.add_header('User-Agent', headers.get('User-Agent', randomagent()))

        return opener.open(req, timeout=timeout).geturl()

    def _save_rar(self, path, filename, data, _timeout):

        f = control.join(path, filename)

        with open(f, 'wb') as subFile:
            subFile.write(data)

        control.execute('Extract("{0}","{1}")'.format(f, path))

        for _i in range(0, 10):

            try:

                _dirs, files = control.listDir(path)

                if any(i.endswith(('.srt', '.sub')) for i in files):
                    break

                control.sleep(1000)

            except Exception:
                pass

        _dirs, files = control.listDir(path)
        filenames = [i for i in files if i.endswith(('.srt', '.sub'))]

        if not filenames:
            log_debug('S4f could not extract subtitle from rar archive')
            return

        filename = pick(filenames)

        return control.join(path, filename)
