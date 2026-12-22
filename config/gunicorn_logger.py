"""The production web server's access log, without the secret part of links.

gunicorn writes the path of every request. For /p/<token>/, /invite/<token>/ and
/sign-in/new-password/... the path itself opens something, so it is cut out here, the same
way HideLinkTokensFilter does it for Django's own log lines (D-056). Used by the Dockerfile:
--logger-class config.gunicorn_logger.Logger
"""

from gunicorn.glogging import Logger as GunicornLogger

from apps.core.request_id import hide_link_tokens


class Logger(GunicornLogger):
    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        atoms["U"] = hide_link_tokens(atoms["U"] or "")
        atoms["r"] = hide_link_tokens(atoms["r"] or "")
        return atoms
