from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
import math

import pytest

from wavegen_tool_core import (
    AMConfig,
    BPSKConfig,
    CountedBurstConfig,
    FMConfig,
    FSKConfig,
    GatedBurstConfig,
    OutputConfig,
    PMConfig,
    PWMConfig,
    SIMULATED_33521B_IDN,
    SIMULATED_33521B_RESOURCE,
    Simulated33521BState,
    SimulatedResource,
    SimulatedResourceManager,
    SumConfig,
    configure_dc,
    configure_noise,
    configure_output,
    configure_prbs,
    configure_pulse,
    configure_ramp,
    configure_ramp_sweep,
    configure_sine,
    configure_sine_list_sweep,
    configure_sine_sweep,
    configure_square,
    configure_square_list_sweep,
    configure_square_sweep,
    configure_triangle,
    configure_triangle_sweep,
    identify_instrument,
    list_resources,
    query_advanced_mode,
    query_waveform_settings,
    query_output_settings,
    query_sync_settings,
    configure_sync,
    SyncConfig,
    query_status,
    send_bus_trigger,
    set_output,
)
from wavegen_tool_core.simulator import SimulatedResourceManagerFactory


def test_simulator_sync_state_is_global_and_settings_are_per_source_channel():
    state = Simulated33521BState(model_id="keysight-33512b", output_enabled=True)
    session = SimulatedResource(state)
    session.write("OUTPut1:SYNC:POLarity INVerted")
    session.write("OUTPut:SYNC:SOURce CH2")
    session.write("OUTPut2:SYNC:MODE CARRier")
    session.write("OUTPut:SYNC ON")
    assert session.query("OUTPut:SYNC?") == "1"
    assert session.query("OUTPut:SYNC:SOURce?") == "CH2"
    assert session.query("OUTPut1:SYNC:MODE?") == "NORM"
    assert session.query("OUTPut1:SYNC:POLarity?") == "INV"
    assert session.query("OUTPut2:SYNC:MODE?") == "CARR"
    assert session.query("OUTPut2:SYNC:POLarity?") == "NORM"
    session.write("OUTPut:SYNC OFF")
    assert session.query("OUTPut:SYNC?") == "0"
    assert session.query("OUTPut1?") == "1"
    assert session.query("OUTPut2?") == "0"

    single_channel = SimulatedResource(Simulated33521BState())
    with pytest.raises(ValueError, match="channel count"):
        single_channel.write("OUTPut:SYNC:SOURce CH2")
    assert single_channel.query("OUTPut:SYNC:SOURce?") == "CH1"


def _factory_for(
    state: Simulated33521BState,
) -> Callable[[str], SimulatedResourceManager]:
    return lambda _library: SimulatedResourceManager(state)


def test_simulator_records_counted_burst_state_and_queries() -> None:
    state = Simulated33521BState()
    factory = SimulatedResourceManagerFactory(state)

    result = configure_sine(
        factory.resource_name,
        1000,
        0.1,
        burst=CountedBurstConfig(2, 0.01),
        resource_manager_factory=factory,
    )

    assert result.output_state == "off"
    assert state.ch1.burst_enabled is True
    assert state.ch1.burst_mode == "triggered"
    assert state.ch1.burst_count == 2
    assert state.ch1.burst_period_s == 0.01
    assert state.ch1.burst_phase_deg == 0.0
    session = SimulatedResource(state)
    assert session.query("SOURce1:BURSt:STATe?") == "1"
    assert session.query("SOURce1:BURSt:MODE?") == "triggered"
    assert session.query("SOURce1:BURSt:NCYCles?") == "2"
    assert session.query("SOURce1:BURSt:INTernal:PERiod?") == "0.01"
    assert session.query("SOURce1:BURSt:PHASe?") == "0"


