import logging
from collections import Counter

from gevent import spawn
from gevent.event import Event
from locust import HttpUser, events, task
from locust.exception import StopUser
from locust.runners import LocalRunner

USERS = 500
EXPECTED = Counter({201: 1, 409: USERS - 1})
log = logging.getLogger(__name__)
ready = Event()
arrivals = 0
responses: Counter[int] = Counter()


@events.init_command_line_parser.add_listener
def add_options(parser, **kwargs):
    parser.add_argument("--seat-id", type=int, default=1, help="Free seat to reserve")


@events.test_start.add_listener
def prepare(environment, **kwargs):
    global arrivals
    arrivals = 0
    responses.clear()
    ready.clear()
    options = environment.parsed_options
    if (
        not isinstance(environment.runner, LocalRunner)
        or not options.headless
        or options.num_users != USERS
        or options.seat_id < 1
    ):
        log.error("Use a single process with --headless -u %d and a positive --seat-id", USERS)
        environment.process_exit_code = 2
        spawn(environment.runner.quit)


class SeatBuyer(HttpUser):
    @task
    def reserve_once(self):
        global arrivals
        if self.environment.process_exit_code:
            raise StopUser()

        arrivals += 1
        if arrivals == USERS:
            ready.set()
        if not ready.wait(timeout=20):
            self.environment.process_exit_code = 2
            spawn(self.environment.runner.quit)
            raise StopUser()

        with self.client.post(
            "/bookings",
            json={"seat_id": self.environment.parsed_options.seat_id},
            timeout=(10, 20),
            allow_redirects=False,
            catch_response=True,
        ) as response:
            status = response.status_code
            if status in EXPECTED:
                response.success()
            else:
                response.failure(str(response.error or f"Unexpected HTTP {status}"))

        responses[status] += 1
        if responses.total() == USERS:
            spawn(self.environment.runner.quit)
        raise StopUser()


@events.quitting.add_listener
def verify(environment, **kwargs):
    log.info("Reservation results: %s", dict(sorted(responses.items())))
    if arrivals != USERS or responses != EXPECTED:
        log.error("Expected exactly %d participants, one 201 and %d conflicts", USERS, USERS - 1)
        environment.process_exit_code = 1
