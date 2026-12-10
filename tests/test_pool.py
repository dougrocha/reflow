from concurrent.futures import ThreadPoolExecutor

from reflow.pool import submit_runs


def test_results_come_back_in_the_order_of_the_calls_whatever_the_submission_order():
    def run(n):
        return n * n

    with ThreadPoolExecutor(max_workers=1) as pool:
        got = list(submit_runs(pool, run, [(1,), (2,), (3,)], order=[2, 0, 1]))
    assert got == [1, 4, 9]
