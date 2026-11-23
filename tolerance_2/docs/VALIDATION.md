# Verification summary — analytical Python and colored STEP, not live Creo

Scope: independent Python/OCP/CadQuery test environment. Target: ensure calculations and colored STEP transfer are self-consistent BEFORE using production Creo models. All geometric dimensions in millimeters.

| Check | Input / expected | Result |
|---|---|---|
| STEP roundtrip | Housing and lid face colors survive export and STEP/XDE import | Blue floor 1, green walls 2, purple lid underside 1: PASS |
| Assembly placement | Lid modeled at local z=0..4, instanced at z=10..14 | Purple face extracted at global z=10: PASS |
| Annular groove | r_outer=18.7, r_inner=14, floor z=7.35, mating plane z=10 | Width 4.700, effective height 2.650: PASS |
| Tolerance height | 2.65 ±0.06 groove plus ±0.02 closure | Worst-case H=[2.570, 2.730]: PASS |
| Squeeze envelope | d=3.53±0.10, H=[2.57, 2.73] | 20.408% minimum, 24.929% nominal, 29.201% maximum: PASS within example 15–30% criteria |
| Gland fill envelope | G=4.70±0.10 | 87.541% maximum fill; **correctly fails** example limit 85% |
| Radial clearance | Shaft r10.0, sleeve bore r10.2; each radius ±0.05 | 0.200 nominal, [0.100,0.300] radial clearance: PASS |
| Wall thickness | r_inner=20, r_outer=21.5; wall tolerance ±0.15 | 1.500 nominal, 1.350 minimum vs required 1.250: PASS |
| Boolean touching solids | Lid touching housing on planar lands | nominal min distance 0, common volume 0, classified CONTACT: PASS |
| Boolean free clearance | Shaft vs sleeve | nominal minimum solid distance 0.200, classified SEPARATED: PASS |
| Boolean penetrating solids | Two 10×10×10 boxes offset by 5 mm | intersection volume 500 mm³, classified INTERFERENCE: PASS |
| Missing seal color tags | Clearance fixture has no gland blue/green/purple face set | no gland false-positive: PASS |
| Mocked Creopyson bridge | Stub CREOSON Client, no live Creo | correct export/import call signatures and manifest: PASS |
| Unit validation | Explicit non-mm config | rejects unsupported units: PASS |

Test command: `pytest -q`. The regression suite contains 13 tests and must pass before claiming a validated build.

**Not tested here:** Creo Parametric itself; CREOSON server and Creopyson live connection; native Creo `.PRT/.ASM` regeneration; automatic association of Creo dimension tolerances and surface IDs to exported STEP faces; GD&T material conditions; temperature/stretch/swelling of elastomers; production mesh or minimum-wall problems in arbitrary parts.

The FAIL finding in `examples/gland_report.json` is **intentional as a demonstration of the screening logic**: the example's squeeze envelope passes while its worst-case cross-sectional gland fill does not.
