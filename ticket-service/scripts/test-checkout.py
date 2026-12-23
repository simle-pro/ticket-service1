"""Exercise both public origins with one temporary demo buyer. Release the ticket afterwards."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import uuid


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--port", type=int, default=18187, help="local proxy with Caddyfile.nginx")
    args.add_argument("--live", action="store_true", help="use the two HTTPS sites")
    opts = args.parse_args()

    def call(site, path, token=None, body=None, expected=(200,)):
        host = f"student{site}.softclub.tj"
        url = f"https://{host}" if opts.live else f"http://127.0.0.1:{opts.port}"
        headers = {"Host": host, "Content-Type": "application/json", "User-Agent": "Parter-Checkout-Test/1.0"}
        if token:
            headers["Authorization"] = "Bearer " + token
        req = Request(url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            r = urlopen(req, timeout=25)
        except HTTPError as e:
            r = e
        with r:
            assert r.status in expected, (site, req.get_method(), path, r.status)
            if r.status < 300 and (path in ("/api/bookings", "/api/me/bookings") or
                                   (req.get_method() == "GET" and path.startswith("/api/bookings/"))):
                assert re.fullmatch(r"[0-9]{13}", r.headers.get("X-Server-Time-Ms", "")), (site, "server clock")
            return json.load(r) if r.status < 300 else r.status

    token = call(7, "/api/auth/guest", body={}, expected=(201,))["token"]
    wallet = call(7, "/api/wallet", token)
    assert wallet["is_demo"] is True and wallet["currency"] == "TJS"
    start = wallet["balance"]
    add = {"amount": 125, "request_id": str(uuid.uuid4())}
    for _ in range(2):
        assert call(7, "/api/wallet/top-up", token, add)["balance"] == start + 125
    print("Demo card and duplicate top-up OK")
    call(8, "/seats", expected=(404,))
    call(8, "/api/admin/overview", token, expected=(404,))
    call(7, "/internal/bookings", expected=(404,))
    seats = call(7, "/seats?film_id=4")
    free = [x["id"] for x in reversed(seats) if x["status"] == "free"]
    assert len(free) >= 2, "Two free seats are required to test changing a selection"
    seat, target = free[:2]
    result = call(7, "/api/race", token, {}, expected=(200, 429))
    if result == 429:
        time.sleep(11)
        result = call(7, "/api/race", token, {})
    print("Race", result)
    assert (result["attempts"], result["reserved"], result["paid"], result["conflicts"], result["errors"]) == (300, 1, 1, 299, 0)
    assert call(7, "/api/wallet", token)["balance"] == start + 125
    data = {"seat_id": seat, "film_id": 4}
    booking = call(7, "/api/bookings", token, data, expected=(201,))
    base = "/api/bookings/" + booking["id"]
    try:
        source = call(7, base, token)
        created, deadline = (datetime.fromisoformat(source[field].replace("Z", "+00:00"))
                             for field in ("created_at", "expires_at"))
        assert (deadline - created).total_seconds() == 600
        old = base
        changed = call(7, "/api/bookings", token, {"seat_id": target, "film_id": 4, "replace_id": booking["id"]}, (201,))
        base = "/api/bookings/" + changed["id"]
        assert changed["expires_at"] == booking["expires_at"] and changed["payment_code"] != booking["payment_code"]
        previous = call(7, old, token)
        assert previous["status"] == "cancelled" and not previous.get("payment_code")
        call(7, base + "/release", token, {})
        assert call(7, base, token)["status"] == "cancelled"
        print("600-second hold, atomic move without extending, old code retired, release OK")
        booking = call(7, "/api/bookings", token, data, expected=(201,))
        base = "/api/bookings/" + booking["id"]
        code = booking["payment_code"]
        assert re.fullmatch("[0-9]{10}", code)
        call(7, "/api/bookings", token, data, expected=(409,))
        call(7, base + "/pay", token, {}, expected=(404,))
        handoff = call(7, base + "/handoff", token, {})
        scoped = call(8, "/api/auth/exchange", body=handoff)["token"]
        call(8, "/api/auth/exchange", body=handoff, expected=(401,))
        assert "payment_code" not in call(8, base, scoped)
        assert call(8, "/api/wallet", scoped)["last4"] == wallet["last4"]
        wrong = str((int(code[0]) + 1) % 10) + code[1:]
        call(8, base + "/pay", scoped, {"code": wrong}, expected=(403,))
        assert call(8, "/api/wallet", scoped)["balance"] == start + 125
        print("One-time exchange, ownership, seat conflict and wrong code OK")
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda _: call(8, base + "/pay", scoped, {"code": code}, (202, 409)), range(3)))
        for _ in range(20):
            ticket = call(8, base, scoped)
            if ticket["receipt"]:
                break
            time.sleep(0.5)
        assert ticket["status"] == "paid"
        call(7, base + "/release", token, {}, expected=(409,))
        receipt = ticket["receipt"]
        assert receipt["amount"] == wallet["amount"] and receipt["last4"] == wallet["last4"]
        assert call(7, base, token)["receipt"] == receipt
        assert "payment_code" not in call(7, base, token)
        assert call(7, "/api/me/bookings", token)["bookings"][0]["status"] == "paid"
        assert call(7, "/api/wallet", token)["balance"] == start + 125 - receipt["amount"]
        print("One debit for three concurrent attempts and persistent receipt on both hosts OK")
    finally:
        if call(7, base, token)["status"] in ("held", "paid"):
            call(7, base + "/cancel", token, {})
    assert call(7, "/api/wallet", token)["balance"] == start + 125
    print("Demo refund and cancellation OK")


if __name__ == "__main__":
    main()
