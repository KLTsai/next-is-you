import asyncio

import pytest

from line_http_support import FakeResponse
from next_is_you.line_messaging import WorkersLineFriendshipClient


@pytest.mark.parametrize(
    ("status", "payload", "expected"),
    [
        (200, {"friendFlag": True}, True),
        (200, {"friendFlag": False}, False),
        (200, {}, None),
        (401, {"message": "invalid token"}, None),
    ],
)
def test_friendship_check_uses_transient_profile_scope_token(status, payload, expected):
    async def scenario():
        requests = []

        async def fake_fetch(url, options):
            requests.append((url, options))
            return FakeResponse(payload, status=status)

        token = "transient-profile-scope-user-token"
        result = await WorkersLineFriendshipClient(fake_fetch).check_friendship(token)

        assert result.is_friend is expected
        assert requests == [
            (
                "https://api.line.me/friendship/v1/status",
                {"method": "GET", "headers": {"Authorization": f"Bearer {token}"}},
            )
        ]
        assert token not in repr(result)

    asyncio.run(scenario())
