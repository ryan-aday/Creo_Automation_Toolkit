# Hollow Tapered Shaft–Bore Tolerance Analyzer

A Python 3.10+ command-line calculator for a **hollow male shaft** inside a **tapered female hole**. The shaft may be tapered or cylindrical (`shaft_half_angle_deg = 0`). The shaft's centerline may also be misaligned with the hole by a specified radial offset and angular tilt.

## Inputs

A JSON configuration specifies a `nominal`, `lower`, and `upper` for each parameter. **`lower` and `upper` are signed deviations**, NOT absolute tolerance-limit dimensions; for example, `{"nominal":20,"lower":-0.05,"upper":0.02}` means 19.95–20.02 in the chosen unit.

| Parameter | Definition | Unit |
|---|---|---|
| `shaft_od` | Outer diameter of hollow shaft at the shaft reference cross-section | length |
| `shaft_id` | Diameter of the straight inner hollow in the shaft | length |
| `hole_entry_dia` | Female tapered hole diameter at the entry cross-section | length |
| `shaft_half_angle_deg` | Male outer taper **half-angle** from centerline; `0` gives a cylindrical tube | deg |
| `hole_half_angle_deg` | Female taper **half-angle** from centerline | deg |
| `engagement_length` | Axial engagement measured from hole entry (at assembled position) | length |
| `radial_offset` | Nonnegative centerline eccentricity bound at hole entrance | length |
| `axis_tilt_deg` | Nonnegative magnitude of relative axis tilt | deg |
| `axial_advance` | Insertion advance relative to aligned diameter datums; positive advance makes the male shaft larger at the female datum | length |

`unit` (default `mm`) is a display label and does **not** perform conversion. Use the same length units for every length parameter. Enter **half-angles**, not full included taper angles. To analyze a 4° included-angle cone, enter `2.0` for its half-angle.

The geometry assumes both tapers reduce in diameter with insertion depth. If your bore instead widens with depth, a sign/model change is required.

### Coordinate definition and geometry

`z = 0` is the hole entry plane, and positive `z` points into the tapered female hole. The shaft diameter datum also coincides with `z = 0` when `axial_advance = 0`. With advance `a`, the shaft's local taper coordinate is `z − a`.

For shaft OD `D_s`, shaft ID `D_i`, female entry diameter `D_h`, axial engagement `L`, shaft half-angle `α`, hole half-angle `β`, relative angular tilt `θ`, radial offset bound `e_0`, and axial advance `a`:

\[
D_{s}(z) = D_s - 2(z-a)\tan\alpha,
\qquad
D_{h}(z) = D_h-2z\tan\beta
\]

\[
C_{d}(z)=D_{h}(z)-D_{s}(z),\qquad
 e(z)\leq e_0+z\tan\theta
\]

\[
\boxed{C_{\min}(z)=C_{d}(z)-2(e_0+z\tan\theta)}
\]

\[
\boxed{C_{\max}(z)=C_{d}(z)+2(e_0+z\tan\theta)}
\]

\[
t(z)=\frac{D_{s}(z)-D_i}{2}
\]

`C_d` is centered **diametric clearance**. `C_min`, `C_max` represent limiting circumferential **local diametric equivalent** clearances, accounting conservatively for relative misalignment. Physical radial surface gap on the most constrained side is approximately `C_min/2`. Negative `C_min` indicates an overlap/interference by this **rigid-body approximation**, not a reliable press-fit force estimate.

Because the model is affine in `z` for any set of drawing dimensions, the minimum/maximum over the engagement interval occurs at `z=0` or `z=L`. The script evaluates both endpoints, including variable engagement length, and additionally exports a densely sampled profile for display.

**Axial advance matters particularly for near-matching tapers**: moving the shaft farther in by `a` increases its entry diameter by `2a tan α`, reducing the clearance by the same amount. Sufficient actual shaft length past its OD datum must exist to cover the assumed engagement.

### Worst-case, RSS, MRSS, and Monte Carlo

**Worst case:** The program enumerates all combinations of lower and upper limits for every parameter, evaluates entrance and engagement-end geometry, and takes the smallest local clearance, largest local clearance, and smallest shaft wall. For this idealized model and the stated ranges, these are rigorous corner extrema, although the *geometry model* itself is approximate when axes are tilted.