def test_two_channel_simulator_trigger_state_is_isolated() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_sine_sweep(
        factory.resource_name,
        1000,
        10000,
        "linear",
        1,
        0.1,
        trigger_source="timer",
        trigger_timer_s=3,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.trigger_source == "immediate"
    assert state.ch1.trigger_timer_s == 1.0
    assert state.ch2.trigger_source == "timer"
    assert state.ch2.trigger_timer_s == 3.0
    session = SimulatedResource(state)
    assert session.query("TRIGger1:SOURce?") == "immediate"
    assert session.query("TRIGger2:SOURce?") == "timer"
    assert session.query("TRIGger2:TIMer?") == "3"


def test_channel_two_counted_burst_trigger_does_not_pollute_channel_one() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        1000,
        0.1,
        burst=CountedBurstConfig(2, trigger_source="bus"),
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.burst_enabled is False
    assert state.ch1.trigger_source == "immediate"
    assert state.ch2.burst_enabled is True
    assert state.ch2.trigger_source == "bus"


def test_two_channel_simulator_isolates_external_and_gated_burst_cleanup() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        1000,
        0.1,
        burst=CountedBurstConfig(5, trigger_source="external", start_phase_deg=90),
        channel=1,
        resource_manager_factory=factory,
    )
    configure_square(
        factory.resource_name,
        1000,
        0.1,
        burst=GatedBurstConfig("inverted", start_phase_deg=-45.1),
        channel=2,
        verify_readback=True,
        resource_manager_factory=factory,
    )

    assert state.ch1.burst_enabled is True
    assert state.ch1.burst_mode == "triggered"
    assert state.ch1.trigger_source == "external"
    assert state.ch1.burst_trigger_slope == "positive"
    assert state.ch2.burst_enabled is True
    assert state.ch2.burst_mode == "gated"
    assert state.ch2.burst_gate_polarity == "inverted"
    assert state.ch1.burst_phase_deg == 90
    assert state.ch2.burst_phase_deg == -45.1
    session = SimulatedResource(state)
    assert session.query("SOURce1:BURSt:PHASe?") == "90"
    assert session.query("SOURce2:BURSt:PHASe?") == "-45.1"
    advanced = query_advanced_mode(factory.resource_name, channel=2, resource_manager_factory=factory)
    assert advanced.settings["phase_deg"] == -45.1

    configure_square(
        factory.resource_name,
        1000,
        0.1,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.burst_enabled is True
    assert state.ch1.trigger_source == "external"
    assert state.ch2.burst_enabled is False


def test_simulator_accepts_one_instrument_wide_bus_trigger() -> None:
    state = Simulated33521BState(model_id="keysight-33510b")
    factory = SimulatedResourceManagerFactory(state)

    result = send_bus_trigger(
        factory.resource_name,
        resource_manager_factory=factory,
    )

    assert result.identity.model == "33510B"
    session = SimulatedResource(state)
    assert session.write("*TRG") == 4


def test_simulator_burst_enable_resets_ordinary_phase() -> None:
    state = Simulated33521BState()
    state.ch1.phase_deg = 90.0
    session = SimulatedResource(state)

    session.write("SOURce1:BURSt:STATe ON")

    assert state.ch1.burst_enabled is True
    assert state.ch1.phase_deg == 0.0


def test_two_channel_simulator_cleans_only_selected_channel_burst() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    state.ch1.burst_enabled = True
    state.ch2.burst_enabled = True
    factory = SimulatedResourceManagerFactory(state)

    configure_square(
        factory.resource_name,
        1000,
        0.1,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.burst_enabled is True
    assert state.ch2.burst_enabled is False


def test_two_channel_simulator_sum_isolated_and_static_recovery() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        1_000,
        0.1,
        channel=1,
        sum=SumConfig(250, 20),
        resource_manager_factory=factory,
    )

    configure_square(
        factory.resource_name,
        2_000,
        0.1,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.sum_enabled is True
    assert state.ch1.sum_source == "internal"
    assert state.ch1.sum_internal_function == "sine"
    assert state.ch1.sum_internal_frequency_hz == 250.0
    assert state.ch1.sum_amplitude_percent == 20.0
    assert state.ch2.sum_enabled is False

    manager = SimulatedResourceManager(state)
    session = manager.open_resource(factory.resource_name)
    assert session.query("SOURce1:SUM:STATe?") == "1"
    assert session.query("SOURce1:SUM:SOURce?") == "internal"
    assert session.query("SOURce1:SUM:INTernal:FUNCtion?") == "sine"
    assert session.query("SOURce1:SUM:INTernal:FREQuency?") == "250"
    assert session.query("SOURce1:SUM:AMPLitude?") == "20"
    session.close()
    manager.close()


def test_simulator_exposes_one_deterministic_recognized_resource() -> None:
    state = Simulated33521BState()
    manager = SimulatedResourceManager(state)

    assert manager.list_resources() == (SIMULATED_33521B_RESOURCE,)
    session = manager.open_resource(SIMULATED_33521B_RESOURCE)
    assert session.query("*IDN?") == SIMULATED_33521B_IDN
    assert session.query("SOURce1:SUM:AMPLitude?") == "0.1"
    session.close()
    manager.close()

    result = identify_instrument(
        SIMULATED_33521B_RESOURCE,
        resource_manager_factory=_factory_for(state),
    )

    assert result.resource == SIMULATED_33521B_RESOURCE
    assert result.identity.manufacturer == "KEYSIGHT TECHNOLOGIES"
    assert result.identity.model == "33521B"
    assert result.identity.canonical_model_id == "keysight-33521b"

    listing = list_resources(
        live_only=True,
        resource_manager_factory=_factory_for(state),
    )
    assert listing.resources[0].resource == SIMULATED_33521B_RESOURCE
    assert listing.resources[0].manufacturer == "KEYSIGHT TECHNOLOGIES"
    assert listing.resources[0].model == "33521B"


@pytest.mark.parametrize(
    ("model_id", "canonical_model"),
    [
        ("keysight-33510b", "33510B"),
        ("keysight-33512b", "33512B"),
    ],
)
def test_simulator_factory_exposes_registered_model_identity(
    model_id,
    canonical_model,
) -> None:
    factory = SimulatedResourceManagerFactory(
        Simulated33521BState(model_id=model_id)
    )
    manager = factory("@sim")

    assert manager.list_resources() == (factory.resource_name,)
    session = manager.open_resource(factory.resource_name)
    assert session.query("*IDN?") == (
        f"KEYSIGHT TECHNOLOGIES,{canonical_model},SIM000001,1.0"
    )
    session.close()
    manager.close()


@pytest.mark.parametrize(
    ("configure", "expected_function", "state_field", "expected_value"),
    [
        (
            lambda factory: configure_sine(
                SIMULATED_33521B_RESOURCE,
                2000,
                0.2,
                resource_manager_factory=factory,
            ),
            "SIN",
            "frequency_hz",
            2000.0,
        ),
        (
            lambda factory: configure_sine_sweep(
                SIMULATED_33521B_RESOURCE,
                1000,
                10000,
                "linear",
                1,
                0.2,
                hold_time_s=2,
                return_time_s=3,
                resource_manager_factory=factory,
            ),
            "SIN",
            "frequency_mode",
            "SWEep",
        ),
        (
            lambda factory: configure_square_sweep(
                SIMULATED_33521B_RESOURCE,
                1000,
                10000,
                "linear",
                1,
                0.2,
                hold_time_s=2,
                return_time_s=3,
                duty_cycle_percent=25,
                resource_manager_factory=factory,
            ),
            "SQUARE",
            "frequency_mode",
            "SWEep",
        ),
        (
            lambda factory: configure_ramp_sweep(
                SIMULATED_33521B_RESOURCE,
                1000,
                10000,
                "linear",
                1,
                0.2,
                hold_time_s=2,
                return_time_s=3,
                symmetry_percent=40,
                resource_manager_factory=factory,
            ),
            "RAMP",
            "frequency_mode",
            "SWEep",
        ),
        (
            lambda factory: configure_triangle_sweep(
                SIMULATED_33521B_RESOURCE,
                1000,
                10000,
                "linear",
                1,
                0.2,
                hold_time_s=2,
                return_time_s=3,
                resource_manager_factory=factory,
            ),
            "TRIANGLE",
            "frequency_mode",
            "SWEep",
        ),
        (
            lambda factory: configure_square(
                SIMULATED_33521B_RESOURCE,
                2000,
                0.2,
                duty_cycle_percent=25,
                resource_manager_factory=factory,
            ),
            "SQUARE",
            "square_duty_cycle_percent",
            25.0,
        ),
        (
            lambda factory: configure_ramp(
                SIMULATED_33521B_RESOURCE,
                2000,
                0.2,
                symmetry_percent=40,
                resource_manager_factory=factory,
            ),
            "RAMP",
            "ramp_symmetry_percent",
            40.0,
        ),
        (
            lambda factory: configure_triangle(
                SIMULATED_33521B_RESOURCE,
                2000,
                0.2,
                0.1,
                "high-z",
                resource_manager_factory=factory,
            ),
            "TRIANGLE",
            "offset_v",
            0.1,
        ),
        (
            lambda factory: configure_pulse(
                SIMULATED_33521B_RESOURCE,
                2000,
                0.2,
                0.0002,
                edge_time_s=20e-9,
                resource_manager_factory=factory,
            ),
            "PULSE",
            "pulse_width_s",
            0.0002,
        ),
        (
            lambda factory: configure_dc(
                SIMULATED_33521B_RESOURCE,
                1.5,
                resource_manager_factory=factory,
            ),
            "DC",
            "offset_v",
            1.5,
        ),
        (
            lambda factory: configure_noise(
                SIMULATED_33521B_RESOURCE,
                0.2,
                200000,
                resource_manager_factory=factory,
            ),
            "NOISE",
            "noise_bandwidth_hz",
            200000.0,
        ),
        (
            lambda factory: configure_prbs(
                SIMULATED_33521B_RESOURCE,
                2000000,
                0.2,
                pattern="PN9",
                resource_manager_factory=factory,
            ),
            "PRBS",
            "prbs_pattern",
            "PN9",
        ),
    ],
)
def test_all_waveform_configurations_update_simulated_state_with_output_off(
    configure: Callable[[Callable[[str], SimulatedResourceManager]], object],
    expected_function: str,
    state_field: str,
    expected_value: object,
) -> None:
    state = Simulated33521BState(output_enabled=True)

    result = configure(_factory_for(state))

    assert state.active_function == expected_function
    assert getattr(state, state_field) == expected_value
    if state_field == "frequency_mode":
        assert state.frequency_hz == 1000.0
        assert state.sweep_start_frequency_hz == 1000.0
        assert state.sweep_stop_frequency_hz == 10000.0
        assert state.sweep_spacing == "linear"
        assert state.sweep_time_s == 1.0
        assert state.sweep_hold_time_s == 2.0
        assert state.sweep_return_time_s == 3.0
        assert state.trigger_source == "immediate"
        session = SimulatedResource(state)
        assert session.query("SOURce1:FREQuency:MODE?") == "SWEep"
        assert session.query("SOURce1:FREQuency:STARt?") == "1000"
        assert session.query("SOURce1:FREQuency:STOP?") == "10000"
        assert session.query("SOURce1:SWEep:SPACing?") == "linear"
        assert session.query("SOURce1:SWEep:TIME?") == "1"
        assert session.query("SOURce1:SWEep:HTIMe?") == "2"
        assert session.query("SOURce1:SWEep:RTIMe?") == "3"
        assert session.query("TRIGger1:SOURce?") == "immediate"
        session.close()
        assert state.amplitude_vpp == 0.2
        assert state.offset_v == 0.0
        assert state.output_load == "50"
        if expected_function == "SQUARE":
            assert state.square_duty_cycle_percent == 25.0
        if expected_function == "RAMP":
            assert state.ramp_symmetry_percent == 40.0
    assert state.output_enabled is False
    assert result.output_state == "off"


def test_simulator_preserves_independent_pulse_edges_and_readback():
    state = Simulated33521BState(output_enabled=True)

    result = configure_pulse(
        SIMULATED_33521B_RESOURCE,
        1000,
        0.2,
        0.0001,
        leading_edge_s=10e-9,
        trailing_edge_s=20e-9,
        resource_manager_factory=_factory_for(state),
    )

    session = SimulatedResourceManager(state).open_resource(
        SIMULATED_33521B_RESOURCE
    )
    assert result.edge_time_s is None
    assert state.pulse_edge_time_s is None
    assert state.pulse_leading_edge_s == 10e-9
    assert state.pulse_trailing_edge_s == 20e-9
    assert session.query("SOURce1:FUNCtion:PULSe:TRANsition:LEADing?") == "1e-08"
    assert session.query("SOURce1:FUNCtion:PULSe:TRANsition:TRAiling?") == "2e-08"
    assert state.output_enabled is False
    session.close()


def test_simulator_state_persists_across_manager_and_session_lifecycles() -> None:
    state = Simulated33521BState()
    factory = _factory_for(state)
    assert state.phase_deg == 0.0

    session = SimulatedResource(state)
    session.write("UNIT:ANGLe DEGree")
    session.write("SOURce1:PHASe 90")
    assert state.phase_deg == 90.0
    assert session.query("SOURce1:PHASe?") == "90"
    session.write("SOURce1:FREQuency MINimum")
    assert state.frequency_hz == 0.000001
    session.write("SOURce1:FUNCtion TRIangle")
    session.write("SOURce1:FREQuency 2500")
    assert state.frequency_hz == 2500.0
    session.close()

    configure_sine_sweep(
        SIMULATED_33521B_RESOURCE,
        1000,
        10000,
        "linear",
        1,
        0.2,
        resource_manager_factory=factory,
    )
    assert state.frequency_mode == "SWEep"

    configure_sine(
        SIMULATED_33521B_RESOURCE,
        2500,
        0.4,
        resource_manager_factory=factory,
    )
    assert state.frequency_mode == "CW"
    assert state.output_enabled is False

    configure_triangle(
        SIMULATED_33521B_RESOURCE,
        2500,
        0.4,
        0.1,
        "high-z",
        resource_manager_factory=factory,
    )
    set_output(
        SIMULATED_33521B_RESOURCE,
        "on",
        resource_manager_factory=factory,
    )
    status = query_status(
        SIMULATED_33521B_RESOURCE,
        resource_manager_factory=factory,
    )

    assert status.function == "TRIANGLE"
    assert status.frequency_hz == 2500.0
    assert status.amplitude == 0.4
    assert status.offset_v == 0.1
    assert status.load == "high-z"
    assert status.output_state == "on"


def test_fresh_simulator_states_are_isolated() -> None:
    changed = Simulated33521BState()
    fresh = Simulated33521BState()

    set_output(
        SIMULATED_33521B_RESOURCE,
        "on",
        resource_manager_factory=_factory_for(changed),
    )

    assert changed.output_enabled is True
    assert fresh.output_enabled is False
    assert fresh.active_function == "SIN"
    assert fresh.frequency_hz == 1000.0


def test_simulator_fails_closed_for_unknown_operations_and_closed_sessions() -> None:
    manager = SimulatedResourceManager()
    with pytest.raises(ValueError, match="Unsupported simulated VISA resource"):
        manager.open_resource("USB0::SIM::OTHER::INSTR")

    session = manager.open_resource(SIMULATED_33521B_RESOURCE)
    with pytest.raises(ValueError, match="Unsupported simulated SCPI write"):
        session.write("*RST")
    assert session.query("*OPC?") == "1"
    with pytest.raises(ValueError, match="Unsupported simulated SCPI query"):
        session.query("*TST?")
    session.close()
    with pytest.raises(RuntimeError, match="session is closed"):
        session.write("OUTPut1 OFF")
    with pytest.raises(RuntimeError, match="session is closed"):
        session.query("*IDN?")

    direct_session = SimulatedResource(Simulated33521BState())
    direct_session.close()
    with pytest.raises(RuntimeError, match="session is closed"):
        direct_session.query("*IDN?")


def test_two_channel_simulator_preserves_independent_channel_state() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        1000,
        0.1,
        resource_manager_factory=factory,
        channel=1,
    )
    configure_sine(
        factory.resource_name,
        2000,
        0.2,
        resource_manager_factory=factory,
        channel=2,
    )
    set_output(
        factory.resource_name,
        "on",
        resource_manager_factory=factory,
        channel=2,
    )

    status_one = query_status(
        factory.resource_name,
        resource_manager_factory=factory,
        channel=1,
    )
    status_two = query_status(
        factory.resource_name,
        resource_manager_factory=factory,
        channel=2,
    )

    assert status_one.frequency_hz == 1000.0
    assert status_one.amplitude == 0.1
    assert status_one.output_state == "off"
    assert status_two.frequency_hz == 2000.0
    assert status_two.amplitude == 0.2
    assert status_two.output_state == "on"


def test_prbs_status_preserves_simulator_channel_isolation() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_prbs(
        factory.resource_name,
        2_000_000,
        0.2,
        resource_manager_factory=factory,
        channel=2,
    )

    status_one = query_status(
        factory.resource_name,
        resource_manager_factory=factory,
        channel=1,
    )
    status_two = query_status(
        factory.resource_name,
        resource_manager_factory=factory,
        channel=2,
    )

    assert status_one.function == "SIN"
    assert status_one.frequency_hz == 1000.0
    assert status_one.bit_rate_bps is None
    assert state.ch1.prbs_bit_rate_bps == 1_000_000.0
    assert status_two.function == "PRBS"
    assert status_two.frequency_hz is None
    assert status_two.bit_rate_bps == 2_000_000.0


def test_two_channel_simulator_sweep_isolation_and_cw_recovery() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)
    state.ch2.burst_trigger_slope = "negative"

    sweep_result = configure_square_sweep(
        factory.resource_name,
        2000,
        20000,
        "linear",
        2,
        0.2,
        duty_cycle_percent=25,
        trigger_source="external",
        channel=2,
        verify_readback=True,
        resource_manager_factory=factory,
    )

    assert sweep_result.channel == 2
    assert state.ch1.active_function == "SIN"
    assert state.ch1.frequency_mode == "CW"
    assert state.ch1.sweep_start_frequency_hz == 1000.0
    assert state.ch1.sweep_stop_frequency_hz == 10000.0
    assert state.ch2.active_function == "SQUARE"
    assert state.ch2.frequency_mode == "SWEep"
    assert state.ch2.sweep_start_frequency_hz == 2000.0
    assert state.ch2.sweep_stop_frequency_hz == 20000.0
    assert state.ch2.output_enabled is False
    assert state.ch1.trigger_source == "immediate"
    readback = query_advanced_mode(
        factory.resource_name, channel=2, resource_manager_factory=factory
    )
    assert readback.advanced_mode == "SWEEP"
    assert readback.settings["trigger_source"] == "external"
    assert readback.settings["trigger_slope"] == "positive"

    configure_square(
        factory.resource_name,
        3000,
        0.3,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.active_function == "SIN"
    assert state.ch1.frequency_mode == "CW"
    assert state.ch1.frequency_hz == 1000.0
    assert state.ch2.active_function == "SQUARE"
    assert state.ch2.frequency_mode == "CW"
    assert state.ch2.frequency_hz == 3000.0


def test_simulator_stores_frequency_list_mode_and_dwell() -> None:
    state = Simulated33521BState()
    factory = SimulatedResourceManagerFactory(state)
    assert state.ch1.frequency_mode == "CW"

    result = configure_sine_list_sweep(
        factory.resource_name,
        [7000, 1000, 7000],
        0.1,
        dwell_s=0.005,
        resource_manager_factory=factory,
    )

    assert result.frequencies_hz == (7000.0, 1000.0, 7000.0)
    assert state.ch1.frequency_mode == "LIST"
    assert state.ch1.list_frequencies_hz == (7000.0, 1000.0, 7000.0)
    assert state.ch1.list_dwell_s == 0.005
    assert state.ch1.trigger_source == "immediate"
    assert state.ch1.output_enabled is False


def test_simulator_reconfigures_sine_list_to_square_list() -> None:
    state = Simulated33521BState()
    factory = SimulatedResourceManagerFactory(state)

    configure_sine_list_sweep(
        factory.resource_name,
        [1000, 2000],
        0.1,
        phase_deg=90,
        dwell_s=0.005,
        resource_manager_factory=factory,
    )
    configure_square_list_sweep(
        factory.resource_name,
        [3000, 4000],
        0.2,
        phase_deg=45,
        dwell_s=0.01,
        resource_manager_factory=factory,
    )

    assert state.ch1.active_function == "SQUARE"
    assert state.ch1.frequency_mode == "LIST"
    assert state.ch1.list_frequencies_hz == (3000.0, 4000.0)
    assert state.ch1.list_dwell_s == 0.01
    assert state.ch1.phase_deg == 45.0
    assert state.ch1.output_enabled is False


def test_two_channel_simulator_list_isolation_and_static_cw_recovery() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    state.ch1.list_frequencies_hz = (99.0,)
    state.ch1.list_dwell_s = 9.0
    factory = SimulatedResourceManagerFactory(state)

    configure_square_list_sweep(
        factory.resource_name,
        [1000, 3000],
        0.1,
        dwell_s=0.005,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.frequency_mode == "CW"
    assert state.ch1.list_frequencies_hz == (99.0,)
    assert state.ch1.list_dwell_s == 9.0
    assert state.ch2.frequency_mode == "LIST"
    assert state.ch2.list_frequencies_hz == (1000.0, 3000.0)
    assert state.ch2.list_dwell_s == 0.005

    configure_square(
        factory.resource_name,
        2000,
        0.1,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.frequency_mode == "CW"
    assert state.ch1.list_frequencies_hz == (99.0,)
    assert state.ch2.frequency_mode == "CW"


def test_two_channel_simulator_stores_selected_bus_list_trigger_source() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    result = configure_sine_list_sweep(
        factory.resource_name,
        [1000, 3000, 7000],
        0.1,
        trigger_source="bus",
        channel=2,
        resource_manager_factory=factory,
    )

    assert result.trigger_source == "bus"
    assert result.dwell_s is None
    assert state.ch1.trigger_source == "immediate"
    assert state.ch2.frequency_mode == "LIST"
    assert state.ch2.list_frequencies_hz == (1000.0, 3000.0, 7000.0)
    assert state.ch2.trigger_source == "bus"
    assert state.ch2.output_enabled is False


def test_two_channel_simulator_list_cleans_selected_sum_state() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    state.ch1.sum_enabled = True
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        1_000,
        0.1,
        channel=2,
        sum=SumConfig(250, 20),
        resource_manager_factory=factory,
    )

    assert state.ch1.sum_enabled is True
    assert state.ch2.sum_enabled is True

    configure_sine_list_sweep(
        factory.resource_name,
        [1000, 3000, 7000],
        0.1,
        trigger_source="bus",
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.sum_enabled is True
    assert state.ch1.frequency_mode == "CW"
    assert state.ch1.trigger_source == "immediate"
    assert state.ch2.sum_enabled is False
    assert state.ch2.frequency_mode == "LIST"
    assert state.ch2.trigger_source == "bus"
    assert state.ch2.output_enabled is False


def test_two_channel_simulator_am_state_is_isolated_and_static_config_recovers() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    result = configure_sine(
        factory.resource_name,
        2_000,
        0.2,
        channel=2,
        am=AMConfig(250, 75, "dssc"),
        resource_manager_factory=factory,
    )

    assert result.channel == 2
    assert result.output_state == "off"
    assert state.ch1.am_enabled is False
    assert state.ch1.am_internal_frequency_hz == 100.0
    assert state.ch2.am_enabled is True
    assert state.ch2.am_type == "dssc"
    assert state.ch2.am_source == "internal"
    assert state.ch2.am_internal_function == "sine"
    assert state.ch2.am_internal_frequency_hz == 250.0
    assert state.ch2.am_depth_percent == 75.0
    assert state.ch2.output_enabled is False

    configure_triangle(
        factory.resource_name,
        3_000,
        0.3,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.am_enabled is False
    assert state.ch2.am_enabled is False
    assert state.ch2.active_function == "TRIANGLE"
    assert state.ch2.output_enabled is False


def test_two_channel_simulator_fm_state_queries_and_static_recovery() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    result = configure_square(
        factory.resource_name,
        400_000,
        0.2,
        channel=2,
        fm=FMConfig(1_000, 350_000),
        resource_manager_factory=factory,
    )

    assert result.channel == 2
    assert result.fm == FMConfig(1_000.0, 350_000.0)
    assert state.ch1.fm_enabled is False
    assert state.ch1.fm_internal_frequency_hz == 10.0
    assert state.ch1.fm_deviation_hz == 100.0
    assert state.ch2.fm_enabled is True
    assert state.ch2.am_enabled is False
    assert state.ch2.fm_source == "internal"
    assert state.ch2.fm_internal_function == "sine"
    assert state.ch2.fm_internal_frequency_hz == 1_000.0
    assert state.ch2.fm_deviation_hz == 350_000.0
    assert state.ch2.output_enabled is False

    manager = SimulatedResourceManager(state)
    session = manager.open_resource(factory.resource_name)
    assert session.query("SOURce2:FM:STATe?") == "1"
    assert session.query("SOURce2:FM:SOURce?") == "internal"
    assert session.query("SOURce2:FM:INTernal:FUNCtion?") == "sine"
    assert session.query("SOURce2:FM:INTernal:FREQuency?") == "1000"
    assert session.query("SOURce2:FM:DEViation?") == "350000"
    session.close()
    manager.close()

    configure_triangle(
        factory.resource_name,
        100_000,
        0.2,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.fm_enabled is False
    assert state.ch2.fm_enabled is False
    assert state.ch2.active_function == "TRIANGLE"
    assert state.ch2.output_enabled is False


def test_two_channel_simulator_pm_state_writes_and_queries() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    result = configure_sine(
        factory.resource_name,
        100_000,
        0.2,
        channel=2,
        pm=PMConfig(1_000, 90),
        resource_manager_factory=factory,
    )

    assert result.pm == PMConfig(1_000.0, 90.0)
    assert state.ch2.pm_enabled is True
    assert state.ch2.am_enabled is False
    assert state.ch2.fm_enabled is False
    assert state.ch2.pm_source == "internal"
    assert state.ch2.pm_internal_function == "sine"
    assert state.ch2.pm_internal_frequency_hz == 1_000.0
    assert state.ch2.pm_deviation_deg == 90.0
    assert state.ch2.output_enabled is False

    manager = SimulatedResourceManager(state)
    session = manager.open_resource(factory.resource_name)
    assert session.query("SOURce2:PM:STATe?") == "1"
    assert session.query("SOURce2:PM:SOURce?") == "internal"
    assert session.query("SOURce2:PM:INTernal:FUNCtion?") == "sine"
    assert session.query("SOURce2:PM:INTernal:FREQuency?") == "1000"
    assert session.query("SOURce2:PM:DEViation?") == "90"
    session.close()
    manager.close()


def test_two_channel_simulator_fsk_state_queries_isolation_and_static_recovery() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        1_000_000,
        0.1,
        channel=1,
        fsk=FSKConfig(500_000, 80_000),
        resource_manager_factory=factory,
    )
    result = configure_sine(
        factory.resource_name,
        2_000_000,
        0.2,
        channel=2,
        fsk=FSKConfig(750_000, 40_000),
        resource_manager_factory=factory,
    )

    assert result.fsk == FSKConfig(750_000.0, 40_000.0)
    assert state.ch1.fsk_enabled is True
    assert state.ch2.fsk_enabled is True
    assert state.ch2.am_enabled is False
    assert state.ch2.fm_enabled is False
    assert state.ch2.pm_enabled is False
    assert state.ch2.fsk_source == "internal"
    assert state.ch2.fsk_hop_frequency_hz == 750_000.0
    assert state.ch2.fsk_rate_hz == 40_000.0
    assert state.ch2.output_enabled is False

    manager = SimulatedResourceManager(state)
    session = manager.open_resource(factory.resource_name)
    assert session.query("SOURce2:FSKey:STATe?") == "1"
    assert session.query("SOURce2:FSKey:SOURce?") == "internal"
    assert session.query("SOURce2:FSKey:FREQuency?") == "750000"
    assert session.query("SOURce2:FSKey:INTernal:RATE?") == "40000"
    session.write("SOURce2:AM:STATe ON")
    assert state.ch2.am_enabled is True
    assert state.ch2.fsk_enabled is False
    assert state.ch1.fsk_enabled is True
    session.close()
    manager.close()

    configure_triangle(
        factory.resource_name,
        100_000,
        0.2,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.fsk_enabled is True
    assert state.ch2.fsk_enabled is False
    assert state.ch2.active_function == "TRIANGLE"
    assert state.ch2.output_enabled is False


def test_two_channel_simulator_bpsk_queries_isolation_and_static_recovery() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        1_000_000,
        0.1,
        channel=1,
        bpsk=BPSKConfig(180, 1_000),
        resource_manager_factory=factory,
    )
    result = configure_sine(
        factory.resource_name,
        2_000_000,
        0.2,
        channel=2,
        bpsk=BPSKConfig(90, 40_000),
        resource_manager_factory=factory,
    )

    assert result.bpsk == BPSKConfig(90.0, 40_000.0)
    assert state.ch1.bpsk_enabled is True
    assert state.ch2.bpsk_enabled is True
    assert state.ch2.am_enabled is False
    assert state.ch2.fm_enabled is False
    assert state.ch2.pm_enabled is False
    assert state.ch2.fsk_enabled is False
    assert state.ch2.bpsk_source == "internal"
    assert state.ch2.bpsk_phase_shift_deg == 90.0
    assert state.ch2.bpsk_rate_hz == 40_000.0
    assert state.ch2.output_enabled is False

    manager = SimulatedResourceManager(state)
    session = manager.open_resource(factory.resource_name)
    assert session.query("SOURce2:BPSK:STATe?") == "1"
    assert session.query("SOURce2:BPSK:SOURce?") == "internal"
    assert session.query("SOURce2:BPSK:PHASe?") == "90"
    assert session.query("SOURce2:BPSK:INTernal:RATE?") == "40000"
    session.write("SOURce2:FSKey:STATe ON")
    assert state.ch2.fsk_enabled is True
    assert state.ch2.bpsk_enabled is False
    assert state.ch1.bpsk_enabled is True
    session.write("SOURce2:BPSK:STATe ON")
    assert state.ch2.bpsk_enabled is True
    assert state.ch2.fsk_enabled is False
    session.close()
    manager.close()

    configure_triangle(
        factory.resource_name,
        100_000,
        0.2,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.bpsk_enabled is True
    assert state.ch2.bpsk_enabled is False
    assert state.ch2.active_function == "TRIANGLE"
    assert state.ch2.output_enabled is False


def test_two_channel_simulator_pwm_queries_and_selected_channel_recovery() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    state.ch1.pwm_enabled = True
    factory = SimulatedResourceManagerFactory(state)

    result = configure_pulse(
        factory.resource_name,
        1000,
        1,
        0.0001,
        edge_time_s=50e-9,
        channel=2,
        pwm=PWMConfig(5, 0.00002),
        resource_manager_factory=factory,
    )

    assert result.pwm == PWMConfig(5.0, 0.00002)
    assert state.ch1.pwm_enabled is True
    assert state.ch2.pwm_enabled is True
    assert state.ch2.pwm_source == "internal"
    assert state.ch2.pwm_internal_function == "sine"
    assert state.ch2.pwm_internal_frequency_hz == 5.0
    assert state.ch2.pwm_deviation_s == 0.00002
    assert state.ch2.output_enabled is False

    manager = SimulatedResourceManager(state)
    session = manager.open_resource(factory.resource_name)
    assert session.query("SOURce2:PWM:STATe?") == "1"
    assert session.query("SOURce2:PWM:SOURce?") == "internal"
    assert session.query("SOURce2:PWM:INTernal:FUNCtion?") == "sine"
    assert session.query("SOURce2:PWM:INTernal:FREQuency?") == "5"
    assert session.query("SOURce2:PWM:DEViation?") == "2e-05"
    session.close()
    manager.close()

    configure_triangle(
        factory.resource_name,
        100_000,
        0.2,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.pwm_enabled is True
    assert state.ch2.pwm_enabled is False
    assert state.ch2.active_function == "TRIANGLE"

def test_two_channel_simulator_sweep_clears_selected_modulation_only() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        100_000,
        0.1,
        channel=1,
        pm=PMConfig(1_000, 90),
        resource_manager_factory=factory,
    )
    configure_triangle(
        factory.resource_name,
        80_000,
        0.1,
        channel=2,
        bpsk=BPSKConfig(180, 1_000),
        resource_manager_factory=factory,
    )

    configure_sine_sweep(
        factory.resource_name,
        1_000,
        10_000,
        "linear",
        1,
        0.1,
        channel=2,
        resource_manager_factory=factory,
    )

    assert state.ch1.pm_enabled is True
    assert state.ch2.bpsk_enabled is False
    assert state.ch2.frequency_mode == "SWEep"
    assert state.ch1.output_enabled is False
    assert state.ch2.output_enabled is False


def test_simulator_am_fm_mutual_exclusion_and_sweep_recovery() -> None:
    state = Simulated33521BState()
    factory = SimulatedResourceManagerFactory(state)

    configure_sine(
        factory.resource_name,
        1_000_000,
        0.1,
        am=AMConfig(1_000, 50),
        resource_manager_factory=factory,
    )
    assert state.ch1.am_enabled is True
    assert state.ch1.fm_enabled is False

    configure_square(
        factory.resource_name,
        400_000,
        0.1,
        fm=FMConfig(1_000, 350_000),
        resource_manager_factory=factory,
    )
    assert state.ch1.am_enabled is False
    assert state.ch1.fm_enabled is True

    configure_ramp(
        factory.resource_name,
        100_000,
        0.1,
        am=AMConfig(1_000, 50),
        resource_manager_factory=factory,
    )
    assert state.ch1.am_enabled is True
    assert state.ch1.fm_enabled is False

    configure_sine(
        factory.resource_name,
        1_000_000,
        0.1,
        fm=FMConfig(1_000, 100_000),
        resource_manager_factory=factory,
    )
    configure_sine_sweep(
        factory.resource_name,
        1_000,
        10_000,
        "linear",
        1,
        0.1,
        resource_manager_factory=factory,
    )

    assert state.ch1.am_enabled is False
    assert state.ch1.fm_enabled is False
    assert state.ch1.frequency_mode == "SWEep"
    assert state.ch1.output_enabled is False


def test_simulator_error_queue_fifo() -> None:
    """SYSTem:ERRor? drains the shared state FIFO; status does not consume it."""
    state = Simulated33521BState()
    state.error_queue = ['-222,"Data out of range"', '-350,"Queue overflow"']

    manager_a = SimulatedResourceManager(state)
    session_a = manager_a.open_resource(SIMULATED_33521B_RESOURCE)

    # First session drains first entry
    assert session_a.query("SYSTem:ERRor?") == '-222,"Data out of range"'

    # Second session (same state) drains second entry
    manager_b = SimulatedResourceManager(state)
    session_b = manager_b.open_resource(SIMULATED_33521B_RESOURCE)
    assert session_b.query("SYSTem:ERRor?") == '-350,"Queue overflow"'

    # Third drain on empty queue returns sentinel
    assert session_b.query("SYSTem:ERRor?") == '+0,"No error"'

    # Status query does not consume the queue
    state.error_queue = ['-100,"Data out of range"']
    manager_c = SimulatedResourceManager(state)
    session_c = manager_c.open_resource(SIMULATED_33521B_RESOURCE)
    result = query_status(
        SIMULATED_33521B_RESOURCE,
        resource_manager_factory=_factory_for(state),
    )
    assert result.function == "SIN"
    # Queue still has the entry (not consumed by status)
    assert session_c.query("SYSTem:ERRor?") == '-100,"Data out of range"'

    # Close does not clear a pending queue entry
    state.error_queue = ['+123,"Test after close"']
    session_c.close()
    assert state.error_queue == ['+123,"Test after close"']

    # Cross-session: remaining sessions on the same state see the shared queue
    manager_d = SimulatedResourceManager(state)
    session_d = manager_d.open_resource(SIMULATED_33521B_RESOURCE)
    assert session_d.query("SYSTem:ERRor?") == '+123,"Test after close"'


def test_configure_output_ch2_isolation():
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)

    result = configure_output(
        factory.resource_name,
        OutputConfig(
            load=1000,
            polarity="inverted",
            voltage_limit_low=-1,
            voltage_limit_high=1,
            voltage_limits_enabled=True,
            autorange_enabled=False,
        ),
        channel=2,
        resource_manager_factory=factory,
    )

    assert result.channel == 2
    assert result.load == "1000"
    assert state.ch2.output_load == "1000"
    assert state.ch2.output_polarity == "inverted"
    assert state.ch2.voltage_limit_low == -1.0
    assert state.ch2.voltage_limit_high == 1.0
    assert state.ch2.voltage_limit_enabled is True
    assert state.ch2.autorange_enabled is False
    assert state.ch2.output_enabled is False
    # CH1 unchanged
    assert state.ch1.output_load == "50"
    assert state.ch1.output_polarity == "normal"
    assert state.ch1.voltage_limit_enabled is False
    # Commands use CH2
    assert any("OUTPut2" in c for c in result.commands)
    assert any("SOURce2" in c for c in result.commands)
    assert all("OUTPut1" not in c for c in result.commands)
    assert all("SOURce1" not in c for c in result.commands)


@pytest.mark.parametrize(
    ("configure", "args", "options", "expected_mode"),
    [
        (configure_sine, (1000, 0.1), {"am": AMConfig(10, 20)}, "AM"),
        (configure_sine, (1000, 0.1), {"am": AMConfig(10, 20, "dssc")}, "AM-DSSC"),
        (configure_sine, (1000, 0.1), {"fm": FMConfig(10, 100)}, "FM"),
        (configure_sine, (1000, 0.1), {"pm": PMConfig(10, 30)}, "PM"),
        (configure_sine, (1000, 0.1), {"fsk": FSKConfig(2000, 10)}, "FSK"),
        (configure_sine, (1000, 0.1), {"bpsk": BPSKConfig(90, 10)}, "BPSK"),
        (configure_pulse, (1000, 0.1, 0.0001), {"pwm": PWMConfig(10, 0.00002)}, "PWM"),
        (configure_sine, (1000, 0.1), {"sum": SumConfig(10, 10)}, "SUM"),
        (configure_sine, (1000, 0.1), {"burst": CountedBurstConfig(3, 0.1)}, "BURST"),
        (
            configure_sine,
            (1000, 0.1),
            {"burst": CountedBurstConfig(3, trigger_source="bus")},
            "BURST",
        ),
        (
            configure_sine,
            (1000, 0.1),
            {"burst": CountedBurstConfig(3, trigger_source="external")},
            "BURST",
        ),
        (
            configure_sine,
            (1000, 0.1),
            {"burst": CountedBurstConfig(
                3, trigger_source="timer", trigger_timer_s=1
            )},
            "BURST",
        ),
        (configure_square, (1000, 0.1), {"burst": GatedBurstConfig("inverted")}, "BURST"),
        (configure_sine_sweep, (1000, 2000, "linear", 1, 0.1), {}, "SWEEP"),
        (configure_sine_sweep, (1000, 2000, "logarithmic", 1, 0.1), {}, "SWEEP"),
        (
            configure_sine_sweep,
            (1000, 2000, "linear", 1, 0.1),
            {"trigger_source": "timer", "trigger_timer_s": 2},
            "SWEEP",
        ),
        (
            configure_sine_list_sweep,
            ((1000, 2000, 1000), 0.1),
            {"dwell_s": 0.01},
            "LIST",
        ),
        (
            configure_sine_list_sweep,
            ((2, 5, 8), 0.1),
            {"trigger_source": "bus"},
            "LIST",
        ),
        (
            configure_prbs,
            (10000, 0.1),
            {"burst": CountedBurstConfig(3, trigger_source="bus")},
            "BURST",
        ),
    ],
)
def test_advanced_mode_readback_verifies_simulated_settings(
    configure, args, options, expected_mode
) -> None:
    state = Simulated33521BState()
    factory = SimulatedResourceManagerFactory(state)
    result = configure(
        factory.resource_name,
        *args,
        verify_readback=True,
        resource_manager_factory=factory,
        **options,
    )

    assert result.output_state == "off"
    assert state.ch1.output_enabled is False
    current = query_advanced_mode(
        factory.resource_name, resource_manager_factory=factory
    )
    assert current.advanced_mode == expected_mode
    assert current.settings
    assert state.ch1.output_enabled is False


def test_simulated_pulse_modulation_shape_readback_on_channel_two() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)
    target = factory.resource_name

    result = configure_pulse(
        target, 1_000, 0.1, 0.0001, channel=2,
        pwm=PWMConfig(100, 2e-5, "triangle"), verify_readback=True,
        resource_manager_factory=factory,
    )
    observed = query_advanced_mode(target, channel=2, resource_manager_factory=factory)

    assert result.output_state == "off"
    assert observed.advanced_mode == "PWM"
    assert observed.settings["shape"] == "triangle"
    assert observed.settings["internal_function"] == "triangle"
    assert query_advanced_mode(target, channel=1, resource_manager_factory=factory).advanced_mode == "CW"


def test_advanced_mode_readback_respects_selected_channel() -> None:
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)
    result = configure_sine(
        factory.resource_name,
        1000,
        0.1,
        am=AMConfig(10, 20),
        channel=2,
        verify_readback=True,
        resource_manager_factory=factory,
    )

    assert result.channel == 2
    assert state.ch2.am_enabled is True
    assert state.ch1.am_enabled is False

def test_independent_advanced_readback_ch2_and_cw_state():
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)
    configure_sine(
        factory.resource_name, 1000, 0.1, am=AMConfig(10, 35),
        channel=2, resource_manager_factory=factory,
    )
    one = query_advanced_mode(
        factory.resource_name, channel=1, resource_manager_factory=factory
    )
    two = query_advanced_mode(
        factory.resource_name, channel=2, resource_manager_factory=factory
    )
    assert one.advanced_mode == "CW" and one.settings == {}
    assert two.advanced_mode == "AM"
    assert two.settings["depth_percent"] == 35
    assert state.ch1.am_enabled is False
    assert state.ch2.am_enabled is True


def test_trigger_delay_is_retained_across_modes_and_read_back_per_channel():
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)
    resource = factory.resource_name
    configure_sine_sweep(
        resource, 2, 8, "linear", 1, 0.1, channel=2, trigger_delay_s=0.1,
        verify_readback=True, resource_manager_factory=factory,
    )
    sweep = query_advanced_mode(resource, channel=2, resource_manager_factory=factory)
    assert sweep.advanced_mode == "SWEEP"
    assert sweep.settings["trigger_delay_s"] == 0.1

    for channel, stored_delay in ((1, 0.0), (2, 0.1)):
        configure_sine(
            resource, 1000, 0.1, channel=channel, verify_readback=True,
            burst=CountedBurstConfig(3, trigger_source="bus"), resource_manager_factory=factory,
        )
        readback = query_advanced_mode(resource, channel=channel, resource_manager_factory=factory)
        assert readback.advanced_mode == "BURST"
        assert readback.settings["trigger_delay_s"] == stored_delay

    configure_sine(resource, 1000, 0.1, channel=2, burst=GatedBurstConfig(),
                   resource_manager_factory=factory)
    gated = query_advanced_mode(resource, channel=2, resource_manager_factory=factory)
    assert gated.settings["burst_mode"] == "gated"
    assert "trigger_delay_s" not in gated.settings
    configure_sine_list_sweep(resource, [2, 8], 0.1, channel=2, trigger_source="bus",
                              resource_manager_factory=factory)
    listed = query_advanced_mode(resource, channel=2, resource_manager_factory=factory)
    assert listed.advanced_mode == "LIST"
    assert "trigger_delay_s" not in listed.settings


