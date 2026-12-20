"""Settings are split by environment.

- base.py: everything shared.
- dev.py:  local development in Docker (DEBUG on).
- test.py: pytest (fast password hashing, owner DB role so it can create the test database).
- prod.py: production (DEBUG off, HTTPS, strict cookies). Every secret comes from env vars.

Pick one with the DJANGO_SETTINGS_MODULE environment variable.
"""
