# Changelog

All notable changes to pyDARTdiags will be documented in this file.

## [0.8.0] - 2026-12-02

### Added
- New `cov_group` column holds the third value of the linked list (#149).
- `ObsSequence()` with no file creates an empty obs_seq object (#150).

### Changed
- `plot_qc_hover` example shows how to save the interactive geo plot as a static image (#154).

## [0.7.1] - 2026-09-17

- "CROCOLAKE observation" added to list of observation synonyms. 
- Longitude wrapped 0-360 on write of observation sequence.

## [0.7.0] - 2026-08-20

### Added
- `info` routine to display summary information about an `ObsSequence` (#133).
- Function to convert a `datetime` object to DART time, with tests (#134).
- Optional `dev` and `docs` dependency extras in `pyproject.toml` (#140).
- Documentation build GitHub Actions workflow (#141).

### Changed
- Updated the external forward operator example to add external FO values for all obs of type `RAW_TRACER_CONCENTRATION` (#142).
- Added `citation.cff` and a JOSS paper link to the README.

## [0.6.5] and earlier

See [GitHub releases](https://github.com/NCAR/pyDARTdiags/releases) for history prior to 0.7.0.
