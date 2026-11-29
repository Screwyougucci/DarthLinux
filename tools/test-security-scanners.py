#!/usr/bin/env python3
"""Run only the scanner-focused regression tests from test-apps.py."""
import importlib.util
import sys
import unittest
from pathlib import Path

source = Path(__file__).with_name("test-apps.py")
spec = importlib.util.spec_from_file_location("darth_functional_tests", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

names = (
    "test_sentinel_clean_scan_detection_and_quarantine",
    "test_sentinel_refuses_top_level_symlink",
    "test_sentinel_exclusions_are_forwarded_to_clamav",
    "test_sentinel_scanner_errors_do_not_look_clean",
    "test_sentinel_timeout_does_not_quarantine_or_report_clean",
    "test_sentinel_quarantine_can_be_restored_without_overwrite",
    "test_av_scanner_runs_fixture_and_preserves_target",
    "test_av_scan_rejects_top_level_symlink",
    "test_av_scan_forwards_exclusions_and_timeout",
    "test_av_scan_timeout_is_not_reported_clean",
    "test_scope_scan_blocks_public_and_oversized_ranges",
    "test_scope_scan_authorized_private_lab_invokes_nmap_safely",
    "test_scope_scan_propagates_nmap_failure",
    "test_scope_scan_timeout_is_reported",
    "test_scope_scan_missing_authorization_is_safe",
    "test_guardian_enable_and_disable_are_confirmed_and_scoped",
    "test_guardian_disable_when_already_absent_is_safe",
    "test_guardian_status_reports_darth_table",
    "test_firewall_limits_libvirt_guest_access",
    "test_real_clamav_eicar_detection_and_benign_false_positive_check",
)
suite = unittest.TestSuite(module.DarthFunctionalTests(name) for name in names)
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(0 if result.wasSuccessful() else 1)
