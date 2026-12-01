---
artifact: independent-test-contract
revision: 1
acceptance: candidate-review
---

# Archive verification independent test contract

Cases state spec-level behavior. The existing `scripts/test_verify_archive.py` exercises only the radix replay experiment's scope and clean-replay records, which this feature does not specify, so every case here is new and lives in `scripts/test_verify_archive_spec.py`. The cases build small invented experiment directories in a temporary directory, need no network and do not touch the released experiment, were written from the specification after characterization, and a fault-injection spot check confirmed they fail when the behavior they cover is broken. The link case uses a real link where the host can create one and a clearly marked simulation otherwise. A case passes when every listed test passes.

| Case | Requirements | Stimulus | Expected observable result | Executable tests |
| --- | --- | --- | --- | --- |
| AV-001 | AV-FR-001, AV-SC-001 | Verify a complete synthetic experiment under each known profile. | No errors are reported. | `scripts/test_verify_archive_spec.py::test_av_001_a_valid_experiment_has_no_errors_under_either_profile` |
| AV-002 | AV-FR-002, AV-SC-001 | Remove each required file in turn, two at once with other defects present, and replace one with a directory. | Each is reported by relative path in order and no other check runs. | `scripts/test_verify_archive_spec.py::test_av_002_every_required_file_must_exist_and_a_missing_one_ends_the_check` |
| AV-003 | AV-FR-003, AV-SC-001 | Use a wrong package type, an unknown profile, both defects together and each known profile. | Each defect has its own message, both appear together and the known profiles pass. | `scripts/test_verify_archive_spec.py::test_av_003_the_manifest_declares_a_compiled_experiment_with_a_known_profile` |
| AV-004 | AV-FR-004, AV-SC-001 | Give the closure another, empty, null, numeric or no identifier. | Each is reported as a differing identifier. | `scripts/test_verify_archive_spec.py::test_av_004_the_dependency_closure_names_the_experiment_directory` |
| AV-005 | AV-FR-005, AV-SC-001 | Supply no, blank, two or malformed checksum lines and every accepted separator. | Only one well-formed line passes and each other form has the specified message. | `scripts/test_verify_archive_spec.py::test_av_005_the_checksum_file_names_exactly_one_well_formed_zip` |
| AV-006 | AV-FR-006, AV-SC-001 | Name an absent, directory, linked and altered ZIP. | Each fails with its own message and ends the check. | `scripts/test_verify_archive_spec.py::test_av_006_the_named_zip_must_be_a_regular_file_with_the_listed_digest` |
| AV-007 | AV-FR-007, AV-SC-001 | Alter each receipt field one at a time. | Each disagreement is reported with its own message. | `scripts/test_verify_archive_spec.py::test_av_007_the_receipts_must_agree_with_the_artifact` |
| AV-008 | AV-FR-008, AV-SC-001 | Combine defects across the manifest, closure, checksum file and receipts. | All independent defects are reported in the specified order and a checksum failure ends the check. | `scripts/test_verify_archive_spec.py::test_av_008_independent_defects_are_all_reported_in_the_order_the_checks_run` |
| AV-009 | AV-FR-009, AV-SC-001 | Replace each JSON file with an array, text, null and broken JSON. | The check raises rather than listing an error. | `scripts/test_verify_archive_spec.py::test_av_009_every_json_file_must_be_an_object` |
| AV-010 | AV-FR-010, AV-SC-001 | Check an empty archive and one with released, staging and stray entries. | Released ones are verified, staging ones are listed in order and the success line has the right counts. | `scripts/test_verify_archive_spec.py::test_av_010_the_repository_check_separates_released_from_staging_experiments` |
| AV-011 | AV-FR-011, AV-SC-001 | Check an archive with a defective released experiment and a staging one. | The staging lines then one line per error are printed with no success line and the result is 1. | `scripts/test_verify_archive_spec.py::test_av_011_a_released_defect_fails_the_repository_with_one_line_per_error` |
| AV-012 | AV-FR-012, AV-SC-001 | Check with an absent, array, null and broken Zenodo metadata file. | The check raises before verifying anything. | `scripts/test_verify_archive_spec.py::test_av_012_the_zenodo_metadata_must_exist_and_be_an_object` |
