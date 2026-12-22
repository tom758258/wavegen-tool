# Changelog

## 1.0.0

First formal release of Wavegen Tool.

### Core and Waveforms

- Exact identification of supported Keysight/Agilent waveform generators,
  with registered model capabilities, parameter validation, and fail-closed
  handling of unknown, unsupported, or mismatched instruments.
- Static sine, square, ramp, triangle, pulse, DC, noise, and PRBS waveforms;
  AM, FM, PM, FSK, BPSK, PWM, and Sum modulation; counted Burst, gated
  Burst, linear and logarithmic frequency sweeps, and List Sweep.
- Basic Workflows for timed output, amplitude ramps, output cycles, waveform
  sequences, frequency steps, and presets; named arbitrary-waveform CSV
  upload and playback, native sequences, and selected-channel volatile
  memory management.
- Selected-channel status, output configuration, explicit output control,
  and bounded error-queue reads.
- Hardware-free dry-run SCPI planning and a stateful in-memory simulator.

### Communication and Safety

- Explicit USB and TCPIP/LAN access through admitted VISA backends, with
  System VISA selecting the IVI backend explicitly and no fallback to
  another backend.
- Configuration leaves the selected output off; enabling output always
  requires an explicit command. Normal instrument control does not reset
  the instrument or automatically select a VISA resource.
- Resource discovery, connection checks, safety limits, and cleanup follow
  the documented model, transport, and backend boundaries.

### CLI and Worker

- Direct CLI with human-readable and JSON output for identification,
  capabilities, configuration, output control, status, and readback.
- Loopback-only Worker with structured JSONL events, asynchronous jobs,
  cancellation for supported commands, and a tool manifest that lists the
  supported Worker commands and their kinds for offline discovery.

### WebUI and Desktop

- Local browser WebUI with channel controls, a command workbench, status,
  explicit output and trigger controls, finite workflows and software
  sequences, and session-local results.
- Windows Desktop application with the same interface, a Launcher,
  persisted language and theme preferences, and the application icon.

### Documentation and Release

- Bilingual project and component documentation, bilingual offline User
  Guides and Supported Models Help, and standardized offline Help layout
  and generation.
- Windows x64 ZIP, Python wheel, source distribution, and SHA-256
  checksums, produced by formal release acceptance that runs the complete
  hardware-free test suite and Desktop Node tests in the acceptance run,
  builds once from a checked clean-HEAD snapshot, and re-verifies artifact
  hashes through staging and Draft download.

## 0.1.0

Historical development version. This entry does not imply a published
release; see the repository history for implementation changes.
