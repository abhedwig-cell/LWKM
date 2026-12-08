# LWKM water balance candidate, 2026-12-08

## Evidence and identities

- WB_Final_report_20261208_112800.zip SHA256 c71e059767ff42c1581d8364ad17ef1a9317db7b2a00512e08291b4fcf6a2846.
- LWKM_WB_Final_v01.zip SHA256 d3038f6ab062cd207537d21e20a5a83d1f66380054ca3b498f310419d0e93650.
- LWKM_QDR_v04.zip SHA256 88521caca99e2d688acfee4e341c09ab655b9cbee258a376f0f34f2198be44a5.
- WB_Eindcontrole_v01.zip SHA256 07aca5749cf504518803e906050094b5aeb09f609cc814bd0552e55fbf344595.

Received report status COMPLETE_AVAILABLE_SUPPORT_CANDIDATE; 1908 historical decades, 360 reference decades, eight Frank tables; strict_qdr_gate FAIL_UNCHANGED; full_closure false. The actual server tables are not contained in the report. The report lists 684 annual residual exceedances above 100 mm in 42 LWKM SVATs belonging to 32 HRUs (independently counted from the received CSV).

## Source contract

WEL v02 preferred candidate. Qdr: 1970-2009 L1_ONLY_MISSING_L2, 2010-2019 NATIVE_QDR, 2020-2022 PARTITION_L1_L2_CANDIDATE. Historical eight-term residual is not native VCR. MODFLOW storage missing. Mixed-run comparison does not establish exact model equivalence. Retain the original 49 Frank fields from WEL v02; appended climate and reference diagnostics have distinct periods. HRU full-cell mean values are not physical HRU totals. No empirical residual correction, new donor selection or reclustering. Do not automatically modify SWAP inputs based on Qdr reconstruction residuals.

## Independent audit

Run CONTROLEER.cmd from WB_Eindcontrole_v01 with existing Deltaforge Python/NumPy. Read actual server outputs and bind received manifest hashes; check 106 annual and 1908 HRU decade file hashes; check all eight Frank hashes and original field preservation against WEL v02; independently recompute historical climate fields from annual SVAT arrays and check appended HRU fields against target-area weighted SVAT values (maxima use max). Bind original membership, operational donor and HRU schema hashes. Report the 42 flagged SVATs, representative status, actual donor recipients and potential operational recipients. No raw IDF rereading. Audit does not independently reconstruct every reference field or establish physical closure. Python syntax check and three synthetic aggregation checks passed locally; full audit and Windows execution pending.

This note records evidence and the audit contract, not production admission. The complete source packages remain external ZIP artifacts; source integration into Git and a central driver remain open.
