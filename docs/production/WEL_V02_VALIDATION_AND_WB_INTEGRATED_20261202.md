# WEL v02 validation and integrated WB candidate, 2026-12-02

## Received server evidence

Archive: wel_reconstruct_20261202_114715_024.zip
SHA256: 92ab7cb76858d850c3583afd3a4607d034d71b72c195c219a192fd78f50044b7

ZIP integrity checked; validation.json reports:
- status PASS_CANDIDATE; 7304 reference days.
- exceeds_tolerance, uncovered_nonzero, mask_differences, invalid_input_records: all 0.
- global_abs_error 0.38306078314781189 m3; global_abs_reference 941465609.43607366 m3.
- max_cell_error and max_daily_net_error: 0.00048828125 m3/d.
- production_complete.txt: complete 1970-2025 source manifest; reconstructed candidate only; original files not overwritten.
- selftest: PASS, two-layer distribution, clay fallback, time-weighted series, IDF roundtrip.

Production manifest contains 20454 daily entries: 7304 NATIVE, 13150 RECONSTRUCTED_CANDIDATE. Native 1970-1979 and 2010-2019; reconstructed 1980-2009 and 2020-2025. Configuration 1990-2009 has no independent native reference. Candidate preferred for downstream testing, not blanket certification. Actual produced IDFs remain on server; not independently reread off-server.

Source authority unchanged: IMODFLOW.ZIP SHA256 9f50b09908a91cf2459899c128390dbff9bd4aa6f4cf84872a5537488ebb2ad9.
Original reconstruction ZIP SHA256 c745bac3c2cddf7158ad3df05e2c49b113a4f262e95d11c13db10cc2886f5edf.
Patch01 ZIP SHA256 cc6b0c8437dc7f58a095d9ed616b6b831155a87016b8d6f9e64001f9406e99eb.
Canonical daily source manifest LWKM_WEL_L1_bronmanifest_1970_2025_v02.csv SHA256 117c4055e6d4239b25b87029b474f04c4f39ac66236a408faa01ae5c4b31a385.

## Integrated server candidate
Artifact LWKM_WB_Integrated_v01.zip, SHA256 5353ed7a1ce87ad14f83368f3364d7880f33ccc5078b088cc9f884720056e586. run.py SHA256 78771ec43ee91415f5824ffaf031f0dd1ec12d4fc474dc61e5c5d3e768566c05. Artifact and large manifests remain separately distributed; this commit records evidence and artifact identity, not a checked-in copy of the full implementation.

Phase 1: 1991-2020, recompute WEL from daily source manifest and apply R0 delta to eight frozen Frank tables. Existing selection and donor mapping preserved, actual target areas used in HRU aggregation. All other columns retained. This is a targeted WEL update, not full recomputation of 49 fields.

Phase 2: 2010-2019, 21 MetaSWAP and 15 daily MODFLOW roles; native MSW reconstructed vcr and residual; new face-based candidate QLAT compared with historical QLAT; separate old/new GHB and native WEL; BND diagnostics only. Mixed-run available-term sums are not physical MODFLOW or coupled closure because storage/coupling and complete equivalence are not established. SC1 not summed across time; Qsimcorrmf retained per decade.

Seven synthetic local tests passed, including calendar, reader alignment, checkpoints, face algebra and coverage, decade fixture, and eight-table WEL update. ZIP checksums verified. Windows server execution of this integrated candidate pending. No existing source overwritten. No production admission from this note alone.
