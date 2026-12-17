from unittest.mock import Mock, patch

from pyscraper.regmem.wales.process import REQUEST_TIMEOUT, get_current_ms_ids


def test_senedd_register_index_request_has_a_timeout():
    response = Mock()
    response.content = b"<html></html>"
    with patch(
        "pyscraper.regmem.wales.process.requests.get", return_value=response
    ) as get:
        assert get_current_ms_ids() == []

    get.assert_called_once()
    assert get.call_args.kwargs["timeout"] == REQUEST_TIMEOUT
