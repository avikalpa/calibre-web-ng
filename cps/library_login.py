"""One login for the library and the services that hang off it.

Anki sync and Ink Away sync take the library's own username and password,
checked here by the same rules as the sign-in page, so nobody keeps a second
account for them.
"""
from . import logger, ub

log = logger.create()


def check_login(username, password):
    """The library user for this name and password, or None. The same rules as
    the library's own sign-in: LDAP when it is configured, never Guest."""
    from sqlalchemy import func
    from werkzeug.security import check_password_hash
    from . import config, constants, services
    if not username or not password:
        return None
    user = ub.session.query(ub.User).filter(func.lower(ub.User.name) == username.strip().lower()).first()
    if not user or user.name.lower() == 'guest':
        return None
    if config.config_login_type == constants.LOGIN_LDAP and services.ldap:
        ok, error = services.ldap.bind_user(user.name, password)
        if error is not None:
            log.error(error)
        return user if ok else None
    return user if check_password_hash(str(user.password), password) else None
