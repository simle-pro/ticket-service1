import secrets


def token_ok(expected: str, received: str | None) -> bool:
    """X-Team-Token check. An empty configured token never matches (misconfiguration must not open the door)."""
    if not expected or not received:
        return False
    return secrets.compare_digest(expected.encode(), received.encode())
