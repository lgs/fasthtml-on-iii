"""Exercise the request relay with the actual public SDK input stream."""
import asyncio

from iii import InputStream, StreamClosedError
import pytest
from main import BadRequest, MAX_BODY, request_bytes


def test_sdk_input_stream_preserves_raw_form_and_releases_unused_stream():
    async def check():
        raw = b'email=user%40example.com&password=not-a-real-password'
        reader = InputStream.from_bytes(raw)
        headers = {'content-length': str(len(raw)), 'content-type': 'application/x-www-form-urlencoded'}
        assert await request_bytes({'request_body': reader}, headers, 'POST') == raw
        unused = InputStream.from_bytes(b'ignored')
        assert await request_bytes({'request_body': unused}, {}, 'GET') == b''
        with pytest.raises(StreamClosedError):
            await unused.read_all()

    asyncio.run(check())


def test_sdk_input_stream_enforces_size_and_type():
    async def check():
        headers = {'content-length': '1', 'content-type': 'application/json'}
        with pytest.raises(BadRequest, match='not resolved'):
            await request_bytes({'request_body': {}}, headers, 'POST')
        with pytest.raises(BadRequest, match='too large') as error:
            await request_bytes({'request_body': InputStream.from_bytes(b'x' * (MAX_BODY + 1))}, headers, 'POST')
        assert error.value.status == 413

    asyncio.run(check())
