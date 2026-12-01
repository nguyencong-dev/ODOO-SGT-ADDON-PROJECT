# -*- coding: utf-8 -*-
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from psycopg2.errors import SerializationFailure

from odoo import api, fields
from odoo.modules import module as odoo_module

from ..agents.graph import build_main_extraction_graph
from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from ..services.schema_service import SchemaService
from .budget_service import BudgetService
from .crawler_service import CrawlerService
from .llm_service import LLMService
from .tool_execution_service import ToolExecutionService

_logger = logging.getLogger(__name__)


class ExtractionService:
    """Orchestrates background Extraction Job execution via Main LangGraph Workflow."""

    def __init__(
        self,
        env,
        crawler: Optional[CrawlerService] = None,
        llm_service: Optional[LLMService] = None,
        registry=None,
    ):
        self.env = env
        self._registry = registry or (env.registry if env is not None else None)
        self._crawler_override = crawler
        self._llm_override = llm_service

    @staticmethod
    def _build_budget_service_from_data(cfg: Dict[str, Any], budget_state: Any) -> BudgetService:
        budget_svc = BudgetService.from_config(cfg or {})
        if isinstance(budget_state, dict) and budget_state:
            budget = budget_svc.budget
            budget.crawl_page_count = int(budget_state.get("crawl_page_count", budget.crawl_page_count))
            budget.tool_call_count = int(budget_state.get("tool_call_count", budget.tool_call_count))
            budget.agent_iteration_count = int(budget_state.get("agent_iteration_count", budget.agent_iteration_count))
            budget.research_run_count = int(budget_state.get("research_run_count", budget.research_run_count))
            budget.llm_request_count = int(budget_state.get("llm_request_count", budget.llm_request_count))
            budget.input_tokens = int(budget_state.get("input_tokens", budget.input_tokens))
            budget.output_tokens = int(budget_state.get("output_tokens", budget.output_tokens))
            prior_elapsed = float(budget_state.get("elapsed_seconds") or 0.0)
            budget.started_monotonic = time.monotonic() - max(0.0, prior_elapsed)
        return budget_svc

    def _build_crawler(self, cfg: Dict[str, Any]) -> CrawlerService:
        if self._crawler_override is not None:
            return self._crawler_override
        return CrawlerService(
            connect_timeout=int(cfg.get("http_connect_timeout", 5)),
            read_timeout=int(cfg.get("http_read_timeout", 15)),
            max_response_size_bytes=int(cfg.get("max_response_size_mb", 2)) * 1024 * 1024,
            max_cleaned_content_chars=int(cfg.get("max_cleaned_content_chars", 100000)),
            allow_external_domains=bool(cfg.get("allow_external_domains", False)),
            enable_dynamic_crawling=bool(cfg.get("enable_dynamic_crawling", False)),
        )

    def _build_llm_service(self, cfg: Dict[str, Any], api_key: Optional[str] = None) -> LLMService:
        if self._llm_override is not None:
            return self._llm_override
        resolved_key = (
            api_key
            if api_key is not None
            else self.env["res.config.settings"]._get_ai_crm_api_key()
        )
        return LLMService(
            provider=cfg.get("provider", "openai"),
            model=cfg.get("model", "gpt-4o-mini"),
            api_key=resolved_key,
            base_url=cfg.get("base_url", ""),
            temperature=float(cfg.get("temperature", 0.0)),
            max_output_tokens=int(cfg.get("max_output_tokens", 8000)),
            timeout=int(cfg.get("llm_timeout", 60)),
        )

    def _is_cancel_requested(self, job_id: int) -> bool:
        if odoo_module.current_test or self._registry is None:
            job = self.env["ai.extraction.job"].sudo().browse(job_id)
            return bool(job.exists() and job.cancel_requested)
        with self._registry.cursor() as cr:
            cr.execute("SELECT cancel_requested FROM ai_extraction_job WHERE id = %s", (job_id,))
            row = cr.fetchone()
            return bool(row and row[0])

    def _report_progress(
        self,
        job_id: int,
        state: str,
        progress: int,
        step: str,
        budget_svc: Optional[BudgetService] = None,
    ) -> None:
        safe_progress = max(0, min(99, int(progress)))
        safe_step = (step or "")[:250]
        b = budget_svc.budget if budget_svc else None
        usage_vals = (
            {
                "crawl_page_count": b.crawl_page_count,
                "tool_call_count": b.tool_call_count,
                "agent_iteration_count": b.agent_iteration_count,
                "input_tokens": b.input_tokens,
                "output_tokens": b.output_tokens,
            }
            if b
            else {}
        )
        if odoo_module.current_test or self._registry is None:
            job = self.env["ai.extraction.job"].sudo().browse(job_id)
            if job.exists():
                job.with_context(ai_crm_internal_write=True).write({
                    "state": state,
                    "progress": max(job.progress or 0, safe_progress),
                    "current_step": safe_step,
                    **usage_vals,
                })
            return

        with self._registry.cursor() as cr:
            if b:
                cr.execute(
                    "UPDATE ai_extraction_job "
                    "SET state = %s, progress = GREATEST(progress, %s), current_step = %s, "
                    "crawl_page_count = %s, tool_call_count = %s, agent_iteration_count = %s, "
                    "input_tokens = %s, output_tokens = %s, write_date = (now() AT TIME ZONE 'UTC') "
                    "WHERE id = %s AND state NOT IN ('completed', 'failed', 'cancelled')",
                    (
                        state,
                        safe_progress,
                        safe_step,
                        b.crawl_page_count,
                        b.tool_call_count,
                        b.agent_iteration_count,
                        b.input_tokens,
                        b.output_tokens,
                        job_id,
                    ),
                )
            else:
                cr.execute(
                    "UPDATE ai_extraction_job "
                    "SET state = %s, progress = GREATEST(progress, %s), current_step = %s, "
                    "write_date = (now() AT TIME ZONE 'UTC') "
                    "WHERE id = %s AND state NOT IN ('completed', 'failed', 'cancelled')",
                    (state, safe_progress, safe_step, job_id),
                )
            cr.commit()

    @staticmethod
    def _parse_iso_to_odoo_dt(iso_str: Optional[str]) -> Optional[datetime]:
        if not iso_str:
            return None
        try:
            dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
            return dt
        except Exception:
            return None

    def _persist_pages_sources_tool_calls(
        self,
        env,
        job,
        pages: List[Dict[str, Any]],
        evidence: List[Dict[str, Any]],
        extracted_data: Dict[str, Any],
        tool_logs: List[Dict[str, Any]],
    ) -> None:
        Page = env["ai.extraction.page"].sudo()
        Source = env["ai.extraction.source"].sudo()
        ToolCall = env["ai.extraction.tool.call"].sudo()

        job.sudo().source_ids.unlink()
        job.sudo().page_ids.unlink()

        page_id_map: Dict[int, int] = {}
        for page in pages:
            norm_url = page.get("normalized_url") or page.get("page_url") or ""
            if not norm_url:
                continue
            seq = int(page.get("page_id") or (len(page_id_map) + 1))
            rec = Page.create({
                "job_id": job.id,
                "page_id_seq": seq,
                "page_url": page.get("page_url") or norm_url,
                "normalized_url": norm_url,
                "page_title": page.get("page_title") or norm_url,
                "page_type": page.get("page_type") or "other",
                "cleaned_content": page.get("cleaned_content") or "",
                "metadata": page.get("metadata") or {},
                "structured_data": page.get("structured_data") or [],
                "content_hash": page.get("content_hash") or "",
                "crawl_depth": int(page.get("crawl_depth") or 0),
                "http_status": int(page.get("http_status") or 0),
                "crawl_status": page.get("crawl_status") or "fetched",
                "error_message": page.get("error_message") or "",
            })
            page_id_map[seq] = rec.id

        for ev in evidence:
            field_key = ev.get("field_key")
            if not field_key:
                continue
            page_seq = ev.get("page_id")
            Source.create({
                "job_id": job.id,
                "page_id": page_id_map.get(int(page_seq)) if page_seq is not None else False,
                "field_key": field_key,
                "source_url": ev.get("source_url") or "",
                "extracted_value": extracted_data.get(field_key),
                "evidence": ev.get("quote") or "",
                "verification_status": ev.get("verification_status") or "unverified",
            })

        for log in tool_logs:
            ToolCall.create({
                "job_id": job.id,
                "tool_name": log.get("tool_name") or "unknown",
                "arguments": log.get("arguments") or {},
                "result_summary": log.get("result_summary") or "",
                "iteration": int(log.get("iteration") or 1),
                "execution_duration": float(log.get("execution_duration") or 0.0),
                "status": log.get("status") or "success",
                "error_message": log.get("error_message") or "",
                "started_at": self._parse_iso_to_odoo_dt(log.get("started_at")),
                "completed_at": self._parse_iso_to_odoo_dt(log.get("completed_at")),
            })

    @staticmethod
    def _serialize_budget_state(budget_svc: BudgetService) -> Dict[str, Any]:
        snap = budget_svc.budget.to_dict()
        snap["elapsed_seconds"] = round(budget_svc.elapsed_seconds(), 3)
        return snap

    def _run_graph_core(
        self,
        job_id: int,
        website_url: str,
        template_snapshot: Dict[str, Any],
        cfg: Dict[str, Any],
        budget_svc: BudgetService,
        api_key: Optional[str] = None,
    ) -> tuple[Dict[str, Any], List[Dict[str, Any]]]:
        crawler = self._build_crawler(cfg)
        llm_service = self._build_llm_service(cfg, api_key=api_key)
        cancel_check = lambda: self._is_cancel_requested(job_id)
        progress_cb = lambda st, pct, msg: self._report_progress(
            job_id, st, pct, msg, budget_svc=budget_svc
        )

        if cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled before start.")

        executor = ToolExecutionService(
            crawler=crawler,
            budget_service=budget_svc,
            cancel_check=cancel_check,
        )
        fields_spec = (template_snapshot or {}).get("fields") or []
        schema = SchemaService.generate_json_schema(fields_spec)

        initial_state = {
            "job_id": job_id,
            "website_url": website_url,
            "template_snapshot": template_snapshot,
            "extraction_schema": schema,
            "enable_research_agent": bool(cfg.get("enable_research_agent", True)),
            "initial_crawl_pages": int(cfg.get("initial_crawl_pages", 3)),
            "max_crawl_depth": int(cfg.get("max_crawl_depth", 2)),
        }

        graph = build_main_extraction_graph(
            crawler=crawler,
            llm_service=llm_service,
            budget_service=budget_svc,
            tool_executor=executor,
            max_cleaned_content_chars=int(cfg.get("max_cleaned_content_chars", 100000)),
            cancel_check=cancel_check,
            progress_callback=progress_cb,
        )

        recursion_limit = max(25, (int(cfg.get("max_research_runs", 2)) + 2) * 10)
        try:
            final_state = graph.invoke(initial_state, config={"recursion_limit": recursion_limit})
            if final_state.get("url_valid") is False:
                err_list = final_state.get("errors") or []
                first_err = err_list[0] if err_list else {}
                raise AICRMError(
                    first_err.get("error_code") or ErrorCode.INVALID_URL,
                    first_err.get("user_message") or "Invalid or blocked website URL.",
                    first_err.get("technical_detail") or "",
                    retryable=bool(first_err.get("retryable", False)),
                )
            if cancel_check():
                raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
            return final_state, executor.execution_logs
        except AICRMError:
            raise
        except Exception as exc:
            _logger.exception("Unexpected failure executing Extraction Job %s", job_id)
            raise AICRMError(
                ErrorCode.EXTRACTION_FAILED,
                "Unexpected internal error occurred during extraction.",
                str(exc),
                retryable=False,
            ) from exc

    def _save_success(
        self,
        env,
        job,
        final_state: Dict[str, Any],
        tool_logs: List[Dict[str, Any]],
        budget_svc: BudgetService,
    ) -> None:
        extracted_data = final_state.get("extracted_data") or {}
        evidence = final_state.get("evidence") or []
        pages = final_state.get("collected_pages") or []
        validation_result = final_state.get("validation_result") or {}
        missing_fields = final_state.get("missing_fields") or []
        dup_result = job._compute_duplicate_result(extracted_data)

        self._persist_pages_sources_tool_calls(
            env=env,
            job=job,
            pages=pages,
            evidence=evidence,
            extracted_data=extracted_data,
            tool_logs=tool_logs,
        )

        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "progress": 100,
            "current_step": "Ready for Human Review",
            "normalized_domain": final_state.get("normalized_domain") or job.normalized_domain,
            "extracted_data": extracted_data,
            "reviewed_data": extracted_data,
            "validation_result": validation_result,
            "duplicate_result": dup_result,
            "missing_fields": missing_fields,
            "crawl_page_count": budget_svc.budget.crawl_page_count,
            "tool_call_count": budget_svc.budget.tool_call_count,
            "agent_iteration_count": budget_svc.budget.agent_iteration_count,
            "input_tokens": budget_svc.budget.input_tokens,
            "output_tokens": budget_svc.budget.output_tokens,
            "stop_reason": final_state.get("stop_reason") or "completed",
            "budget_state": self._serialize_budget_state(budget_svc),
            "extraction_finished_at": fields.Datetime.now(),
        })
        _logger.info(
            "Extraction Job %s (%s) finished -> reviewing (pages=%d, tools=%d, in_tok=%d, out_tok=%d, reason=%s)",
            job.name,
            job.id,
            budget_svc.budget.crawl_page_count,
            budget_svc.budget.tool_call_count,
            budget_svc.budget.input_tokens,
            budget_svc.budget.output_tokens,
            final_state.get("stop_reason") or "completed",
        )

    def _save_error(
        self,
        env,
        job,
        budget_svc: BudgetService,
        tool_logs: List[Dict[str, Any]],
        exc: AICRMError,
    ) -> None:
        if tool_logs:
            self._persist_pages_sources_tool_calls(
                env=env,
                job=job,
                pages=[],
                evidence=[],
                extracted_data={},
                tool_logs=tool_logs,
            )

        base_usage = {
            "crawl_page_count": budget_svc.budget.crawl_page_count,
            "tool_call_count": budget_svc.budget.tool_call_count,
            "agent_iteration_count": budget_svc.budget.agent_iteration_count,
            "input_tokens": budget_svc.budget.input_tokens,
            "output_tokens": budget_svc.budget.output_tokens,
            "budget_state": self._serialize_budget_state(budget_svc),
            "stop_reason": exc.error_code,
        }

        if exc.error_code == ErrorCode.JOB_CANCELLED.value:
            job.with_context(ai_crm_internal_write=True).write({
                **base_usage,
                "state": "cancelled",
                "current_step": "Cancelled by user",
                "error_code": exc.error_code,
                "error_message": exc.user_message,
                "retryable": False,
                "completed_at": fields.Datetime.now(),
            })
            return

        cfg = job.configuration_snapshot or {}
        max_retries = int(cfg.get("max_retry_attempts", 2))
        if exc.retryable and job.retry_count < max_retries:
            backoff_sec = min(60, 5 * (2 ** job.retry_count))
            retry_at = fields.Datetime.now() + timedelta(seconds=backoff_sec)
            job.with_context(ai_crm_internal_write=True).write({
                **base_usage,
                "state": "pending",
                "retry_count": job.retry_count + 1,
                "next_retry_at": retry_at,
                "current_step": f"Scheduled automatic retry #{job.retry_count + 1} in {backoff_sec}s",
                "error_code": exc.error_code,
                "error_message": exc.user_message,
                "retryable": True,
            })
            job._trigger_background_queue(at=retry_at)
            return

        _logger.warning(
            "Extraction Job %s failed [%s]: %s",
            job.id,
            exc.error_code,
            exc.technical_detail,
        )
        job.with_context(ai_crm_internal_write=True).write({
            **base_usage,
            "state": "failed",
            "current_step": f"Failed: {exc.error_code}",
            "error_code": exc.error_code,
            "error_message": exc.user_message,
            "retryable": bool(exc.retryable),
            "completed_at": fields.Datetime.now(),
        })

    def execute_job(self, job) -> None:
        """Single-transaction job execution (used inside unit tests)."""
        job.ensure_one()
        job._check_job_access(require_write=True)

        cfg = job.configuration_snapshot or {}
        budget_svc = self._build_budget_service_from_data(cfg, job.budget_state)
        tool_logs: List[Dict[str, Any]] = []
        try:
            final_state, tool_logs = self._run_graph_core(
                job_id=job.id,
                website_url=job.website_url,
                template_snapshot=job.template_snapshot or {},
                cfg=cfg,
                budget_svc=budget_svc,
            )
            self._save_success(self.env, job, final_state, tool_logs, budget_svc)
        except AICRMError as exc:
            self._save_error(self.env, job, budget_svc, tool_logs, exc)

    @classmethod
    def execute_job_isolated(
        cls,
        registry,
        job_id: int,
        req_uid: int,
        comp_id: int,
        crawler: Optional[CrawlerService] = None,
        llm_service: Optional[LLMService] = None,
    ) -> None:
        """Production background runner keeping Graph execution outside REPEATABLE READ snapshots."""
        ctx = {"allowed_company_ids": [comp_id] if comp_id else []}

        # Phase 1: Short read transaction (immediately closed before LangGraph starts)
        with registry.cursor() as read_cr:
            read_env = api.Environment(read_cr, req_uid, ctx)
            job = read_env["ai.extraction.job"].browse(job_id)
            job._check_job_access(require_write=True)
            cfg = dict(job.configuration_snapshot or {})
            template_snapshot = dict(job.template_snapshot or {})
            website_url = job.website_url
            budget_state = dict(job.budget_state) if isinstance(job.budget_state, dict) else {}
            api_key = read_env["res.config.settings"]._get_ai_crm_api_key()
            read_cr.rollback()

        svc = cls(env=None, crawler=crawler, llm_service=llm_service, registry=registry)
        budget_svc = cls._build_budget_service_from_data(cfg, budget_state)
        tool_logs: List[Dict[str, Any]] = []
        outcome_exc: Optional[AICRMError] = None
        final_state: Optional[Dict[str, Any]] = None

        # Phase 2: Pure Python LangGraph run with isolated short progress/cancel cursors
        try:
            final_state, tool_logs = svc._run_graph_core(
                job_id=job_id,
                website_url=website_url,
                template_snapshot=template_snapshot,
                cfg=cfg,
                budget_svc=budget_svc,
                api_key=api_key,
            )
        except AICRMError as exc:
            outcome_exc = exc

        # Phase 3: Fresh save transaction started strictly AFTER all _report_progress commits
        for attempt in range(3):
            try:
                with registry.cursor() as save_cr:
                    save_env = api.Environment(save_cr, req_uid, ctx)
                    save_job = save_env["ai.extraction.job"].browse(job_id)
                    if outcome_exc is None and final_state is not None:
                        svc._save_success(save_env, save_job, final_state, tool_logs, budget_svc)
                    else:
                        svc._save_error(
                            save_env,
                            save_job,
                            budget_svc,
                            tool_logs,
                            outcome_exc or AICRMError(ErrorCode.EXTRACTION_FAILED, "Extraction failed."),
                        )
                    save_cr.commit()
                    return
            except SerializationFailure:
                _logger.info("Serialization retry %d saving Extraction Job %s", attempt + 1, job_id)
                continue
            except Exception as save_exc:
                _logger.exception("Critical error persisting result for Extraction Job %s", job_id)
                outcome_exc = AICRMError(
                    ErrorCode.EXTRACTION_FAILED,
                    "Unexpected error saving extraction outcome.",
                    str(save_exc),
                    retryable=False,
                )
                break

        # Ultimate safeguard: never leave job stranded in running state
        try:
            with registry.cursor() as fb_cr:
                fb_cr.execute(
                    "UPDATE ai_extraction_job "
                    "SET state = 'failed', current_step = %s, error_code = %s, "
                    "error_message = %s, completed_at = (now() AT TIME ZONE 'UTC') "
                    "WHERE id = %s AND state IN ('crawling', 'extracting', 'researching', 'validating')",
                    (
                        "Failed: Worker persistence error",
                        outcome_exc.error_code if outcome_exc else ErrorCode.EXTRACTION_FAILED.value,
                        outcome_exc.user_message if outcome_exc else "Background execution failed.",
                        job_id,
                    ),
                )
                fb_cr.commit()
        except Exception:
            _logger.exception("Failed fallback error update for Extraction Job %s", job_id)