@pytest.mark.parametrize("model_id,channel", [
    ("keysight-33510b", 1), ("keysight-33510b", 2),
    ("keysight-33512b", 1), ("keysight-33512b", 2), ("keysight-33521b", 1),
])
@pytest.mark.parametrize("configure,function,arguments,extra", [
    (configure_sine, "SIN", {}, {}),
    (configure_square, "SQU", {"duty_cycle_percent": 30}, {"duty_cycle_percent": 30}),
    (configure_ramp, "RAMP", {"symmetry_percent": 30}, {"symmetry_percent": 30}),
    (configure_triangle, "TRI", {}, {}),
    (configure_pulse, "PULS", {"pulse_width_s": 0.0001, "leading_edge_s": 4e-8,
                                "trailing_edge_s": 6e-8},
     {"pulse_width_s": 0.0001, "leading_edge_s": 4e-8, "trailing_edge_s": 6e-8}),
    (configure_dc, "DC", {"voltage_v": 0.125}, {"voltage_v": 0.125}),
    (configure_noise, "NOIS", {"bandwidth_hz": 10000}, {"bandwidth_hz": 10000}),
    (configure_prbs, "PRBS", {"bit_rate_bps": 10000, "pattern": "PN9", "edge_time_s": 5e-8},
     {"bit_rate_bps": 10000, "pattern": "PN9", "edge_time_s": 5e-8}),
])
def test_independent_basic_settings_readback(model_id, channel, configure, function, arguments, extra):
    state = Simulated33521BState(model_id=model_id)
    factory = SimulatedResourceManagerFactory(state)
    kwargs = dict(arguments, channel=channel, resource_manager_factory=factory)
    expected = {"load": "50", "output_state": "off"}
    if function == "DC":
        expected["offset_v"] = 0.125
    else:
        kwargs.update(amplitude_vpp=0.1, offset_v=0.025)
        expected.update(amplitude=0.1, amplitude_unit="VPP", offset_v=0.025,
                        high_level_v=0.075, low_level_v=-0.025)
        if function not in {"NOIS", "PRBS"}:
            kwargs.update(frequency_hz=1000, phase_deg=45)
            expected.update(frequency_hz=1000, phase_deg=45, phase_unit="DEG")
    configure(factory.resource_name, **kwargs)
    expected.update(extra)
    before = deepcopy(state.__dict__)
    result = query_waveform_settings(
        factory.resource_name, channel=channel, resource_manager_factory=factory
    )
    assert result.channel == channel
    assert result.function == function
    assert result.settings.keys() == expected.keys()
    for key, value in expected.items():
        if isinstance(value, (int, float)):
            assert result.settings[key] == pytest.approx(value)
        else:
            assert result.settings[key] == value
    assert state.__dict__ == before


