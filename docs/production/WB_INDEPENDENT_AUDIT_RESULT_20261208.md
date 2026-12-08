# Independent water balance audit result, 2026-12-08

## Evidence

Received server report `WB_Eindcontrole_report_20261208_120724.zip`, SHA256 `f5d0c6b5320fdbdac53bddc57eec13fd2d81918e4cf36f6649636e90f99e7bfc`. ZIP CRC integrity verified. Three members: impact_42.csv, status.json, table_checks.json.

Reported status: PASS_TABLE_AND_IDENTITY_AUDIT. All four SVAT/HRU table pairs (eight tables) report PASS, 427656 SVATs and 10242 HRUs per pair, 69 appended fields. This is received evidence of server-side checks under WB_Eindcontrole_v01; the underlying tables have not been independently reread off-server. See WB_FINAL_CANDIDATE_AND_INDEPENDENT_AUDIT_20261208.md for the audit scope.

## Impact independently counted from impact_42.csv

42 SVATs, 32 HRUs, 684 SVAT-year exceedances above 100 mm, 24 previously suspect SVATs, 18 not suspect. Zero HRU representatives. Ten SVATs exceed 100 mm in all 43 reconstructed years. Two operational donors have actual replaced recipients: SVAT 488825 (HRU 9396, one recipient, max 161.230793 mm/year, one exceedance year) and SVAT 514316 (HRU 8785, one recipient, max 348.743950 mm/year, four exceedance years). Recipient IDs are not supplied by this report. Retain flags and review these donor relations without automatic replacement.

## Recommended disposition, pending owner acceptance

Use WEL v02 and historical Qdr v04 operational candidates with source and quality flags. Preserve native Qdr 2010-2019 priority, 1970-2009 missing L2 status, and strict_qdr_gate FAIL_UNCHANGED. Full_closure false. No automatic changes to HRU membership, representatives, donors, BBC, DRA or SWP on the basis of reconstruction residuals. Proceed to SWAP reference binding and calibration preparation; distinguish original hydrological model outputs from reconstructed diagnostic terms. Formal physical coupled balance closure not established, MODFLOW storage unavailable. Full code integration and technical final report remain open.
