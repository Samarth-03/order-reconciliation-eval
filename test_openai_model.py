import io
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from patch_benchmark.openai_model import ENDPOINT, MAX_OUTPUT_TOKENS, OpenAIModel


class OpenAICollectorTests(unittest.TestCase):
    def setUp(self):
        override = patch.dict("os.environ", {"OPENAI_API_KEY": "unit-test-key"})
        self.addCleanup(override.stop)
        override.start()
        self.model = OpenAIModel("synthetic-test-model-id", 180)

    def mock_response(self, data):
        response = MagicMock()
        stream = response.__enter__.return_value
        stream.headers = {"x-request-id": "unit-test-request"}
        stream.read.return_value = json.dumps(data).encode("utf-8")
        return response

    def test_extracts_message_and_preserves_model_provenance(self):
        response = self.mock_response({
            "id": "unit-test-response",
            "model": "synthetic-test-snapshot-id",
            "status": "completed",
            "usage": {"input_tokens": 30, "output_tokens": 14},
            "output": [
                {"type": "reasoning"},
                {"type": "message", "role": "assistant",
                 "content": [{"type": "output_text", "text": "example diff text"}]},
            ],
        })
        with patch("patch_benchmark.openai_model.urlopen", return_value=response) as urlopen:
            metadata, text = self.model.request("synthetic public prompt")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, ENDPOINT)
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 180)
        self.assertEqual(json.loads(request.data), {
            "model": self.model.model, "input": "synthetic public prompt",
            "store": False, "tools": [], "max_output_tokens": MAX_OUTPUT_TOKENS,
        })
        self.assertEqual(metadata["status"], "ok")
        self.assertEqual(metadata["served_model"], "synthetic-test-snapshot-id")
        self.assertEqual(metadata["provider_request_id"], "unit-test-request")
        self.assertEqual(metadata["usage"]["output_tokens"], 14)
        self.assertEqual(text, "example diff text")

    def test_incomplete_response_preserves_partial_text_without_scoring(self):
        response = self.mock_response({
            "id": "unit-test-response", "model": "synthetic-test-snapshot-id",
            "status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
            "output": [{"type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": "partial"}]}],
        })
        with patch("patch_benchmark.openai_model.urlopen", return_value=response):
            metadata, text = self.model.request("synthetic public prompt")
        self.assertEqual(metadata["status"], "model_incomplete")
        self.assertEqual(metadata["incomplete_reason"], "max_output_tokens")
        self.assertEqual(text, "partial")

    def test_provider_errors_are_distinct_from_invalid_patches(self):
        error = HTTPError(ENDPOINT, 401, "Unauthorized", {"x-request-id": "unit-test"}, io.BytesIO())
        conditions = (
            (error, "model_http_error"),
            (URLError(TimeoutError()), "model_timeout"),
            (URLError("offline"), "model_connection_error"),
        )
        for failure, expected in conditions:
            with self.subTest(status=expected):
                with patch("patch_benchmark.openai_model.urlopen", side_effect=failure):
                    metadata, reply = self.model.request("synthetic public prompt")
                self.assertEqual((metadata["status"], reply), (expected, ""))


if __name__ == "__main__":
    unittest.main()
