# -*- coding: utf-8 -*-
import logging
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import AIMessage, BaseMessage
from langchain_openai import ChatOpenAI

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode

_logger = logging.getLogger(__name__)


class LLMService:
    """Wrapper around LangChain OpenAI client with strict timeout, error mapping, and token tracking."""

    def __init__(
        self,
        provider: str = "openai",
        model: str = "gpt-4o-mini",
        api_key: str = "",
        base_url: str = "",
        temperature: float = 0.0,
        max_output_tokens: int = 8000,
        timeout: int = 60,
        client: Optional[Any] = None,
    ):
        self.provider = provider or "openai"
        self.model = model or "gpt-4o-mini"
        self._api_key = (api_key or "").strip()
        self.base_url = (base_url or "").strip()
        self.temperature = float(temperature)
        self.max_output_tokens = int(max_output_tokens)
        self.timeout = int(timeout)
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if self.provider != "openai":
            raise AICRMError(
                ErrorCode.AI_CONFIGURATION_ERROR,
                f"Unsupported AI provider '{self.provider}'.",
            )
        if not self._api_key:
            raise AICRMError(
                ErrorCode.AI_CONFIGURATION_ERROR,
                "OpenAI API Key is not configured. Please ask an Administrator to set it in 'Set / Replace API Key' under AI Settings.",
            )
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "api_key": self._api_key,
            "temperature": self.temperature,
            "max_tokens": self.max_output_tokens,
            "timeout": self.timeout,
            "max_retries": 0,  # retries handled explicitly with budget tracking
        }
        if self.base_url:
            kwargs["openai_api_base"] = self.base_url
        self._client = ChatOpenAI(**kwargs)
        return self._client

    @staticmethod
    def _extract_token_usage(message: Any) -> Tuple[int, int]:
        if message is None:
            return 0, 0
        usage = getattr(message, "usage_metadata", None) or {}
        if isinstance(usage, dict) and ("input_tokens" in usage or "output_tokens" in usage):
            return int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
        resp_meta = getattr(message, "response_metadata", None) or {}
        token_usage = resp_meta.get("token_usage") or {}
        return (
            int(token_usage.get("prompt_tokens") or 0),
            int(token_usage.get("completion_tokens") or 0),
        )

    @staticmethod
    def _map_provider_exception(exc: Exception) -> AICRMError:
        msg = str(exc)
        lower = msg.lower()
        if "rate limit" in lower or "429" in lower:
            return AICRMError(
                ErrorCode.LLM_RATE_LIMIT,
                "LLM provider rate limit reached. Please retry shortly.",
                msg,
                retryable=True,
            )
        if "timeout" in lower or "timed out" in lower:
            return AICRMError(
                ErrorCode.LLM_API_ERROR,
                "LLM request timed out.",
                msg,
                retryable=True,
            )
        if "401" in lower or "authentication" in lower or "invalid_api_key" in lower:
            return AICRMError(
                ErrorCode.AI_CONFIGURATION_ERROR,
                "LLM authentication failed. Check AI Settings.",
                "Authentication error from LLM provider",
                retryable=False,
            )
        return AICRMError(
            ErrorCode.LLM_API_ERROR,
            "LLM provider returned an error while processing the request.",
            msg,
            retryable=True,
        )

    def extract_structured(
        self,
        messages: List[Dict[str, str]],
        json_schema: Dict[str, Any],
    ) -> Tuple[Dict[str, Any], int, int]:
        """Run structured output extraction returning (parsed_dict, input_tokens, output_tokens)."""
        client = self._get_client()
        schema_payload = {
            "title": "ExtractionOutput",
            "description": "Structured company extraction output with evidence and conflicts.",
            **json_schema,
        }
        try:
            structured_llm = client.with_structured_output(
                schema_payload,
                method="json_schema",
                strict=True,
                include_raw=True,
            )
            result = structured_llm.invoke(messages)
        except AICRMError:
            raise
        except Exception as exc:
            raise self._map_provider_exception(exc) from exc

        if isinstance(result, dict) and "parsed" in result:
            raw_msg = result.get("raw")
            parsed = result.get("parsed")
            parsing_error = result.get("parsing_error")
            in_tok, out_tok = self._extract_token_usage(raw_msg)
            if parsing_error or not isinstance(parsed, dict):
                raise AICRMError(
                    ErrorCode.INVALID_STRUCTURED_OUTPUT,
                    "AI returned invalid structured output.",
                    str(parsing_error or "Parsed output is empty or not a dict"),
                    retryable=False,
                )
            return parsed, in_tok, out_tok

        if isinstance(result, dict):
            return result, 0, 0

        raise AICRMError(
            ErrorCode.INVALID_STRUCTURED_OUTPUT,
            "AI returned an unexpected structured output format.",
            f"Unexpected type: {type(result).__name__}",
            retryable=False,
        )

    def invoke_with_tools(
        self,
        messages: List[BaseMessage | Dict[str, Any]],
        tools: List[Any],
    ) -> Tuple[AIMessage, int, int]:
        """Invoke LLM bound to approved tools returning (AIMessage, input_tokens, output_tokens)."""
        client = self._get_client()
        try:
            bound_llm = client.bind_tools(tools)
            response = bound_llm.invoke(messages)
        except AICRMError:
            raise
        except Exception as exc:
            raise self._map_provider_exception(exc) from exc

        in_tok, out_tok = self._extract_token_usage(response)
        return response, in_tok, out_tok
