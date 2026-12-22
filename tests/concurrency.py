"""Run functions at the same moment, in threads, to test locking (D-011).

Each thread gets its own database connection, so the functions really run in parallel
transactions against PostgreSQL. Tests that use this need
`@pytest.mark.django_db(transaction=True)`: the normal test transaction would hide
the other threads' work.

    outcomes = run_at_once(lambda: stock_out(...), lambda: stock_out(...))
    # each outcome is the function's return value, or the exception it raised
"""

import threading

from django.db import connection


def run_at_once(*functions):
    barrier = threading.Barrier(len(functions))
    outcomes: list = [None] * len(functions)

    def run(index, function):
        barrier.wait()  # start together
        try:
            outcomes[index] = function()
        except Exception as error:
            outcomes[index] = error
        finally:
            connection.close()

    threads = [
        threading.Thread(target=run, args=(index, function))
        for index, function in enumerate(functions)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    return outcomes
