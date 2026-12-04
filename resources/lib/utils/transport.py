# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    Pure-Python HTTP transport shared by the providers.

    Everything goes through netclient's modernized stdlib handshake (Chrome150
    cipher order, ALPN, no legacy protocols) with a non-JS User-Agent. No
    native modules are involved, so this works on every Kodi box, including
    Android, where addon-dir .so files sit on a noexec mount and can never be
    dlopen'ed.

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

import random
import string

from tulip.log import log as log_debug


_LETTERS = string.ascii_lowercase


def _fake_name():

    name = random.choice(_LETTERS).upper() + ''.join(
        random.choice(_LETTERS) for _ in range(random.randint(8, 14))
    )

    # keep 'bot' out of the string just in case
    name = name.replace('Bot', 'Bxt')

    return '{0}/{1}{2}'.format(
        name,
        random.randint(0, 99),
        '.{0}'.format(random.randint(0, 99)) if random.random() < 0.5 else '',
    )


def fake_user_agent():

    """Random non-JS-looking UA, as per anubypass."""

    parts = [_fake_name() for _ in range(random.randint(3, 6))]

    return '{0} ({1})'.format(_fake_name(), '; '.join(parts))


def session(cookie=None, user_agent=None, timeout=25):

    """Returns a netclient modern session, or None when netclient is missing.

    cookie is a raw 'name=value; ...' string; user_agent defaults to the
    non-JS agent that walks past proof-of-work gates on its own.
    """

    try:
        from netclient import modern_session
    except Exception:
        return None

    return modern_session(
        cookie=cookie,
        user_agent=user_agent or fake_user_agent(),
        timeout=timeout
    )


def sessions(cookie=None, user_agent=None, timeout=25):

    '''Yields the portable transport as (name, session) pairs.

    The same page can gate one fingerprint while waving another through, so
    callers may try each yielded session in turn before escalating. Yields
    nothing when netclient cannot be imported (it is a hard dependency, so
    that path should not happen). Callers close what they open.
    '''

    sess = session(cookie=cookie, user_agent=user_agent, timeout=timeout)

    if sess is None:
        return

    log_debug('Transport: netclient modern transport')

    yield 'stdlib', sess


def close(sess):

    '''Releases a session's resources; safe to call more than once.'''

    if sess is None:
        return

    try:
        sess.close()
    except Exception:
        pass