**RSS (root sum square):** At each fractional engagement depth `q=z/L`, the code uses a first-order (Taylor) statistical tolerance stack:

\[
T_{\mathrm{RSS},3\sigma}(q)=\sqrt{\sum_i\left(\frac{\partial C(q)}{\partial x_i}h_i\right)^2},
\quad h_i=\frac{USL_i-LSL_i}{2},\quad \sigma_i=\frac{h_i}{3}
\]

The center is calculated with the *midpoint of each tolerance band*, including asymmetric bands. A **stationwise RSS band is not the exact distribution of the minimum over all depths**; the sampled Monte Carlo model provides a better estimate of that aggregate quantity.

**MRSS / modified RSS:** This package implements the common Bender-style correction

\[
T_{\mathrm{MRSS}}=k\,T_{\mathrm{RSS}},\qquad k=1.5 \ \text{by default}.
\]

This is a heuristic, not a specified probability or a deterministic limit. `RMSS` is not used as a standard label here; the package explicitly reports **RSS** and **MRSS**, which are conventional tolerance-stack terms. If you use RMSS to describe a different company-specific calculation, alter the formula accordingly.

**Monte Carlo:** Each input is sampled independently from a normal distribution **centered at its tolerance interval midpoint**, with nominal spec half-width = `3σ`; rare values outside drawing limits are rejected and resampled. Each sampled assembly is tested for:

* Minimum local clearance **at least** `requirements.min_local_clearance`
* Maximum local clearance **at most** `requirements.max_local_clearance`
* Minimum wall thickness **at least** `requirements.min_wall_thickness`
* Positive male wall and female hole diameter throughout engagement

The output includes estimated conforming yield/reject PPM and a 95% Wilson confidence interval on reject fraction. **Zero failures in N simulations never proves a zero failure probability.** If a very low defect rate matters, increase the sample count and use a validated reliability model.

Sensitivity ranking lists input contributions to RSS variance at the process-centered most-critical profile location.

## Install and run

```bash
python -m pip install -r requirements.txt
python taper_fit.py --init-config my_fit.json
# Edit the JSON geometry and tolerances, then:
python taper_fit.py --config my_fit.json --output-dir results
```

The built-in example can run without a config:

```bash
python taper_fit.py --output-dir results
```

For 100,000 trials and no PNG charts:

```bash
python taper_fit.py --config my_fit.json --samples 100000 --no-plots
```

To run unit tests (using Python standard library):

```bash
python -m unittest discover -s tests -v
```

## Output files

* `summary.json` — input limits; nominal geometry; critical-depth RSS and MRSS bands; sensitivity percentages; exact worst-case dimensions and spec margins; aggregate Monte Carlo results.
* `clearance_profile.csv` — diameter, local min/max clearance, worst-case clearance, local RSS/MRSS bands, and wall thickness across engagement.
* `monte_carlo_samples.csv` — minimum/maximum local clearance, minimum wall, and pass/fail for each sampled build.
* `clearance_profile.png` — visual clearance progression and statistical bands.
* `minimum_clearance_histogram.png` — empirical distribution of minimum local clearance.

## Limits and engineering cautions

This is a **first-pass geometric tolerance stack**, not a full GD&T solver or tapered interference-fit contact/structural analysis. The following are **not** modeled: surface finish/roughness, cylindricity, roundness, runout, local form error, true-position zones and MMC/MMB effects, angular-direction distributions, elastic/plastic compliance, taper contact stress, temperature-dependent expansion, friction, surface deformation, or correlated manufacturing processes. The angular-error envelope is an approximation for tilt up to 2°; it assumes the transverse eccentricity and tilt reinforce each other, not vector cancellation. Drawing-to-datum measurements must use consistent reference planes. Actual tolerances must include all relevant manufacturing/assembly effects.

For pressed or self-locking tapers, negative nominal clearance is not sufficient to determine contact pressure, axial insertion force, seating stability, or pull-out force. These require elastic contact, friction coefficient, materials, and loading. For thin-walled shafts, the constant-ID and rigid-cone assumptions may be insufficient. A mechanical engineering check is necessary before using the output as an acceptance criterion.

### Further reading

* Root-sum-square statistical stack analysis background: <https://faculty.washington.edu/fscholz/Reports/babytol.pdf>
* Typical RSS/MRSS and worst-case distinctions: <https://mechahandbook.com/en/tools/tolerance-stack/>