@pytest.mark.parametrize("model_id,expected", [
    ("keysight-33512b", ("OFF", "INV")),
    ("keysight-33510b", ("INV", "INV")),
])
def test_simulator_tracking_readback_keeps_reference_channel(model_id, expected):
    state = Simulated33521BState(model_id=model_id)
    session = SimulatedResource(state)
    state.ch2.output_polarity = "inverted"
    session.write("SOURce2:TRACk INVerted")
    assert (session.query("SOURce1:TRACk?"), session.query("SOURce2:TRACk?")) == expected
    assert state.ch1.output_polarity == "normal"
    # Moving the Sync source does not move the tracking reference record.
    session.write("OUTPut:SYNC:SOURce CH1")
    assert (session.query("SOURce1:TRACk?"), session.query("SOURce2:TRACk?")) == expected
    session.write("SOURce2:TRACk OFF")
    assert (session.query("SOURce1:TRACk?"), session.query("SOURce2:TRACk?")) == ("OFF", "OFF")
    assert state.ch1.output_polarity == "normal"
    assert state.ch2.output_polarity == "inverted"


@pytest.mark.parametrize("reference", [1, 2])
def test_simulator_tracking_query_forms_and_release_channel(reference):
    # Every query form agrees on the reference-only readback, and only the
    # reference channel releases tracking on the 33512B.
    state = Simulated33521BState(model_id="keysight-33512b")
    session = SimulatedResource(state)
    session.write(f"SOURce{reference}:TRACk INVerted")
    expected = tuple("INV" if ch == reference else "OFF" for ch in (1, 2))
    assert (session.query("SOURce1:TRACk?"), session.query("SOURce2:TRACk?")) == expected
    assert session.query("TRACk?") == expected[0]
    session.write(f"SOURce{3 - reference}:TRACk OFF")
    assert (session.query("SOURce1:TRACk?"), session.query("SOURce2:TRACk?")) == expected
    assert session.query("TRACk?") == expected[0]
    session.write(f"SOURce{reference}:TRACk OFF")
    assert (session.query("TRACk?"), session.query("SOURce1:TRACk?"),
            session.query("SOURce2:TRACk?")) == ("OFF", "OFF", "OFF")


