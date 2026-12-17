# Changelog

## Unreleased

### Added

- Add bilingual CLI offline User Guide and Supported Models Help.

### Changed

- Standardize bilingual project and component documentation and consolidate
  Windows packaging guidance.
- Align offline Help layout and generation with companion tools.
- Select the IVI backend explicitly for System VISA (`--backend system`),
  without fallback to another backend (#51).
- Rework formal release acceptance to run the complete hardware-free test
  suite and Desktop Node tests in the acceptance run, build once from a
  checked clean-HEAD snapshot, and re-verify artifact hashes through staging
  and Draft download (#54).
- Update the application icon assets and preserve the icon in all
  distribution paths (#52).

## 0.1.0

Current distribution version; see repository history for implementation
changes. This entry does not imply a published release.
