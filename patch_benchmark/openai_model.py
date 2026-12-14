"""Tool-free model collection through the OpenAI Responses API."""

from http.client import HTTPException
import json
import os
import socket
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ENDPOINT = "https://api.openai.com/v1/responses"
MAX_OUTPUT_TOKENS = 2048
MAX_RESPONSE_BYTES = 1024 * 1024


class OpenAIModel:
    provider = "openai-responses"
    version = None
    command = None
    settings = {
        "endpoint": ENDPOINT,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "store": False,
        "tools": [],
    }

    def __init__(self, model, timeout):
        self.model = model
        self.timeout = timeout
        self.api_key = os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise RuntimeError("Set OPENAI_API_KEY to use the OpenAI API collector")

    def request(self, prompt):
        payload = {key: value for key, value in self.settings.items() if key != "endpoint"}
        request = Request(
            ENDPOINT,
            data=json.dumps({**payload, "model": self.model, "input": prompt}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        request.add_unredirected_header("Authorization", f"Bearer {self.api_key}")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                request_id = response.headers.get("x-request-id")
                body = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as error:
            with error:
                return {
                    "status": "model_http_error", "http_status": error.code,
                    "provider_request_id": error.headers.get("x-request-id"),
                }, ""
        except (URLError, OSError, HTTPException) as error:
            reason = getattr(error, "reason", error)
            status = "model_timeout" if isinstance(reason, (TimeoutError, socket.timeout)) else "model_connection_error"
            return {"status": status}, ""

        if len(body) > MAX_RESPONSE_BYTES:
            return {"status": "model_response_too_large", "provider_request_id": request_id}, ""
        try:
            data = json.loads(body)
            output = data["output"]
            item_types = {item["type"] for item in output}
            text_parts = [
                part
                for item in output if item["type"] == "message" and item["role"] == "assistant"
                for part in item["content"]
            ]
            reply = "\n".join(part["text"] for part in text_parts if part["type"] == "output_text")
            metadata = {
                "provider_request_id": request_id,
                "response_id": data["id"],
                "served_model": data["model"],
                "usage": data.get("usage"),
                "response_status": data["status"],
            }
            if data["status"] != "completed":
                status = "model_incomplete" if data["status"] == "incomplete" else "model_error"
                details = data.get("incomplete_details")
                if details:
                    metadata["incomplete_reason"] = details.get("reason")
            elif item_types - {"message", "reasoning"}:
                status = "model_used_tools"
            elif any(part["type"] == "refusal" for part in text_parts):
                status = "model_refusal"
            elif reply.strip():
                status = "ok"
            else:
                status = "model_empty"
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
            return {"status": "model_protocol_error", "provider_request_id": request_id}, ""
        return {"status": status, **metadata}, reply