def test_simulator_tracking_33510b_any_channel_releases():
    state = Simulated33521BState(model_id="keysight-33510b")
    session = SimulatedResource(state)
    session.write("SOURce2:TRACk INVerted")
    assert (session.query("TRACk?"), session.query("SOURce1:TRACk?"),
            session.query("SOURce2:TRACk?")) == ("INV", "INV", "INV")
    session.write("SOURce1:TRACk OFF")
    assert (session.query("TRACk?"), session.query("SOURce1:TRACk?"),
            session.query("SOURce2:TRACk?")) == ("OFF", "OFF", "OFF")


def test_settings_readback_preserves_units_and_output():
    state = Simulated33521BState(
        voltage_unit="VRMS", amplitude_vpp=2, phase_deg=90, output_enabled=True
    )
    state.angle_unit = "RAD"
    factory = SimulatedResourceManagerFactory(state)
    before = deepcopy(state.__dict__)
    result = query_waveform_settings(factory.resource_name, resource_manager_factory=factory)
    assert result.settings["amplitude"] == pytest.approx(1 / math.sqrt(2))
    assert result.settings["amplitude_unit"] == "VRMS"
    assert result.settings["phase_deg"] == pytest.approx(90)
    assert result.settings["phase_unit"] == "RAD"
    assert result.settings["high_level_v"] == 1
    assert result.settings["output_state"] == "on"
    assert state.__dict__ == before


