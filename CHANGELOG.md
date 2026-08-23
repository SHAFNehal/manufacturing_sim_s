# Changelog

All notable changes follow [Semantic Versioning](https://semver.org/).

## [0.1.1] - 2026-08-22

### Fixed

- Made the scheduled arrival cutoff exclusive and recorded post-cutoff Machine `IDLE` states.
- Enabled declarative conditional routing through Product attributes and connected `Route` edges.
- Added scrap system time plus Product throughput and time-weighted WIP metrics.
- Moved plot and animation legends above the axes in centered single rows.
- Restored missing lab visualizations, variability comparisons, replication exports, and student-owned redesign work.
- Added a beginner-facing example for every generated public API entry.

### Documentation

- Added an end-to-end custom-layout example and progressive tutorials for footprints, clearance, routes, material handling, validation, analysis, and redesign.
- Made generated documentation links work when `site/index.html` is opened directly without a local web server.
- Adopted the documentation name "Manufacturing Simulator (Small)" and clarified its classroom-first scope, research adaptation requirements, and MIT License.
- Added the project logo to README and MkDocs branding and credited GPT-5.6-Sol for the documentation.
- Added automated GitHub Pages builds and deployment from the locked uv environment.

## [0.1.0] - 2026-08-22

### Added

- Initial educational manufacturing simulation framework.
- Physical plant, resources, routing, metrics, reporting, visualization, examples, labs, and documentation.
