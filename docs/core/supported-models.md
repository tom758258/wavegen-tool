# Supported Models

This page is the authoritative user-facing Wavegen Tool support matrix.
Registration, hardware-free planning, simulation, contributor validation, and
Product Live support are distinct.

Desktop opens Help in the system default browser. Repository links on this page are optional online references.

## Support Matrix

| Model | Model ID | Channels | Frequency capability | Registered | Dry-run | Simulator | Product Live |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 33510B | `keysight-33510b` | 2 | 20 MHz | Yes | Yes | Yes | Yes |
| 33512B | `keysight-33512b` | 2 | 20 MHz | Yes | Yes | Yes | Yes |
| 33521B | `keysight-33521b` | 1 | 30 MHz | Yes | Yes | Yes | Yes |

The frequency value is the Core registry's shared maximum for sine, square,
pulse, and noise operations. Each waveform, modulation, burst, and sweep path
also applies its own request-specific limits. See the [CLI guide](../cli/README.md)
for command details.

All three models support Product Live within their instrument capabilities.
The 33510B does not support Arbitrary operations, and the single-channel
33521B does not support dual-channel operations. Contributor validation
remains available through the explicit contributor workflow; see
[Contributing](../CONTRIBUTING.md).

## Exact Live Identity

Core recognizes these manufacturer fields:

- `Keysight Technologies`
- `Agilent Technologies`

The model must resolve exactly to 33510B, 33512B, or 33521B. Manufacturer
matching ignores case and collapses ordinary whitespace; model matching ignores
case and surrounding whitespace. Neither uses prefix, substring, fuzzy, alias,
resource-name, or guessed matching. Product Live then applies the model,
backend, and connection scope below to the detected model.

The manufacturer reported by a supported live instrument is preserved in the
identity result while the model is normalized to its canonical registered
form.

## Hardware-Free Support

All three registered profiles can be selected explicitly for supported dry-run
and standalone simulator configuration paths. The two-channel 33510B and
33512B profiles maintain independent simulated channel state. Channel 2 is
rejected for the one-channel 33521B in dry-run, simulator, and live paths.

Dry-run does not execute VISA I/O. Simulator results are deterministic test
behavior, not evidence that a physical model, backend, connection, or command
family has been validated.

AM, FM, PM, PWM, and Sum support sine, square, up-ramp, triangle, and
down-ramp modulation shapes on all three registered models. The carrier
limits for each mode apply.

Arbitrary commands support 33512B Channels 1 and 2 (160 MSa/s) and 33521B
Channel 1 (250 MSa/s). The standard 33510B profile rejects Arbitrary.

## Product Live Connection Scope

Direct Product Live identification and control use an explicit USB or
TCPIP/LAN VISA resource and the following backend admission:

| Model | `system` USB | `system` TCPIP/LAN | `@py` TCPIP/LAN |
| --- | ---: | ---: | ---: |
| 33510B | Accepted | Accepted | Accepted |
| 33512B | Accepted | Accepted | Rejected |
| 33521B | Accepted | Accepted | Accepted |

`@py` with USB is rejected for every model, and `@bt` has no Product Live
scope. These entries describe Core transport/backend admission. Actual live
operation also requires a supported command, channel, and safety state.
Contributor validation may still use `@py` with a 33512B for diagnosis; that
does not make the combination supported for Product Live, and the backend is
never switched automatically. Direct identify/control rejects GPIB, ASRL, PXI,
VXI, unknown transports, and unsupported backend/transport combinations.
`system` explicitly selects IVI (`@ivi`); `@py` explicitly selects PyVISA-py.
`PYVISA_LIBRARY` cannot override the selected wrapper or specify a custom VISA
library for Wavegen. If the requested backend cannot load, the operation fails
without automatic backend fallback.

Normal live control does not scan, infer, guess, or auto-select a resource.
Resource discovery occurs only through the explicit `list-resources`
diagnostic command and does not grant direct-control support. Live-only
discovery checks USB, TCPIP and ASRL candidates on the `system` backend and
TCPIP candidates only on `@py`; discovering an ASRL resource does not grant
identify or control support for it.

## Product Live Feature Scope

Product Live uses the same Core request validation and safety rules
documented for:

- static sine, square, ramp, triangle, pulse, DC, noise, and PRBS;
- supported AM, FM, PM, PWM, and Sum carrier combinations, including
  non-sine modulation shapes and other-channel modulation where the model
  supports it, plus supported FSK and BPSK carrier combinations;