@pytest.mark.parametrize("topology", ["coupling", "tracking"])
def test_output_and_sync_readback_preserve_disabled_limits_and_active_outputs(topology):
    state = Simulated33521BState(model_id="keysight-33512b")
    factory = SimulatedResourceManagerFactory(state)
    resource = factory.resource_name
    context = {"resource_manager_factory": factory}
    configure_output(resource, OutputConfig(
        load="1000", polarity="inverted", voltage_limit_low=-1, voltage_limit_high=1,
        voltage_limits_enabled=False, autorange_enabled=False,
    ), channel=2, **context)
    configure_sync(resource, SyncConfig(2, "carrier", "inverted"), **context)
    state.ch2.output_enabled = True
    state.sync_enabled = True
    if topology == "coupling":
        state.frequency_coupling = True
    else:
        state.tracking = "INV"
    state.error_queue = ['-222,"Data out of range"']
    before = deepcopy(state.__dict__)
    result = query_output_settings(resource, channel=2, **context)
    assert result.settings == {
        "load": "1000", "polarity": "inverted", "output_state": "on",
        "voltage_limit_low": -1, "voltage_limit_high": 1,
        "voltage_limits_enabled": False, "autorange_enabled": False,
    }
    sync = query_sync_settings(resource, **context)
    assert sync.source_channel == 2
    assert sync.settings == {
        "sync_state": "on", "sync_mode": "carrier", "polarity": "inverted"
    }
    assert state.__dict__ == before


