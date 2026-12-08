LWKM WEL reconstruction v02 - validation candidate, 1970-2025

Extract the full ZIP into LWKM_tools. Open CMD in the extracted directory.
Run VERWERK.cmd (Windows PowerShell 5.1 / .NET, no Python required).
Optional: VERWERK.cmd -InputRoot "E:\LHM_4.3.3\Data\2_Model_Input\modflow"
Optional: -ResultRoot and -OutputRoot (must be a new empty directory).
The default ResultRoot is the existing LWKM_run_resultaten_totaal directory.

Checks input file checksums, compiles C#, runs four small synthetic tests, then
reads 32 geometry grids, derives layer-1 weights and checks all 7304 reference
rasters (1970-1979 and 2010-2019). No historic extrapolation from 1979.
Validation candidate criterion: absolute error <= 0.002 + 2e-6*abs(reference)
per valid cell/day, no nonzero flux >0.002 outside the reference mask,
no invalid active-geometry records, relative aggregate L1 error <= 1e-5.
Mask differences are reported separately; they do not themselves block the run.
These are proposed diagnostic gates, not an approved scientific acceptance policy.

If validation passes, writes 13150 IDFs (about 77 GB) for 1980-2009 and
2020-2025 to a new timestamped modflow/bdgwel_reconstructed_v02 directory.
Native periods are referenced, not copied. Output is a candidate, not an
admitted replacement. Existing IDFs are never overwritten. On failure upload
wel_reconstruct_*.zip; the report contains detailed validation results and/or
ERROR.txt. On success upload the same report ZIP, not the generated IDFs.

Input derived from sources_001..005.zip. Source authority IMODFLOW SHA256:
9f50b09908a91cf2459899c128390dbff9bd4aa6f4cf84872a5537488ebb2ad9
Original routines: rdrs_main.for assign_layer, rdrs_rddata_ipf;
imod_utl.f90 IMOD_UTL_ST1CREATEIPF_GETTLP, IMOD_UTL_READIPF; gwf2wel7.f GWF2WEL7BD.
The C# translation is a candidate and has not been compiled or run locally.
Realized KDSV, active-domain treatment, time series missing values and output
rounding must be assessed against the full reference validation.
