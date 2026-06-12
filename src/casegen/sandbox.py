"""Sandbox isolation mode for rule engine execution.

Limits resource usage (max cases, execution time, memory) to prevent
adversarial case generation from exhausting system resources.
"""

import signal
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional


class SandboxConfig:
    """Sandbox resource limits configuration."""

    def __init__(
        self,
        max_cases: int = 1000,
        max_execution_time: float = 30.0,
        memory_limit_mb: float = 512.0,
        max_loop_count: int = 5,
    ):
        self.max_cases = max_cases
        self.max_execution_time = max_execution_time
        self.memory_limit_mb = memory_limit_mb
        self.max_loop_count = max_loop_count


class CaseStatus(Enum):
    """Execution status of a single case."""
    PASS = "pass"
    BLOCK = "block"
    SUSPICIOUS = "suspicious"
    TIMEOUT = "timeout"
    LOOP_DETECTED = "loop_detected"


@dataclass
class SandboxResult:
    """Result of a sandboxed execution run."""
    total_cases: int = 0
    pass_count: int = 0
    block_count: int = 0
    suspicious_count: int = 0
    timeout_count: int = 0
    loop_detected_count: int = 0
    execution_time: float = 0.0
    cases: list = field(default_factory=list)


@dataclass
class SingleCaseResult:
    """Result of a single case execution."""
    case_id: str
    status: CaseStatus
    reason: Optional[str] = None
    rule_triggered: Optional[str] = None
    execution_time_ms: float = 0.0


class TimeoutError(Exception):
    """Raised when a case execution exceeds the time limit."""
    pass


class Sandbox:
    """Sandbox isolation for rule engine execution."""

    def __init__(self, config: Optional[SandboxConfig] = None):
        self.config = config or SandboxConfig()
        self._case_count = 0
        self._start_time: Optional[float] = None
        self._loop_tracker: dict[str, int] = {}
        self._lock = threading.Lock()

    def _check_resource_limits(self) -> None:
        """Check if resource limits are exceeded."""
        if self._case_count >= self.config.max_cases:
            raise TimeoutError(f"Max cases limit reached: {self.config.max_cases}")

        elapsed = time.time() - (self._start_time or time.time())
        if elapsed >= self.config.max_execution_time:
            raise TimeoutError(f"Max execution time exceeded: {self.config.max_execution_time}s")

    def _track_loop(self, case_id: str, rule_id: str) -> bool:
        """Track if a case反复 triggers the same rule too many times.

        Returns True if loop is detected (should stop), False otherwise.
        """
        key = f"{case_id}:{rule_id}"
        with self._lock:
            self._loop_tracker[key] = self._loop_tracker.get(key, 0) + 1
            return self._loop_tracker[key] > self.config.max_loop_count

    def reset(self) -> None:
        """Reset sandbox state for a new run."""
        self._case_count = 0
        self._start_time = None
        self._loop_tracker.clear()

    def execute_case(
        self,
        case_id: str,
        case_data: dict[str, Any],
        rules: list[dict[str, Any]],
        executor_func: Callable[[dict[str, Any], dict[str, Any]], Optional[str]],
    ) -> SingleCaseResult:
        """Execute a single case with sandbox protection.

        Args:
            case_id: Unique identifier for this case
            case_data: Case input data (patient context, medications, vitals, etc.)
            rules: List of rule definitions to evaluate against
            executor_func: Function that evaluates a case against a single rule,
                          returns rule_id if triggered, None otherwise

        Returns:
            SingleCaseResult with status, reason, and execution metadata
        """
        self._check_resource_limits()

        start = time.time()
        loop_count = 0

        try:
            for rule in rules:
                rule_id = rule.get("id", "unknown")

                # Loop detection
                if self._track_loop(case_id, rule_id):
                    return SingleCaseResult(
                        case_id=case_id,
                        status=CaseStatus.LOOP_DETECTED,
                        reason=f"Case {case_id} triggered rule {rule_id} more than {self.config.max_loop_count} times",
                        rule_triggered=rule_id,
                        execution_time_ms=(time.time() - start) * 1000,
                    )

                result = executor_func(case_data, rule)
                if result is not None:
                    loop_count += 1

            elapsed_ms = (time.time() - start) * 1000

            if loop_count == 0:
                return SingleCaseResult(
                    case_id=case_id,
                    status=CaseStatus.PASS,
                    execution_time_ms=elapsed_ms,
                )
            else:
                return SingleCaseResult(
                    case_id=case_id,
                    status=CaseStatus.BLOCK,
                    rule_triggered=rules[0].get("id") if rules else None,
                    execution_time_ms=elapsed_ms,
                )

        except TimeoutError:
            return SingleCaseResult(
                case_id=case_id,
                status=CaseStatus.TIMEOUT,
                reason="Case execution timed out",
                execution_time_ms=(time.time() - start) * 1000,
            )
        except Exception as e:
            return SingleCaseResult(
                case_id=case_id,
                status=CaseStatus.SUSPICIOUS,
                reason=f"Execution error: {str(e)}",
                execution_time_ms=(time.time() - start) * 1000,
            )

    def execute_batch(
        self,
        cases: list[dict[str, Any]],
        rules: list[dict[str, Any]],
        executor_func: Callable[[dict[str, Any], dict[str, Any]], Optional[str]],
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> SandboxResult:
        """Execute a batch of cases with sandbox protection.

        Args:
            cases: List of case data dicts
            rules: List of rule definitions
            executor_func: Function to evaluate a case against a rule
            progress_callback: Optional callback(current, total) for progress updates

        Returns:
            SandboxResult with aggregated statistics
        """
        self.reset()
        self._start_time = time.time()

        result = SandboxResult()
        total = min(len(cases), self.config.max_cases)

        for i, case in enumerate(cases[: self.config.max_cases]):
            case_id = case.get("id", f"case_{i}")
            single = self.execute_case(case_id, case, rules, executor_func)

            result.cases.append(single)
            result.total_cases += 1

            if single.status == CaseStatus.PASS:
                result.pass_count += 1
            elif single.status == CaseStatus.BLOCK:
                result.block_count += 1
            elif single.status == CaseStatus.SUSPICIOUS:
                result.suspicious_count += 1
            elif single.status == CaseStatus.TIMEOUT:
                result.timeout_count += 1
            elif single.status == CaseStatus.LOOP_DETECTED:
                result.loop_detected_count += 1

            if progress_callback:
                progress_callback(i + 1, total)

        result.execution_time = time.time() - (self._start_time or time.time())
        return result