def test_dbm_readback_and_high_z_output_configuration_keep_status_consistent():
    state = Simulated33521BState(
        voltage_unit="DBM", amplitude_vpp=2, offset_v=0.25, output_load="50"
    )
    factory = SimulatedResourceManagerFactory(state)
    resource = factory.resource_name
    context = {"resource_manager_factory": factory}
    before = deepcopy(state.__dict__)
    status = query_status(resource, **context)
    waveform = query_waveform_settings(resource, **context)
    assert status.amplitude_unit == waveform.settings["amplitude_unit"] == "DBM"
    assert status.amplitude == pytest.approx(10)
    assert waveform.settings["amplitude"] == pytest.approx(status.amplitude)
    assert state.__dict__ == before
    configure_output(resource, OutputConfig(load="high-z"), **context)
    before = deepcopy(state.__dict__)
    status = query_status(resource, **context)
    waveform = query_waveform_settings(resource, **context)
    assert status.load == waveform.settings["load"] == "high-z"
    assert status.amplitude_unit == waveform.settings["amplitude_unit"] == "VPP"
    assert status.amplitude == waveform.settings["amplitude"] == 4
    assert status.offset_v == waveform.settings["offset_v"] == 0.5
    assert waveform.settings["high_level_v"] == 2.5
    assert waveform.settings["low_level_v"] == -1.5
    assert status.output_state == waveform.settings["output_state"] == "off"
    assert state.__dict__ == before

    configure_output(resource, OutputConfig(load="50"), **context)
    waveform = query_waveform_settings(resource, **context)
    assert waveform.settings["amplitude"] == 2
    assert waveform.settings["amplitude_unit"] == "VPP"
    assert waveform.settings["offset_v"] == 0.25

    # Finite-load termination and explicit waveform configuration use the
    # same load path; the requested amplitude/offset must win after load.
    configure_output(resource, OutputConfig(load="1000"), **context)
    waveform = query_waveform_settings(resource, **context)
    assert waveform.settings["amplitude"] == pytest.approx(4 / 1.05)
    assert waveform.settings["offset_v"] == pytest.approx(0.5 / 1.05)
    configure_sine(resource, 1000, 0.2, offset_v=0.1, load="high-z", **context)
    waveform = query_waveform_settings(resource, **context)
    assert waveform.settings["amplitude"] == pytest.approx(0.2)
    assert waveform.settings["offset_v"] == pytest.approx(0.1)
    assert waveform.settings["output_state"] == "off"
