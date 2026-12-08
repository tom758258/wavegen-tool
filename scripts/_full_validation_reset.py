"""Reset orchestration for the confirmed Real Live Full runner."""

from wavegen_tool_core import visa
from wavegen_tool_core.errors import WaveformParameterError, WaveformVerificationError, WavegenError
from wavegen_tool_core.identity import SUPPORT_POLICY_MODE_VALIDATION


def reset_for_live_full_validation(
    resource: str,
    backend: str | None,
    expected_model_id: str,
    evidence: dict[str, bool | int],
    *,
    resource_manager_factory: visa.ResourceManagerFactory | None = None,
) -> None:
    """Apply the runner's safe-off checks and record them within one VISA session."""
    if not isinstance(expected_model_id, str) or not expected_model_id.strip():
        raise WaveformParameterError("Full validation reset requires an expected model.")

    def reset_and_verify(session: visa.VisaSession, context: visa.IdentificationResult) -> None:
        channel_count = visa._capabilities_for_identity(context.identity).channel_count

        def verify_main_outputs_off(*, after_reset: bool) -> None:
            for channel in range(1, channel_count + 1):
                if visa._read_main_output_state(session, channel) == "on":
                    evidence["main_output_on_channel"] = channel
                    evidence["main_output_on_after_reset"] = after_reset
                    phase = "after" if after_reset else "before"
                    raise WaveformVerificationError(
                        f"CH{channel} output was ON {phase} Full validation reset.",
                        output_state="on",
                    )

        def verify_sync_off(stage: str) -> None:
            evidence[stage] = False
            visa._set_sync_off(session)
            evidence[stage] = True

        verify_main_outputs_off(after_reset=False)
        try:
            verify_sync_off("before_reset")
            visa._reset_and_wait(session)
            verify_sync_off("after_reset")
        except (Exception, KeyboardInterrupt) as exc:
            if isinstance(exc, (WavegenError, KeyboardInterrupt)):
                evidence["failure_cleanup"] = visa._attempt_sync_off(session, exc)
                raise
            error = WaveformVerificationError("Failed to complete the Full validation reset.")
            evidence["failure_cleanup"] = visa._attempt_sync_off(session, error)
            raise error from exc
        verify_main_outputs_off(after_reset=True)

    visa._run_on_supported_instrument(
        resource,
        backend,
        reset_and_verify,
        support_policy_mode=SUPPORT_POLICY_MODE_VALIDATION,
        expected_model_id=expected_model_id,
        resource_manager_factory=resource_manager_factory,
    )