- Counted Burst and Gated Burst on supported carriers, including nonzero
  start phase and explicit Trigger Delay;
- sine, square, ramp, and triangle ordinary Sweeps with Immediate, Bus,
  Timer, or External triggering and explicit Trigger Delay, and List Sweeps
  with Immediate or Bus;
- Arbitrary waveform upload, playback, native sequences, catalog, and
  confirmed clear on models with Arbitrary support;
- dual-channel coupling, tracking, Combine, group output, phase
  synchronization, and dual-channel status on two-channel models;
- selected-channel status, output configuration, and output control;
- front-panel Sync configuration and Sync ON/OFF;
- complete settings readback;
- Basic Workflows, including Amplitude Ramp, and Software Sequences using
  the operations above;
- bounded error-queue reads, identity, and instrument-wide bus trigger.

Omitting Trigger Delay leaves the stored setting in place; an explicit value,
including zero, programs that delay.

This overview does not remove command-specific limits. An invalid carrier,
option combination, channel, value, trigger source, or safety state still
fails closed.

## Dual-Channel Operations

The 33510B and 33512B support explicit phase synchronization, relative phase
configuration through the existing waveform commands, instrument-wide Bus
trigger, joint main output, frequency ratio/offset coupling, voltage coupling,
tracking (including inverted tracking), other-channel AM/FM/PM/PWM/Sum, Combine,
and dual-channel status. The 33521B supports phase synchronization, but rejects
two-channel-only commands.

These operations are available in Product Live, dry-run, and simulation on
the applicable models. Hardware-free validation is not evidence of physical
timing, polarity, modulation or coupling performance.

## Selected-Channel Safety

- On two-channel live instruments, Core requires frequency coupling, voltage coupling, Channel 1 tracking, and Channel 2 tracking to be reported off before an independent state-changing operation.
- Arbitrary waveform and sequence playback configuration also require Arbitrary sample rate coupling to be reported off on a two-channel instrument.
- Core does not disable coupling or tracking automatically.
- Independent configuration and output-on writes also reject active Combine or other-channel modulation routes.
- Selected-channel OFF retains the original coupling/tracking guard without the additional cross-channel dependency guard.
- Tracking requires no active Arbitrary waveform and only the default built-in EXP_RISE entry (or an empty catalog) on both channels (when Arbitrary is supported).
- Coupled frequency changes require CW frequency mode and valid resulting modulation and pulse timing.
- Mixed DC/non-DC voltage coupling cannot verify equal amplitudes and is rejected; coupled amplitude/offset updates require two non-DC waveforms.
- Two DC channels may use voltage coupling for their offset settings.
- Explicit joint operations check both affected outputs and topology; the receiver's waveform may be reconfigured with both outputs OFF to release its other-channel modulation route.
- Joint OFF attempts both outputs even if one fails and confirms both states.

Configuration leaves the selected output off. Joint configuration confirms all
affected outputs OFF at completion. After a joint configuration write starts,
a failure triggers best-effort OFF and readback for the affected channels,
without releasing topology. Preflight rejection and read-only status do not
write output settings. Output-on remains an explicit operation. The tool does
not use `*RST` as part of normal operation.

## Software Sequence Scope

Software sequences support planning, simulation, and Product Live on all
three registered models, within each model's capabilities. Arbitrary actions
require a model with Arbitrary support; dual-channel actions require a
two-channel model.

Basic Workflows, including Amplitude Ramp and its output-on amplitude
update, use the same model and channel restrictions.

## Adapter Exposure

The Direct CLI exposes the broader Core-backed waveform, modulation, burst,
sweep, List Sweep, output, trigger, and diagnostic surface documented in the
[CLI guide](../cli/README.md).

The local Worker uses Core's registered models for dry-run and simulator
planning and Core's Product policy for live admission, so all three models
are Product Live within the existing Worker command surface and the
connection scope above.

Worker model admission does not broaden Worker command exposure. Only commands
listed in the authoritative
[Worker contract](../contracts/wavegen-worker-contract.md) are accepted; Direct
Core or CLI command availability must not be used to infer Worker commands.

## Independent Settings Inspection

- `readback-waveform`, `readback-output` and `readback-sync` are read-only
  and available in Product Live and simulation; they have no dry-run result.
- `readback-advanced`, status, dual-channel status and Arbitrary catalog
  retain their existing scopes.
- Offline capabilities metadata describes editor operations and parameters;
  Core admission remains authoritative.
